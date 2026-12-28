# MỘC v6.5 (GĐ A) — Ruby Sandbox Executor (Phòng thủ lớp 2 + 1-Step Ctrl+Z)
# Mọi đoạn Ruby Tầng 2 hoặc gửi từ Antigravity Live Bridge đều chạy qua Sandbox này:
#   - Chặn lệnh hệ thống / xóa file / ghi đĩa / mở mạng / xóa trắng scene / save-close model.
#   - Bọc 100% trong `model.start_operation(op_name, true)` -> luôn hoàn tác sạch 1 bước Ctrl+Z.
#   - Tự abort_operation và trả traceback chi tiết nếu gặp RuntimeError hoặc SyntaxError.

require "sketchup.rb"
require "json"

module MocStudioV6
  module RubySandbox
    FORBIDDEN_PATTERNS = [
      [/(?<![A-Za-z0-9_:])system\s*(?:\(|\s+['"%])/i, "Cam goi lenh he thong `system`"],
      [/`[^`]+`/, "Cam thuc thi shell bang backticks"],
      [/%x[\(\[\{<\|\/!]/, "Cam thuc thi shell bang `%x`"],
      [/(?<![A-Za-z0-9_:.])exec\s*(?:\(|\s+['"])/i, "Cam goi `exec`"],
      [/(?<![A-Za-z0-9_:.])spawn\s*(?:\(|\s+['"])/i, "Cam goi `spawn`"],
      [/\bIO\.popen\b/i, "Cam goi `IO.popen`"],
      [/\bOpen3\b/i, "Cam su dung `Open3`"],
      [/\bKernel\.(?:system|exec|spawn|eval|open)\b/i, "Cam goi ham nguy hiem tren `Kernel`"],
      [/\bFile\.(?:delete|unlink|rename|chmod|chown|truncate|write|binwrite)\b/i, "Cam thao tac ghi/xoa file qua `File`"],
      [/\bFileUtils\.(?:rm|rm_r|rm_rf|rmdir|mv|cp)\b/i, "Cam thao tac file qua `FileUtils`"],
      [/\bDir\.(?:rmdir|delete|unlink)\b/i, "Cam xoa thu muc qua `Dir`"],
      [/\b(?:Net::HTTP|TCPSocket|UDPSocket|Socket|OpenURI)\b/i, "Cam mo ket noi mang truc tiep trong Sandbox"],
      [/\bUI\.openURL\b/i, "Cam goi `UI.openURL` trong Sandbox"],
      [/\b(?:active_model|model)\.(?:save|close|export)\b/i, "Cam tu dong luu/dong/xuat file model"],
      [/\bentities\.clear!(?![A-Za-z0-9_])/i, "Cam xoa trang toan bo scene bang `entities.clear!`"],
      [/(?<![A-Za-z0-9_:.])(?:exit!(?![A-Za-z0-9_])|exit\b|abort\b)/i, "Cam thoat tien trinh SketchUp bang `exit`/`abort`"],
      [/\b(?:WIN32OLE|Fiddle|DL)\b/i, "Cam goi thu vien native/COM trong Sandbox"]
    ].freeze

    class SandboxContext
      MocGeo = MocStudioV6::MocGeo

      attr_reader :model, :entities, :selection, :selection_context, :layers, :materials, :result, :logs

      def initialize(model, layers, materials, selection_context)
        @model = model
        @entities = model.active_entities
        @selection = model.selection
        @layers = layers
        @materials = materials
        @selection_context = selection_context
        @result = {}
        @logs = []
      end

      def geo
        MocStudioV6::MocGeo
      end

      def log(msg)
        @logs << msg.to_s
      end

      def pt(x_mm, y_mm, z_mm = 0.0)
        Geom::Point3d.new(x_mm.to_f.mm, y_mm.to_f.mm, z_mm.to_f.mm)
      end

      def ensure_layer(name)
        lname = name.to_s.strip
        lname = "8. Trang tri / Phao chi" if lname.empty?
        @layers[lname] ||= (@model.layers[lname] || @model.layers.add(lname))
      end

      def ensure_material(name, rgb = [210, 180, 140], alpha = 1.0)
        mname = name.to_s.strip
        return nil if mname.empty?

        mat = @materials[mname] || @model.materials[mname] || @model.materials.add(mname)
        if rgb.is_a?(Array) && rgb.length >= 3
          mat.color = Sketchup::Color.new(rgb[0].to_i, rgb[1].to_i, rgb[2].to_i)
        end
        mat.alpha = alpha.to_f if alpha.to_f < 1.0
        @materials[mname] = mat
        mat
      end

      def create_decor_group(name = "MOC_Decor", layer_name = "8. Trang tri / Phao chi")
        grp = @entities.add_group
        grp.name = name.to_s
        grp.layer = ensure_layer(layer_name)
        grp.set_attribute("MOC_V6", "tier", 2)
        grp.set_attribute("MOC_V6", "is_abf_protected", false)
        grp
      end
    end

    module_function

    def strip_line_comments(code)
      code.to_s.each_line.map do |line|
        line.lstrip.start_with?("#") ? "" : line
      end.join
    end

    def validate_code(code)
      text = code.to_s
      return ["Ma Ruby rong."] if text.strip.empty?

      sanitized = strip_line_comments(text)
      violations = []
      FORBIDDEN_PATTERNS.each do |regex, reason|
        violations << reason if sanitized.match?(regex)
      end
      violations
    end

    def execute(code, operation_name: "MOC Agent Build", capture_after: false, viewport_width: 1280, viewport_height: 720)
      model = Sketchup.active_model
      return { "ok" => false, "error" => "Khong co model SketchUp dang mo." } if model.nil?

      violations = validate_code(code)
      unless violations.empty?
        return {
          "ok" => false,
          "error" => "SANDBOX_VIOLATION: #{violations.join('; ')}",
          "violations" => violations
        }
      end

      op_name = operation_name.to_s.strip
      op_name = "MOC Agent Build" if op_name.empty?

      MocStudioV6.configure_mm_units(model)
      layers = MocStudioV6.ensure_layers(model)
      materials = MocStudioV6.ensure_materials(model)
      sel_ctx = MocStudioV6::SelectionReader.read_context(model)
      ctx = SandboxContext.new(model, layers, materials, sel_ctx)

      before_count = model.active_entities.length
      model.start_operation(op_name, true)
      begin
        return_val = ctx.instance_eval(code.to_s, "(moc_sandbox)", 1)
        model.commit_operation
      rescue ScriptError, StandardError => e
        model.abort_operation
        return {
          "ok" => false,
          "error" => "#{e.class}: #{e.message}",
          "traceback" => (e.backtrace || []).first(15),
          "logs" => ctx.logs
        }
      end

      after_count = model.active_entities.length
      model.active_view.invalidate if model.active_view

      res_payload = {
        "operation_name" => op_name,
        "entities_delta" => after_count - before_count,
        "logs" => ctx.logs,
        "custom_result" => ctx.result
      }
      if return_val.is_a?(Hash) || return_val.is_a?(Array) || return_val.is_a?(String) || return_val.is_a?(Numeric) || return_val == true || return_val == false
        res_payload["return_value"] = return_val
      end

      viewport_b64 = nil
      if capture_after
        cap = MocStudioV6.capture_viewport(viewport_width, viewport_height)
        viewport_b64 = cap[:base64] if cap.is_a?(Hash) && cap[:ok]
      end

      {
        "ok" => true,
        "result" => res_payload,
        "viewport_base64" => viewport_b64
      }
    end
  end
end
