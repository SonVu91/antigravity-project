# MỘC v5.5.1 (Task 19 — GĐ 2) — Script Ruby dựng tủ SketchUp chuẩn ABF & xuất ép VERSION_2020
# Placeholder __JOB_DIR__ chỉ được thay ở dòng gán hằng JOB_DIR bởi agents/skp_exporter.py.

require "sketchup.rb"
require "json"
require "fileutils"

module MocSkpAbfExporter
  JOB_DIR = "__JOB_DIR__"

  LAYER_NAMES = [
    "Layer0",
    "2. Canh",
    "3. ngan keo",
    "TAM BO CONG",
    "phao",
    "6. Da mat bep",
    "6. Kinh op bep",
    "9. Phu kien"
  ].freeze

  MATERIAL_SPECS = {
    "Mdf Thung 17mm" => { color: [214, 194, 165], alpha: 1.0 },
    "Mdf Canh 17mm"  => { color: [238, 232, 220], alpha: 1.0 },
    "Mdf Hau 6mm"    => { color: [185, 165, 138], alpha: 1.0 },
    "Nhua WPB 17mm"  => { color: [232, 245, 240], alpha: 1.0 },
    "Da Mat Bep"     => { color: [242, 242, 244], alpha: 1.0 },
    "Kinh Op Bep"    => { color: [155, 212, 205], alpha: 0.72 },
    "Canh Kinh"      => { color: [160, 210, 235], alpha: 0.35 },
    "Nhom Khung"     => { color: [55, 60, 68],    alpha: 1.0 },
    "Inox Phu Kien"  => { color: [185, 192, 200], alpha: 1.0 }
  }.freeze

  EDGE_BAND_SINGLE = [0, "Nẹp đơn", 1.0, "#cc28b4", 0].freeze
  EDGE_BAND_BEVELED = [0, "Nẹp đơn", 1.0, "#cc28b4", 0, 1, "VÁT CẠNH", 0.0, "#6a9c61", 0].freeze

  module_function

  def write_error(job_dir, msg)
    err_file = File.join(job_dir, "ERROR.log")
    File.open(err_file, "w:UTF-8") { |f| f.write(msg.to_s) }
  rescue => _e
    # ignore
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

  def ensure_materials(model)
    mats_map = {}
    MATERIAL_SPECS.each do |mname, spec|
      mat = model.materials[mname] || model.materials.add(mname)
      r, g, b = spec[:color]
      mat.color = Sketchup::Color.new(r, g, b)
      mat.alpha = spec[:alpha] if spec[:alpha] < 1.0
      mats_map[mname] = mat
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
        if f.normal.z < -0.9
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

  def build_from_payload(model, payload)
    configure_mm_units(model)
    layers_map = ensure_layers(model)
    mats_map = ensure_materials(model)

    model.start_operation("MOC_Export_SKP_ABF", true)
    model.active_entities.clear!

    root_grp = model.active_entities.add_group
    root_grp.name = payload["cabinet_id"].to_s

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
          mats_map[mat_name] = model.materials[mat_name] || model.materials.add(mat_name)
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

      origin = part["origin"] || {}
      ox = origin["x"].to_f
      oy = origin["y"].to_f
      oz = origin["z"].to_f
      tr = Geom::Transformation.translation(Geom::Point3d.new(ox.mm, oy.mm, oz.mm))

      rot_z = part["rotation_z"].to_f
      if rot_z.abs > 1e-6
        tr = tr * Geom::Transformation.rotation(Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1), rot_z.degrees)
      end

      grp.transform!(tr)
      built_count += 1
    end

    model.commit_operation
    built_count
  end

  def run_headless(attempt = 0)
    begin
      model = Sketchup.active_model
      if model.nil?
        if attempt < 10
          UI.start_timer(0.5, false) { run_headless(attempt + 1) }
          return
        else
          write_error(JOB_DIR, "Sketchup.active_model van la nil sau 10 lan thu.")
          Sketchup.quit rescue nil
          return
        end
      end

      payload_path = File.join(JOB_DIR, "export_payload.json")
      raise "Khong tim thay export_payload.json tai #{payload_path}" unless File.exist?(payload_path)

      payload = JSON.parse(File.read(payload_path, encoding: "UTF-8"))
      built_count = build_from_payload(model, payload)

      out_skp = File.join(JOB_DIR, "output_v2020.skp")
      saved = model.save(out_skp, Sketchup::Model::VERSION_2020)
      if !saved || !File.exist?(out_skp) || File.size(out_skp) <= 0
        raise "Luu file SKP VERSION_2020 that bai hoac size == 0."
      end

      flag_tmp = File.join(JOB_DIR, "SUCCESS.flag.tmp")
      flag_final = File.join(JOB_DIR, "SUCCESS.flag")
      File.open(flag_tmp, "w:UTF-8") do |f|
        f.write("OK|version=2020|built=#{built_count}|size=#{File.size(out_skp)}|pid=#{Process.pid}\n")
      end
      File.rename(flag_tmp, flag_final)
    rescue Exception => e
      write_error(JOB_DIR, "#{e.class}: #{e.message}\n#{(e.backtrace || []).join("\n")}")
    ensure
      UI.start_timer(0.3, false) { Sketchup.quit rescue nil }
    end
  end
end

if !MocSkpAbfExporter::JOB_DIR.to_s.strip.empty? && MocSkpAbfExporter::JOB_DIR != ("__" + "JOB_DIR__")
  File.open(File.join(MocSkpAbfExporter::JOB_DIR, "STARTED.log"), "w:UTF-8") do |f|
    f.write("STARTED pid=#{Process.pid} time=#{Time.now}\n")
  end rescue nil
  UI.start_timer(0.5, false) { MocSkpAbfExporter.run_headless(0) }
end
