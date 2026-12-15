# frozen_string_literal: true
# Antigravity AI Bridge for SketchUp 2023 (Local HTTP RPC on 127.0.0.1:8081)
# Non-blocking UI.start_timer polling ensures SketchUp UI never freezes and all
# geometry mutations run safely on the main thread inside a single Undo operation.

require 'socket'
require 'json'
require 'fileutils'
require_relative 'parametric_lib'
require_relative 'batch_extract'

module Antigravity3D
  module SketchUpBridge
    PORT = 8081
    @server = nil
    @timer_id = nil

    def self.start(port = PORT)
      stop if @server
      @server = TCPServer.new('127.0.0.1', port)
      @timer_id = UI.start_timer(0.1, true) { poll_requests }
      ver = defined?(Sketchup) ? Sketchup.version : ''
      puts "[Antigravity] SketchUp #{ver} Bridge listening on http://127.0.0.1:#{port}"
    rescue Errno::EADDRINUSE
      puts "[Antigravity] Port #{port} already held by primary SketchUp window — secondary window running without bridge."
    rescue StandardError => e
      puts "[Antigravity] Failed to start SketchUp Bridge: #{e.message}"
    end

    def self.stop
      UI.stop_timer(@timer_id) if @timer_id
      @timer_id = nil
      @server.close if @server && !@server.closed?
      @server = nil
    end

    def self.poll_requests
      return unless @server
      loop do
        client = @server.accept_nonblock
        handle_client(client)
      end
    rescue IO::WaitReadable, Errno::EAGAIN, Errno::EWOULDBLOCK
      # No pending connections
    rescue StandardError => e
      puts "[Antigravity] Poll error: #{e.message}"
    end

    def self.handle_client(client)
      request_line = client.gets
      return unless request_line

      method, path, = request_line.split(' ')
      headers = {}
      while (line = client.gets) && line.strip != ''
        k, v = line.split(':', 2)
        headers[k.downcase.strip] = v.strip if k && v
      end

      content_length = headers['content-length'].to_i
      expected_token = ENV['BRIDGE_AUTH_TOKEN'].to_s.strip
      if !expected_token.empty? && headers['x-bridge-token'].to_s != expected_token
        send_json(client, 401, { ok: false, bridge: 'sketchup', action: path.to_s, error: 'Unauthorized: invalid X-Bridge-Token' })
        return
      end

      body = content_length > 0 ? client.read(content_length) : ''
      payload = body.strip.empty? ? {} : JSON.parse(body)

      response = dispatch(method, path, payload)
      send_json(client, 200, response)
    rescue JSON::ParserError => e
      send_json(client, 400, { ok: false, bridge: 'sketchup', action: 'parse', error: e.message })
    rescue StandardError => e
      send_json(client, 500, { ok: false, bridge: 'sketchup', action: 'error', error: e.message })
    ensure
      client.close if client && !client.closed?
    end

    def self.send_json(client, status, obj)
      json = JSON.generate(obj)
      status_text = status == 200 ? 'OK' : (status == 400 ? 'Bad Request' : 'Internal Server Error')
      resp = "HTTP/1.1 #{status} #{status_text}\r\n" \
             "Content-Type: application/json; charset=utf-8\r\n" \
             "Content-Length: #{json.bytesize}\r\n" \
             "Connection: close\r\n\r\n#{json}"
      client.write(resp)
    end

    def self.with_undo(model, op_name)
      model.start_operation(op_name, true)
      result = yield
      model.commit_operation
      result
    rescue StandardError => e
      model.abort_operation
      raise e
    end

    def self.dispatch(method, path, payload)
      model = Sketchup.active_model
      case [method, path]
      when ['GET', '/ping']
        {
          ok: true,
          bridge: 'sketchup',
          action: 'ping',
          message: 'SketchUp Bridge Online',
          data: {
            version: Sketchup.version,
            model_title: model.title.empty? ? 'Untitled' : model.title,
            model_path: model.path,
            entities_count: model.active_entities.length
          }
        }

      when ['GET', '/selection']
        items = model.selection.select { |e| e.is_a?(Sketchup::Group) || e.is_a?(Sketchup::ComponentInstance) }.map do |e|
          bb = e.bounds
          {
            name: e.name.empty? ? e.definition.name : e.name,
            entity_type: e.typename,
            tag: e.layer ? e.layer.name : 'Untagged',
            bbox: {
              min_pt: { x: bb.min.x.to_mm.round(2), y: bb.min.y.to_mm.round(2), z: bb.min.z.to_mm.round(2) },
              max_pt: { x: bb.max.x.to_mm.round(2), y: bb.max.y.to_mm.round(2), z: bb.max.z.to_mm.round(2) }
            },
            front_vector: [0.0, -1.0, 0.0]
          }
        end
        { ok: true, bridge: 'sketchup', action: 'selection', data: { items: items, count: items.length } }

      when ['POST', '/create_box']
        group = with_undo(model, 'Antigravity Create Box') do
          ParametricLib.create_box(model, payload)
        end
        bb = group.bounds
        {
          ok: true,
          bridge: 'sketchup',
          action: 'create_box',
          message: "Created #{group.name}",
          data: {
            name: group.name,
            width_mm: (bb.max.x - bb.min.x).to_mm.round(2),
            depth_mm: (bb.max.y - bb.min.y).to_mm.round(2),
            height_mm: (bb.max.z - bb.min.z).to_mm.round(2)
          }
        }

      when ['POST', '/build_layout']
        created = with_undo(model, payload['operation_name'] || 'Antigravity Build Layout') do
          names = []
          Array(payload['walls']).each do |w|
            g = ParametricLib.create_wall(model, w)
            names << g.name if g
          end
          Array(payload['items']).each do |item|
            build_type = item['build_type'] || 'parametric_ruby'
            category = (item['category'] || '').to_s.downcase
            g = if build_type == 'smart_proxy'
                  ParametricLib.create_smart_proxy(model, item)
                elsif category == 'wall_panel'
                  ParametricLib.create_wall_panel(model, item)
                elsif %w[kitchen_cabinet wardrobe tv_console].include?(category)
                  ParametricLib.create_parametric_cabinet(model, item)
                else
                  ParametricLib.create_box(model, item)
                end
            names << g.name if g
          end
          names
        end
        { ok: true, bridge: 'sketchup', action: 'build_layout', message: "Built #{created.length} objects", data: { created: created } }

      when ['POST', '/exec_ruby']
        if ENV['BRIDGE_ALLOW_RAW_EXEC'].to_s.downcase != 'true'
          return { ok: false, bridge: 'sketchup', action: 'exec_ruby', error: 'Raw Ruby execution is disabled by default (set BRIDGE_ALLOW_RAW_EXEC=true to enable).' }
        end
        code = payload['code'].to_s
        op_name = payload['operation_name'] || 'Antigravity Exec Ruby'
        res = with_undo(model, op_name) { eval(code) } # rubocop:disable Security/Eval
        { ok: true, bridge: 'sketchup', action: 'exec_ruby', message: 'Executed Ruby successfully', data: { result: res.to_s } }

      when ['POST', '/undo']
        Sketchup.undo
        { ok: true, bridge: 'sketchup', action: 'undo', message: 'Undid last operation' }

      when ['POST', '/capture_viewport']
        out_path = payload['output_path'] || File.join(Dir.tmpdir, "su_viewport_#{Time.now.to_i}.png")
        FileUtils.mkdir_p(File.dirname(out_path))
        cam_view = (payload['camera_view'] || 'current').to_s.downcase
        view = model.active_view
        if cam_view == 'front_elevation'
          cam = Sketchup::Camera.new([0, -500.cm, 120.cm], [0, 0, 120.cm], [0, 0, 1], false)
          view.camera = cam
          view.zoom_extents
        elsif cam_view == 'perspective'
          cam = Sketchup::Camera.new([320.cm, -380.cm, 210.cm], [0, 0, 110.cm], [0, 0, 1], true)
          view.camera = cam
          view.zoom_extents
        end
        ok = view.write_image(filename: out_path, width: payload['width'] || 1280, height: payload['height'] || 720, antialias: true)
        { ok: ok, bridge: 'sketchup', action: 'capture_viewport', data: { output_path: out_path, camera_view: cam_view } }

      when ['POST', '/export_fbx']
        out_path = payload['output_path'] || File.join(Dir.tmpdir, "su_export_#{Time.now.to_i}.fbx")
        FileUtils.mkdir_p(File.dirname(out_path))
        ok = model.export(out_path, false)
        { ok: ok, bridge: 'sketchup', action: 'export_fbx', data: { output_path: out_path } }

      when ['POST', '/extract_skp']
        out_json = payload['output_json'] || File.join(Dir.tmpdir, "su_extract_#{Time.now.to_i}.json")
        skp_path = payload['skp_path'].to_s
        if !skp_path.empty? && File.exist?(skp_path)
          Sketchup.open_file(skp_path)
        end
        report = SketchUpBatchExtractor.extract_active_model(out_json)
        { ok: true, bridge: 'sketchup', action: 'extract_skp', message: 'Extracted SketchUp metadata', data: report }

      else
        { ok: false, bridge: 'sketchup', action: path.to_s, error: "Unsupported route #{method} #{path}" }
      end
    end
  end
end

unless file_loaded?(__FILE__)
  Antigravity3D::SketchUpBridge.start
  file_loaded(__FILE__)
end
