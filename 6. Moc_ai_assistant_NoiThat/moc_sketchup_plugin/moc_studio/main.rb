# MỘC Studio v6 — Plugin SketchUp 2023+ (UI::HtmlDialog + 1-Step Ctrl+Z ABF Builder + AI Render)
# Bridge Ruby <-> JS:
#   - get_selection_bounds
#   - build_in_sketchup(payload_json, origin_json)
#   - capture_viewport(width, height)
#   - save_render_image(base64_png, filename)
#   - open_folder(path)

require "sketchup.rb"
require "json"
require "base64"
require "tmpdir"
require "fileutils"

require_relative "selection_reader"
require_relative "moc_geo"
require_relative "ruby_sandbox"
require_relative "live_bridge"

module MocStudioV6
  LAYER_NAMES = [
    "Layer0",
    "00_TUONG_COT_DAM",
    "2. Canh",
    "3. ngan keo",
    "TAM BO CONG",
    "phao",
    "6. Da mat bep",
    "6. Kinh op bep",
    "ABF_LED7",
    "8. Trang tri / Phao chi",
    "9. Phu kien"
  ].freeze

  DEFAULT_MATERIAL_SPECS = {
    "Mdf Thung 17mm"   => { color: [242, 240, 235], alpha: 1.0 },
    "Mdf Canh 17mm"    => { color: [248, 248, 246], alpha: 1.0 },
    "Mdf Hau 6mm"      => { color: [230, 228, 224], alpha: 1.0 },
    "Nhua WPB 17mm"    => { color: [235, 240, 245], alpha: 1.0 },
    "Da Mat Bep"       => { color: [244, 243, 240], alpha: 1.0 },
    "Kinh Op Bep"      => { color: [232, 240, 238], alpha: 0.92 },
    "Canh Kinh"        => { color: [160, 210, 235], alpha: 0.35 },
    "Nhom Khung"       => { color: [55, 60, 68],    alpha: 1.0 },
    "Inox Phu Kien"    => { color: [185, 190, 195], alpha: 1.0 },
    "Thiet Bi Den"     => { color: [32, 36, 42],    alpha: 1.0 },
    "Thiet Bi Tu Lanh" => { color: [155, 162, 170], alpha: 1.0 },
    "Den LED Gam Tu"   => { color: [255, 240, 196], alpha: 1.0 }
  }.freeze

  EDGE_BAND_SINGLE = [0, "Nẹp đơn", 1.0, "#cc28b4", 0].freeze
  EDGE_BAND_BEVELED = [0, "Nẹp đơn", 1.0, "#cc28b4", 0, 1, "VÁT CẠNH", 0.0, "#6a9c61", 0].freeze

  @dialog = nil
  @agent_dialog = nil
  @pending_studio_handoff_json = nil

  module_function

  def notify_agent_bridge_status
    return unless @agent_dialog && @agent_dialog.visible?

    res = MocStudioV6::LiveBridge.status_summary
    @agent_dialog.execute_script("window.onMocBridgeStatus && window.onMocBridgeStatus(#{JSON.generate(res)})")
  rescue => _e
    # ignore
  end

  def ui_html_path
    File.join(File.dirname(__FILE__), "ui", "index.html")
  end

  def agent_ui_html_path
    File.join(File.dirname(__FILE__), "ui", "agent.html")
  end

  def configure_mm_units(model)
    uo = model.options["UnitsOptions"]
    return if uo.nil?

    uo["LengthUnit"] = 2      # Millimeters
    uo["LengthFormat"] = 0    # Decimal
    uo["LengthPrecision"] = 1
  rescue => _e
    # ignore
  end

  def ensure_layers(model)
    layers_map = {}
    LAYER_NAMES.each do |lname|
      layer = model.layers[lname] || model.layers.add(lname)
      layers_map[lname] = layer
    end
    layers_map
  end

  def ensure_materials(model, material_colors = nil)
    mats_map = {}
    DEFAULT_MATERIAL_SPECS.each do |mname, spec|
      mat = model.materials[mname] || model.materials.add(mname)
      r, g, b = spec[:color]
      alpha = spec[:alpha]
      if material_colors.is_a?(Hash) && material_colors[mname].is_a?(Hash)
        custom = material_colors[mname]
        if custom["rgb"].is_a?(Array) && custom["rgb"].length >= 3
          r, g, b = custom["rgb"][0].to_i, custom["rgb"][1].to_i, custom["rgb"][2].to_i
        end
        alpha = custom["alpha"].to_f if custom.key?("alpha")
      end
      mat.color = Sketchup::Color.new(r, g, b)
      mat.alpha = alpha if alpha < 1.0
      mats_map[mname] = mat
    end

    if material_colors.is_a?(Hash)
      material_colors.each do |mname, custom|
        next if mats_map.key?(mname) || !custom.is_a?(Hash)

        mat = model.materials[mname] || model.materials.add(mname)
        if custom["rgb"].is_a?(Array) && custom["rgb"].length >= 3
          mat.color = Sketchup::Color.new(custom["rgb"][0].to_i, custom["rgb"][1].to_i, custom["rgb"][2].to_i)
        end
        alpha = custom["alpha"].to_f
        mat.alpha = alpha if custom.key?("alpha") && alpha < 1.0
        mats_map[mname] = mat
      end
    end

    mats_map
  end

  def dedupe_polygon_points(pts)
    cleaned = []
    pts.each do |pt|
      if cleaned.empty? || cleaned.last.distance(pt) > 0.001.mm
        cleaned << pt
      end
    end
    if cleaned.length > 2 && cleaned.first.distance(cleaned.last) <= 0.001.mm
      cleaned.pop
    end
    cleaned
  end

  def build_box_geometry(grp, size)
    w = size["w"].to_f
    d = size["d"].to_f
    h = size["h"].to_f
    return false if w <= 0.0 || d <= 0.0 || h <= 0.0

    pts = [
      Geom::Point3d.new(0.0.mm, 0.0.mm, 0.0.mm),
      Geom::Point3d.new(w.mm, 0.0.mm, 0.0.mm),
      Geom::Point3d.new(w.mm, d.mm, 0.0.mm),
      Geom::Point3d.new(0.0.mm, d.mm, 0.0.mm)
    ]
    face = grp.entities.add_face(pts)
    return false if face.nil?

    face.reverse! if face.normal.z < 0.0
    face.pushpull(h.mm)
    true
  end

  def map_2d_to_plane(pts_2d, plane)
    case plane
    when "XY"
      pts_2d.map { |p| Geom::Point3d.new(p[0].to_f.mm, p[1].to_f.mm, 0.0.mm) }
    when "XZ"
      pts_2d.map { |p| Geom::Point3d.new(p[0].to_f.mm, 0.0.mm, p[1].to_f.mm) }
    when "YZ"
      pts_2d.map { |p| Geom::Point3d.new(0.0.mm, p[0].to_f.mm, p[1].to_f.mm) }
    else
      []
    end
  end

  def build_extruded_poly_geometry(grp, part)
    plane = part["extrude_plane"].to_s.upcase
    outer_2d = part["outer_2d"]
    thickness = part["thickness"].to_f
    return false if outer_2d.nil? || outer_2d.length < 3 || thickness <= 0.0

    outer_pts = dedupe_polygon_points(map_2d_to_plane(outer_2d, plane))
    return false if outer_pts.length < 3

    face = grp.entities.add_face(outer_pts)
    return false if face.nil?

    holes_2d = part["holes_2d"]
    if holes_2d.is_a?(Array) && !holes_2d.empty?
      holes_2d.each do |hole|
        next unless hole.is_a?(Array) && hole.length >= 3

        h_pts = dedupe_polygon_points(map_2d_to_plane(hole, plane))
        next if h_pts.length < 3

        h_face = grp.entities.add_face(h_pts)
        h_face.erase! if h_face && h_face.valid?
      end
    end

    case plane
    when "XY"
      face.reverse! if face.normal.z < 0.0
    when "XZ"
      face.reverse! if face.normal.y < 0.0
    when "YZ"
      face.reverse! if face.normal.x < 0.0
    end

    face.pushpull(thickness.mm)

    # Làm mịn các cạnh dọc trên mặt cong (đa giác bo cung >= 8 đỉnh) để hiển thị mượt không sọc đen trên SketchUp
    if outer_pts.length >= 8
      grp.entities.grep(Sketchup::Edge).each do |edge|
        faces = edge.faces
        next unless faces.length == 2
        angle = faces[0].normal.angle_between(faces[1].normal)
        if angle > 0.0005 && angle < 0.85 # < ~48 độ -> cạnh cung cong mượt (giữ nguyên góc vuông 90°)
          edge.soft = true
          edge.smooth = true
        end
      end
    end
    true
  end

  def apply_abf_attributes(grp, part)
    return unless part["is_board"] == true

    board_idx = part["board_index"].to_i
    profile = part["edge_band_profile"].to_s.upcase

    grp.set_attribute("ABF", "is-board", true)
    grp.set_attribute("ABF", "is-user-nesting-obj", true)
    grp.set_attribute("ABF", "board-index", board_idx)
    grp.set_attribute("ABF", "label-rotation", 0)

    if profile == "BEVELED_45"
      grp.set_attribute("ABF", "edge-band-types", EDGE_BAND_BEVELED.dup)
    elsif profile != "NONE"
      grp.set_attribute("ABF", "edge-band-types", EDGE_BAND_SINGLE.dup)
    end

    faces = grp.entities.grep(Sketchup::Face)
    return if faces.empty?

    sorted_faces = faces.sort_by { |f| -f.area }
    max_area = sorted_faces.first.area
    return if max_area <= 0.0

    label_face = sorted_faces.first
    label_face.set_attribute("ABF", "is-labeled-face", true)
    label_face.set_attribute("ABF", "is-cnced-face", true)

    return if profile == "NONE"

    edge_threshold = 0.45 * max_area
    faces.each do |f|
      next unless f.area < edge_threshold

      case profile
      when "ALL_4_EDGES"
        f.set_attribute("ABF", "edge-band-id", 0)
      when "BEVELED_45"
        if (f.normal.z.abs > 0.4 && f.normal.y.abs > 0.4) || f.normal.z < -0.9
          f.set_attribute("ABF", "edge-band-id", 1)
        else
          f.set_attribute("ABF", "edge-band-id", 0)
        end
      when "FRONT_AND_SIDE_EDGES"
        if f.normal.y > 0.9 || f.normal.x.abs > 0.9
          f.set_attribute("ABF", "edge-band-id", 0)
        end
      when "FRONT_EDGE"
        if f.normal.y > 0.9
          f.set_attribute("ABF", "edge-band-id", 0)
        end
      end
    end
  end

  def read_selection_bounds
    model = Sketchup.active_model
    return { ok: false, error: "Khong co model SketchUp dang mo." } if model.nil?

    sel = model.selection
    return { ok: false, error: "Chua chon khoi/tuong nao trong SketchUp." } if sel.empty?

    bb = Geom::BoundingBox.new
    sel.each { |ent| bb.add(ent.bounds) if ent.respond_to?(:bounds) }
    return { ok: false, error: "Selection khong co hinh hoc hop le." } if bb.empty?

    {
      ok: true,
      w: bb.width.to_mm.round(1),
      d: bb.depth.to_mm.round(1),
      h: bb.height.to_mm.round(1),
      x: bb.min.x.to_mm.round(1),
      y: bb.min.y.to_mm.round(1),
      z: bb.min.z.to_mm.round(1)
    }
  rescue => e
    { ok: false, error: e.message }
  end

  def build_in_sketchup(payload, origin = nil, replace_selected_tier1 = false)
    model = Sketchup.active_model
    raise "Khong co model SketchUp dang mo." if model.nil?

    configure_mm_units(model)
    layers_map = ensure_layers(model)
    mats_map = ensure_materials(model, payload["material_colors"])

    # Nếu thay thế tại chỗ tủ Tầng 1 đang chọn: lấy tọa độ gốc từ tủ cũ (nếu chưa truyền) và xóa sạch trong CÙNG 1 operation Ctrl+Z
    tier1_to_replace = []
    if replace_selected_tier1
      model.selection.each do |ent|
        next unless ent.valid? && ent.respond_to?(:get_attribute)

        if ent.get_attribute("MOC_V6", "tier").to_i == 1 || ent.get_attribute("MOC_V6", "is_abf_protected") == true
          tier1_to_replace << ent
        end
      end
      if origin.nil? && !tier1_to_replace.empty?
        bb = Geom::BoundingBox.new
        tier1_to_replace.each { |ent| bb.add(ent.bounds) if ent.respond_to?(:bounds) }
        unless bb.empty?
          origin = {
            "x" => bb.min.x.to_mm.round(2),
            "y" => bb.min.y.to_mm.round(2),
            "z" => bb.min.z.to_mm.round(2)
          }
        end
      end
    end

    op_label = tier1_to_replace.empty? ? "MOC Studio Build" : "MOC Studio Replace ABF"
    # BẮT BUỘC bọc trong 1 operation duy nhất để 1 lần dựng/thay thế = đúng 1 bước Ctrl+Z!
    model.start_operation(op_label, true)
    begin
      unless tier1_to_replace.empty?
        tier1_to_replace.each { |ent| ent.erase! if ent.valid? }
      end

      root_grp = model.active_entities.add_group
      root_grp.name = payload["cabinet_id"].to_s

      # Lưu metadata ẩn MỘC Tầng 1 để Smart Router nhận diện & bảo vệ chuẩn ABF khi chọn sửa
      root_grp.set_attribute("MOC_V6", "tier", 1)
      root_grp.set_attribute("MOC_V6", "cabinet_id", payload["cabinet_id"].to_s)
      root_grp.set_attribute("MOC_V6", "is_abf_protected", true)
      if payload["moc_v6_spec"].is_a?(Hash)
        spec_obj = payload["moc_v6_spec"]
        root_grp.set_attribute("MOC_V6", "cabinet_type", spec_obj["cabinet_type"].to_s)
        root_grp.set_attribute("MOC_V6", "spec_json", JSON.generate(spec_obj))
      end

      parts = payload["parts"] || []
      built_count = 0

      parts.each do |part|
        grp = root_grp.entities.add_group
        grp.name = part["id"].to_s

        layer_tag = part["layer_tag"].to_s.strip
        if !layer_tag.empty? && !layers_map.key?(layer_tag)
          layers_map[layer_tag] = model.layers[layer_tag] || model.layers.add(layer_tag)
        end
        grp.layer = layers_map[layer_tag] || layers_map["Layer0"]

        mat_name = part["material_name"].to_s.strip
        if !mat_name.empty?
          unless mats_map.key?(mat_name)
            mat = model.materials[mat_name] || model.materials.add(mat_name)
            if part["color_rgb"].is_a?(Array) && part["color_rgb"].length >= 3
              rgb = part["color_rgb"]
              mat.color = Sketchup::Color.new(rgb[0].to_i, rgb[1].to_i, rgb[2].to_i)
            end
            mats_map[mat_name] = mat
          end
          grp.material = mats_map[mat_name]
        end

        geom_type = part["geom_type"].to_s.upcase
        ok =
          if geom_type == "EXTRUDED_POLY"
            build_extruded_poly_geometry(grp, part)
          else
            build_box_geometry(grp, part["size"] || {})
          end

        unless ok
          grp.erase! if grp.valid?
          next
        end

        apply_abf_attributes(grp, part)

        p_origin = part["origin"] || {}
        ox = p_origin["x"].to_f
        oy = p_origin["y"].to_f
        oz = p_origin["z"].to_f
        tr = Geom::Transformation.translation(Geom::Point3d.new(ox.mm, oy.mm, oz.mm))

        rot_z = part["rotation_z"].to_f
        if rot_z.abs > 1e-6
          tr = tr * Geom::Transformation.rotation(
            Geom::Point3d.new(0, 0, 0),
            Geom::Vector3d.new(0, 0, 1),
            rot_z.degrees
          )
        end

        grp.transform!(tr)
        built_count += 1
      end

      if origin.is_a?(Hash)
        gx = origin["x"].to_f
        gy = origin["y"].to_f
        gz = origin["z"].to_f
        if gx.abs > 1e-6 || gy.abs > 1e-6 || gz.abs > 1e-6
          root_grp.transform!(Geom::Transformation.translation(Geom::Point3d.new(gx.mm, gy.mm, gz.mm)))
        end
      end

      model.commit_operation
      {
        ok: true,
        cabinet_id: payload["cabinet_id"].to_s,
        built_parts: built_count,
        board_count: payload["board_count"].to_i,
        replaced_count: tier1_to_replace.length
      }
    rescue => e
      model.abort_operation
      { ok: false, error: "#{e.class}: #{e.message}" }
    end
  end

  def capture_viewport(width = 1280, height = 720)
    model = Sketchup.active_model
    return { ok: false, error: "Khong co model SketchUp dang mo." } if model.nil?

    view = model.active_view
    return { ok: false, error: "Khong tim thay active_view trong SketchUp." } if view.nil?

    w = width.to_i
    h = height.to_i
    w = 1280 if w < 320 || w > 3840
    h = 720 if h < 240 || h > 2160

    tmp_png = File.join(Dir.tmpdir, "moc_viewport_#{Time.now.to_i}_#{rand(1000..9999)}.png")
    begin
      ok = view.write_image({
        filename: tmp_png,
        width: w,
        height: h,
        antialias: true,
        transparent: false
      })
      return { ok: false, error: "SketchUp write_image that bai." } unless ok && File.exist?(tmp_png)

      raw_bytes = File.binread(tmp_png)
      b64 = Base64.strict_encode64(raw_bytes)
      {
        ok: true,
        base64: b64,
        width: w,
        height: h
      }
    ensure
      File.delete(tmp_png) if File.exist?(tmp_png)
    end
  rescue => e
    { ok: false, error: "#{e.class}: #{e.message}" }
  end

  def save_render_image(base64_png, filename = nil)
    raw = base64_png.to_s.strip
    return { ok: false, error: "Du lieu anh Base64 rong." } if raw.empty?

    raw = raw.split(",", 2).last if raw.start_with?("data:")
    bytes = Base64.decode64(raw)
    return { ok: false, error: "Khong giai ma duoc du lieu PNG." } if bytes.nil? || bytes.empty?

    model = Sketchup.active_model
    model_path = (model && !model.path.to_s.strip.empty?) ? model.path.to_s : ""
    target_dir =
      if !model_path.empty? && File.exist?(model_path)
        File.join(File.dirname(model_path), "renders")
      else
        repo_root = File.expand_path(File.join(File.dirname(__FILE__), "..", ".."))
        File.join(repo_root, "output", "renders")
      end

    FileUtils.mkdir_p(target_dir)
    safe_name = filename.to_s.strip.gsub(/[^A-Za-z0-9._-]+/, "_")
    safe_name = "moc_render_#{Time.now.strftime('%Y%m%d_%H%M%S')}.png" if safe_name.empty?
    safe_name = "#{safe_name}.png" unless safe_name.downcase.end_with?(".png")

    out_path = File.join(target_dir, safe_name)
    File.binwrite(out_path, bytes)
    {
      ok: true,
      path: out_path,
      dir: target_dir
    }
  rescue => e
    { ok: false, error: "#{e.class}: #{e.message}" }
  end

  def open_folder_native(path_str)
    return if path_str.nil? || path_str.to_s.strip.empty?

    target = path_str.to_s.strip
    target = File.dirname(target) if File.file?(target)
    return unless Dir.exist?(target)

    win_path = target.tr("/", "\\")
    system("explorer.exe", win_path)
  rescue => _e
    UI.openURL("file:///#{target}") rescue nil
  end

  def show_dialog(handoff_json = nil)
    has_handoff = handoff_json && !handoff_json.to_s.strip.empty?
    if @dialog && @dialog.visible?
      @dialog.bring_to_front
      if has_handoff
        @dialog.execute_script("window.loadFromAgent && window.loadFromAgent(#{handoff_json})")
      end
      return
    end

    @pending_studio_handoff_json = has_handoff ? handoff_json.to_s : nil

    @dialog = UI::HtmlDialog.new(
      dialog_title: "MỘC Studio v6 — SketchUp Builder",
      preferences_key: "com.mocstudio.v6.builder",
      scrollable: true,
      resizable: true,
      width: 1160,
      height: 760,
      left: 80,
      top: 60,
      style: UI::HtmlDialog::STYLE_DIALOG
    )

    @dialog.add_action_callback("get_selection_bounds") do |_ctx|
      res = read_selection_bounds
      @dialog.execute_script("window.onSketchUpBounds(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("get_selection_context") do |_ctx|
      res = MocStudioV6::SelectionReader.read_context(Sketchup.active_model)
      @dialog.execute_script("window.onSketchUpSelectionContext && window.onSketchUpSelectionContext(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("get_bridge_status") do |_ctx|
      res = MocStudioV6::LiveBridge.status_summary
      @dialog.execute_script("window.onMocBridgeStatus && window.onMocBridgeStatus(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("build_in_sketchup") do |_ctx, payload_json, origin_json|
      begin
        payload = JSON.parse(payload_json.to_s)
        origin = (origin_json && !origin_json.to_s.strip.empty?) ? JSON.parse(origin_json.to_s) : nil
        res = build_in_sketchup(payload, origin)
      rescue => e
        res = { ok: false, error: e.message }
      end
      @dialog.execute_script("window.onSketchUpBuildResult(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("capture_viewport") do |_ctx, width, height|
      res = capture_viewport(width, height)
      @dialog.execute_script("window.onViewportCaptured(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("save_render_image") do |_ctx, base64_png, filename|
      res = save_render_image(base64_png, filename)
      @dialog.execute_script("window.onRenderSaved(#{JSON.generate(res)})")
    end

    @dialog.add_action_callback("open_folder") do |_ctx, folder_path|
      open_folder_native(folder_path)
    end

    @dialog.add_action_callback("studio_ready") do |_ctx|
      if @pending_studio_handoff_json && !@pending_studio_handoff_json.empty?
        payload = @pending_studio_handoff_json
        @pending_studio_handoff_json = nil
        @dialog.execute_script("window.loadFromAgent && window.loadFromAgent(#{payload})")
      end
    end

    @dialog.set_file(ui_html_path)
    @dialog.show
  end

  def show_agent_dialog
    if @agent_dialog && @agent_dialog.visible?
      @agent_dialog.bring_to_front
      return
    end

    @agent_dialog = UI::HtmlDialog.new(
      dialog_title: "MỘC Agent v6.5",
      preferences_key: "com.mocstudio.v65.agent",
      scrollable: false,
      resizable: true,
      width: 390,
      height: 660,
      left: 960,
      top: 80,
      style: UI::HtmlDialog::STYLE_DIALOG
    )

    @agent_dialog.add_action_callback("get_selection_context") do |_ctx|
      res = MocStudioV6::SelectionReader.read_context(Sketchup.active_model)
      @agent_dialog.execute_script("window.onSketchUpSelectionContext && window.onSketchUpSelectionContext(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("get_bridge_status") do |_ctx|
      res = MocStudioV6::LiveBridge.status_summary
      @agent_dialog.execute_script("window.onMocBridgeStatus && window.onMocBridgeStatus(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("toggle_live_bridge") do |_ctx|
      if MocStudioV6::LiveBridge.running?
        MocStudioV6::LiveBridge.stop
      else
        MocStudioV6::LiveBridge.start
      end
      res = MocStudioV6::LiveBridge.status_summary
      @agent_dialog.execute_script("window.onMocBridgeStatus && window.onMocBridgeStatus(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("exec_ruby_sandbox") do |_ctx, code, op_name, capture_flag|
      res = MocStudioV6::RubySandbox.execute(
        code.to_s,
        operation_name: op_name.to_s,
        capture_after: capture_flag.to_s == "1" || capture_flag == true
      )
      @agent_dialog.execute_script("window.onSandboxExecResult && window.onSandboxExecResult(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("build_in_sketchup") do |_ctx, payload_json, origin_json, replace_flag = nil|
      begin
        payload = JSON.parse(payload_json.to_s)
        origin = (origin_json && !origin_json.to_s.strip.empty?) ? JSON.parse(origin_json.to_s) : nil
        replace_tier1 = (replace_flag.to_s == "1" || replace_flag == true || replace_flag.to_s.downcase == "true")
        res = build_in_sketchup(payload, origin, replace_tier1)
      rescue => e
        res = { ok: false, error: e.message }
      end
      @agent_dialog.execute_script("window.onSketchUpBuildResult && window.onSketchUpBuildResult(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("undo_last") do |_ctx|
      Sketchup.undo
      @agent_dialog.execute_script("window.onSketchUpUndoResult && window.onSketchUpUndoResult({\"ok\":true})")
    end

    @agent_dialog.add_action_callback("capture_viewport") do |_ctx, width, height|
      res = capture_viewport(width || 1024, height || 640)
      @agent_dialog.execute_script("window.onViewportCaptured && window.onViewportCaptured(#{JSON.generate(res)})")
    end

    @agent_dialog.add_action_callback("open_studio_dialog") do |_ctx, handoff_json = nil|
      show_dialog(handoff_json)
    end

    @agent_dialog.set_file(agent_ui_html_path)
    @agent_dialog.show
  end

  unless file_loaded?(__FILE__)
    cmd = UI::Command.new("MOC Studio") { MocStudioV6.show_dialog }
    cmd.tooltip = "Mo bang dieu khien MOC Studio v6"
    cmd.status_bar_text = "MOC Studio v6 — Tu dong chia khoang, chuan ABF, BOM & MEP 2D"
    cmd.menu_text = "MOC Studio"

    cmd_agent = UI::Command.new("MOC Agent") { MocStudioV6.show_agent_dialog }
    cmd_agent.tooltip = "Mo cua so chat noi gon MOC Agent v6.5 (390x660 goc phai)"
    cmd_agent.status_bar_text = "MOC Agent v6.5 — Chat dung vach cong, phao chi, cau thang, Kho Ham & Bao ve ABF"
    cmd_agent.menu_text = "MOC Agent (Chat Noi)"

    cmd_bridge = UI::Command.new("MOC Live Bridge") { MocStudioV6::LiveBridge.toggle }
    cmd_bridge.tooltip = "Bat/tat cau noi Antigravity Live Bridge (:8000)"
    cmd_bridge.status_bar_text = "MOC Live Bridge — Ket noi truc tiep Antigravity & Sandbox Ruby"
    cmd_bridge.menu_text = "MOC Live Bridge (Bat/Tat)"

    ext_menu = UI.menu("Extensions")
    ext_menu.add_item(cmd)
    ext_menu.add_item(cmd_agent)
    ext_menu.add_item(cmd_bridge)

    toolbar = UI::Toolbar.new("MOC Studio v6")
    toolbar.add_item(cmd)
    toolbar.add_item(cmd_agent)
    toolbar.add_item(cmd_bridge)
    toolbar.restore

    # Tự động khởi chạy Live Bridge bất đồng bộ sau khi event loop SketchUp sẵn sàng (tự lùi nhịp 3s nếu FastAPI chưa bật)
    UI.start_timer(1.0, false) { MocStudioV6::LiveBridge.start }

    file_loaded(__FILE__)
  end
end
