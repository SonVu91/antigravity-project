# MỘC v6.5 (GĐ A) — Non-Blocking Live Bridge Poller cho SketchUp 2023+
# Sử dụng `Sketchup::Http::Request` bất đồng bộ kết hợp `UI.start_timer` (không bao giờ treo SketchUp).
# Kết nối tới FastAPI `:8000` (`/v6/bridge/heartbeat` & `/v6/bridge/commands/{id}/result`).

require "sketchup.rb"
require "json"

module MocStudioV6
  module LiveBridge
    PLUGIN_VERSION = "6.5.0".freeze
    ACTIVE_INTERVAL_S = 0.8
    OFFLINE_BACKOFF_S = 3.0

    @timer_id = nil
    @running = false
    @connected = false
    @in_flight = false
    @in_flight_since = nil
    @active_poll_req = nil
    @pending_report_reqs = []
    @current_interval = ACTIVE_INTERVAL_S
    @session_id = "default"
    @last_error = nil

    module_function

    def resolve_base_url
      host = "127.0.0.1"
      port = "8000"
      env_path = File.expand_path(File.join(File.dirname(__FILE__), "..", "..", ".env"))
      if File.exist?(env_path)
        File.readlines(env_path).each do |line|
          stripped = line.strip
          next if stripped.empty? || stripped.start_with?("#")

          k, v = stripped.split("=", 2)
          next if v.nil?

          host = v.strip if k.strip == "MOC_HOST" && !v.strip.empty?
          port = v.strip if k.strip == "MOC_PORT" && !v.strip.empty?
        end
      end
      "http://#{host}:#{port}"
    rescue => _e
      "http://127.0.0.1:8000"
    end

    def running?
      @running == true
    end

    def connected?
      @connected == true
    end

    def status_summary
      {
        "running" => running?,
        "connected" => connected?,
        "base_url" => resolve_base_url,
        "session_id" => @session_id,
        "interval_s" => @current_interval,
        "last_error" => @last_error
      }
    end

    def start(session_id: "default")
      return if @running

      @session_id = session_id.to_s.strip
      @session_id = "default" if @session_id.empty?
      @running = true
      @in_flight = false
      @current_interval = ACTIVE_INTERVAL_S
      schedule_timer(@current_interval)
      poll_once
      MocStudioV6.notify_agent_bridge_status if MocStudioV6.respond_to?(:notify_agent_bridge_status)
    end

    def stop
      @running = false
      @connected = false
      @in_flight = false
      if @timer_id
        UI.stop_timer(@timer_id) rescue nil
        @timer_id = nil
      end
      MocStudioV6.notify_agent_bridge_status if MocStudioV6.respond_to?(:notify_agent_bridge_status)
    end

    def toggle
      if running?
        stop
        Sketchup.status_text = "MOC Live Bridge da TAM DUNG."
      else
        start
        Sketchup.status_text = "MOC Live Bridge da BAT (#{resolve_base_url})."
      end
      MocStudioV6.notify_agent_bridge_status if MocStudioV6.respond_to?(:notify_agent_bridge_status)
    end

    def schedule_timer(interval_s)
      if @timer_id
        UI.stop_timer(@timer_id) rescue nil
        @timer_id = nil
      end
      return unless @running

      @current_interval = interval_s
      @timer_id = UI.start_timer(interval_s, true) { poll_once }
    end

    def poll_once
      return unless @running
      if @in_flight
        if @in_flight_since && (Time.now - @in_flight_since) > 10.0
          @in_flight = false
          @active_poll_req = nil
          @last_error = "Heartbeat request timeout (>10s)"
        else
          return
        end
      end

      @in_flight = true
      @in_flight_since = Time.now
      model = Sketchup.active_model
      payload = {
        "session_id" => @session_id,
        "sketchup_version" => Sketchup.version.to_s,
        "plugin_version" => PLUGIN_VERSION,
        "model_title" => model ? model.title.to_s : "",
        "model_path" => model ? model.path.to_s : "",
        "units" => "mm",
        "max_commands" => 5
      }

      req = Sketchup::Http::Request.new("#{resolve_base_url}/v6/bridge/heartbeat", Sketchup::Http::POST)
      req.headers = { "Content-Type" => "application/json" }
      req.body = JSON.generate(payload)
      @active_poll_req = req

      started = req.start do |_request, response|
        @in_flight = false
        @in_flight_since = nil
        @active_poll_req = nil
        if response && response.status_code == 200
          was_connected = @connected
          @connected = true
          @last_error = nil
          schedule_timer(ACTIVE_INTERVAL_S) if !was_connected && @current_interval != ACTIVE_INTERVAL_S
          MocStudioV6.notify_agent_bridge_status if !was_connected && MocStudioV6.respond_to?(:notify_agent_bridge_status)
          handle_heartbeat_response(response.body)
        else
          was_connected = @connected
          @connected = false
          @last_error = response ? "HTTP #{response.status_code}" : "Offline"
          schedule_timer(OFFLINE_BACKOFF_S) if @current_interval != OFFLINE_BACKOFF_S
          MocStudioV6.notify_agent_bridge_status if was_connected && MocStudioV6.respond_to?(:notify_agent_bridge_status)
        end
      end
      unless started
        @in_flight = false
        @in_flight_since = nil
        @active_poll_req = nil
        @connected = false
        @last_error = "Http::Request.start returned false"
      end
    rescue => e
      @in_flight = false
      @in_flight_since = nil
      @active_poll_req = nil
      @connected = false
      @last_error = e.message
      schedule_timer(OFFLINE_BACKOFF_S) if @running && @current_interval != OFFLINE_BACKOFF_S
    end

    def handle_heartbeat_response(body_str)
      data = JSON.parse(body_str.to_s)
      commands = data["commands"]
      return unless commands.is_a?(Array) && !commands.empty?

      commands.each do |cmd|
        execute_and_report(cmd)
      end
    rescue => e
      @last_error = "Parse heartbeat error: #{e.message}"
    end

    def dispatch_command(cmd)
      action = cmd["action"].to_s
      params = cmd["params"].is_a?(Hash) ? cmd["params"] : {}

      case action
      when "ping"
        {
          "ok" => true,
          "result" => {
            "pong" => true,
            "sketchup_version" => Sketchup.version.to_s,
            "plugin_version" => PLUGIN_VERSION
          }
        }
      when "get_selection_context"
        res = MocStudioV6::SelectionReader.read_context(Sketchup.active_model)
        if res["ok"]
          { "ok" => true, "result" => res }
        else
          { "ok" => false, "error" => res["error"].to_s }
        end
      when "get_scene_summary"
        res = MocStudioV6::SelectionReader.read_scene_summary(Sketchup.active_model)
        if res["ok"]
          { "ok" => true, "result" => res }
        else
          { "ok" => false, "error" => res["error"].to_s }
        end
      when "capture_viewport"
        w = params["width"] || 1280
        h = params["height"] || 720
        cap = MocStudioV6.capture_viewport(w, h)
        if cap.is_a?(Hash) && cap[:ok]
          {
            "ok" => true,
            "result" => { "width" => cap[:width], "height" => cap[:height] },
            "viewport_base64" => cap[:base64]
          }
        else
          { "ok" => false, "error" => (cap.is_a?(Hash) ? cap[:error].to_s : "Capture failed") }
        end
      when "exec_ruby"
        MocStudioV6::RubySandbox.execute(
          params["code"].to_s,
          operation_name: params["operation_name"] || "MOC Agent Build",
          capture_after: params["capture_after"] == true,
          viewport_width: params["viewport_width"] || 1280,
          viewport_height: params["viewport_height"] || 720
        )
      when "undo_last"
        Sketchup.undo
        { "ok" => true, "result" => { "undone" => true } }
      else
        { "ok" => false, "error" => "Action khong duoc ho tro: #{action}" }
      end
    rescue ScriptError, StandardError => e
      {
        "ok" => false,
        "error" => "#{e.class}: #{e.message}",
        "traceback" => (e.backtrace || []).first(15)
      }
    end

    def execute_and_report(cmd)
      cmd_id = cmd["command_id"].to_s
      return if cmd_id.empty?

      outcome = dispatch_command(cmd)
      body = {
        "ok" => outcome["ok"] == true,
        "result" => outcome["result"],
        "error" => outcome["error"],
        "traceback" => outcome["traceback"],
        "viewport_base64" => outcome["viewport_base64"]
      }

      req = Sketchup::Http::Request.new("#{resolve_base_url}/v6/bridge/commands/#{cmd_id}/result", Sketchup::Http::POST)
      req.headers = { "Content-Type" => "application/json" }
      req.body = JSON.generate(body)
      @pending_report_reqs ||= []
      @pending_report_reqs << req
      started = req.start do |_request, _response|
        @pending_report_reqs.delete(req)
      end
      @pending_report_reqs.delete(req) unless started
    rescue => e
      @last_error = "Report result error: #{e.message}"
    end
  end
end
