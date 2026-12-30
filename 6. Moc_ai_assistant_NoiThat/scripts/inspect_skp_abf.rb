# MỘC v5.5.1 (Task 18 — GĐ 2) — Script Ruby quét cấu trúc & thuộc tính ABF trong SketchUp 2023
# Hỗ trợ 2 chế độ:
#   1) Chạy trực tiếp trong Ruby Console:
#        load "E:/Antigravity/6. Moc_ai_assistant_NoiThat/scripts/inspect_skp_abf.rb"
#        MocAbfInspector.run(mode: :abf_only)
#        MocAbfInspector.run(mode: :selection)
#        MocAbfInspector.run(mode: :all)
#   2) Chạy headless qua -RubyStartup (được scripts/run_skp_abf_inspect.py thay __JOB_DIR__ & __INSPECT_MODE__)

require "sketchup.rb"
require "json"
require "fileutils"

module MocAbfInspector
  INCH_TO_MM = 25.4
  MAX_STRING_LEN = 500
  MAX_ARRAY_ITEMS = 100
  MAX_FACE_SAMPLES = 5

  JOB_DIR = "__JOB_DIR__"
  INSPECT_MODE = "__INSPECT_MODE__"

  module_function

  def sanitize_string(str)
    s = str.to_s.dup
    s = s.encode("UTF-8", invalid: :replace, undef: :replace, replace: "?")
    if s.length > MAX_STRING_LEN
      "#{s[0, MAX_STRING_LEN]}..."
    else
      s
    end
  rescue => _e
    s.to_s[0, MAX_STRING_LEN]
  end

  def safe_json_value(val, depth = 0)
    return nil if val.nil?
    return sanitize_string(val.to_s) if depth > 6

    case val
    when TrueClass, FalseClass, Integer
      val
    when Length
      (val.to_f * INCH_TO_MM).round(3)
    when Float
      if val.nan? || val.infinite?
        val.to_s
      else
        val.round(4)
      end
    when Geom::Point3d
      [
        (val.x.to_f * INCH_TO_MM).round(3),
        (val.y.to_f * INCH_TO_MM).round(3),
        (val.z.to_f * INCH_TO_MM).round(3)
      ]
    when Geom::Vector3d
      [
        val.x.to_f.round(4),
        val.y.to_f.round(4),
        val.z.to_f.round(4)
      ]
    when Sketchup::Color
      {
        "r" => val.red,
        "g" => val.green,
        "b" => val.blue,
        "a" => val.alpha
      }
    when Array
      val.first(MAX_ARRAY_ITEMS).map { |item| safe_json_value(item, depth + 1) }
    when Hash
      out = {}
      val.each do |k, v|
        out[sanitize_string(k)] = safe_json_value(v, depth + 1)
      end
      out
    when String
      sanitize_string(val)
    else
      sanitize_string(val.to_s)
    end
  end

  def dump_attr_dicts(entity)
    result = {}
    return result if entity.nil? || !entity.respond_to?(:attribute_dictionaries)

    dicts = entity.attribute_dictionaries
    return result if dicts.nil?

    dicts.each do |dict|
      next if dict.nil?

      dict_name = sanitize_string(dict.name)
      entries = {}
      dict.each_pair do |k, v|
        entries[sanitize_string(k)] = safe_json_value(v)
      end
      result[dict_name] = entries
    end
    result
  rescue => _e
    result
  end

  def has_abf_dict_name?(dict_hash)
    return false unless dict_hash.is_a?(Hash)

    dict_hash.keys.any? { |k| k.to_s =~ /abf/i }
  end

  def is_abf_or_board?(_entity, local_dims_mm, dicts, face_dicts)
    return true if has_abf_dict_name?(dicts) || has_abf_dict_name?(face_dicts)
    return false unless local_dims_mm.is_a?(Array) && local_dims_mm.length == 3

    sorted = local_dims_mm.map { |v| v.to_f.abs }.sort
    min_dim, mid_dim, max_dim = sorted
    min_dim >= 4.0 && min_dim <= 38.0 &&
      mid_dim >= 30.0 && max_dim >= 30.0 &&
      mid_dim < 4000.0 && max_dim < 4000.0
  end

  def extract_scale_factors(transformation)
    t = transformation.to_a
    sx = Math.sqrt(t[0] * t[0] + t[1] * t[1] + t[2] * t[2])
    sy = Math.sqrt(t[4] * t[4] + t[5] * t[5] + t[6] * t[6])
    sz = Math.sqrt(t[8] * t[8] + t[9] * t[9] + t[10] * t[10])
    [sx, sy, sz]
  end

  def compute_world_bbox_mm(bounds, world_tr)
    return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0] if bounds.nil? || bounds.empty?

    xs = []
    ys = []
    zs = []
    (0..7).each do |idx|
      pt = bounds.corner(idx).transform(world_tr)
      xs << (pt.x.to_f * INCH_TO_MM)
      ys << (pt.y.to_f * INCH_TO_MM)
      zs << (pt.z.to_f * INCH_TO_MM)
    end
    [
      xs.min.round(1), ys.min.round(1), zs.min.round(1),
      xs.max.round(1), ys.max.round(1), zs.max.round(1)
    ]
  end

  def summarize_face_attrs(faces)
    summary = {}
    faces.each do |face|
      fdicts = dump_attr_dicts(face)
      next if fdicts.empty?

      fdicts.each do |dict_name, kv|
        bucket = summary[dict_name] ||= { "face_count" => 0, "keys" => {} }
        bucket["face_count"] += 1
        kv.each do |k, v|
          samples = bucket["keys"][k] ||= []
          if samples.length < MAX_FACE_SAMPLES && !samples.include?(v)
            samples << v
          end
        end
      end
    end
    summary
  end

  def resolve_materials(entity, faces)
    front_name = entity.material ? sanitize_string(entity.material.display_name) : nil
    back_name = nil

    if front_name.nil?
      faces.each do |f|
        if f.material
          front_name = sanitize_string(f.material.display_name)
          break
        end
      end
    end

    faces.each do |f|
      if f.back_material
        back_name = sanitize_string(f.back_material.display_name)
        break
      end
    end

    [front_name, back_name]
  end

  def inspect_entities(entities, mode: :abf_only, parent_path: [], results: [], stats: {}, parent_transform: Geom::Transformation.new)
    stats[:visited_containers] ||= 0
    stats[:leaf_candidates] ||= 0

    entities.each do |entity|
      next unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)

      stats[:visited_containers] += 1
      defn = entity.definition
      next if defn.nil?

      world_tr = parent_transform * entity.transformation
      entity_type = entity.is_a?(Sketchup::Group) ? "Group" : "ComponentInstance"
      ent_name = sanitize_string(entity.name.to_s.strip)
      def_name = sanitize_string(defn.name.to_s.strip)
      node_label = !ent_name.empty? ? ent_name : (!def_name.empty? ? def_name : "#{entity_type}_#{entity.entityID}")

      faces = defn.entities.grep(Sketchup::Face)
      sub_containers = defn.entities.select do |child|
        child.is_a?(Sketchup::Group) || child.is_a?(Sketchup::ComponentInstance)
      end

      unless faces.empty?
        stats[:leaf_candidates] += 1
        bb = defn.bounds
        sx, sy, sz = extract_scale_factors(world_tr)
        dx = (bb.max.x - bb.min.x).to_f.abs * sx * INCH_TO_MM
        dy = (bb.max.y - bb.min.y).to_f.abs * sy * INCH_TO_MM
        dz = (bb.max.z - bb.min.z).to_f.abs * sz * INCH_TO_MM
        local_dims_mm = [dx.round(1), dy.round(1), dz.round(1)]
        sorted_dims_mm = local_dims_mm.sort.map { |v| v.round(1) }
        world_bbox_mm = compute_world_bbox_mm(bb, world_tr)

        instance_attrs = dump_attr_dicts(entity)
        definition_attrs = dump_attr_dicts(defn)
        face_attrs_summary = summarize_face_attrs(faces)
        merged_dicts = instance_attrs.merge(definition_attrs)
        has_abf = has_abf_dict_name?(merged_dicts) || has_abf_dict_name?(face_attrs_summary)
        is_board = is_abf_or_board?(entity, local_dims_mm, merged_dicts, face_attrs_summary)

        if mode == :all || mode == :selection || is_board
          front_mat, back_mat = resolve_materials(entity, faces)
          layer_tag = entity.layer ? sanitize_string(entity.layer.name) : "Untagged"
          results << {
            "entity_type" => entity_type,
            "name" => ent_name,
            "definition_name" => def_name,
            "parent_path" => parent_path.dup,
            "layer_tag" => layer_tag,
            "material_name" => front_mat,
            "back_material_name" => back_mat,
            "local_dims_mm" => local_dims_mm,
            "sorted_dims_mm" => sorted_dims_mm,
            "world_bbox_mm" => world_bbox_mm,
            "face_count" => faces.length,
            "has_abf_attrs" => has_abf,
            "is_board_shape" => is_board,
            "instance_attrs" => instance_attrs,
            "definition_attrs" => definition_attrs,
            "face_attrs_summary" => face_attrs_summary
          }
        end
      end

      unless sub_containers.empty?
        inspect_entities(
          sub_containers,
          mode: mode,
          parent_path: parent_path + [node_label],
          results: results,
          stats: stats,
          parent_transform: world_tr
        )
      end
    end

    results
  end

  def collect_model_info(model)
    materials = []
    if model.materials
      model.materials.each do |m|
        c = m.color
        materials << {
          "name" => sanitize_string(m.name),
          "display_name" => sanitize_string(m.display_name),
          "color" => c ? { "r" => c.red, "g" => c.green, "b" => c.blue, "a" => c.alpha } : nil
        }
      end
    end

    layers = []
    if model.layers
      model.layers.each do |l|
        layers << sanitize_string(l.name)
      end
    end

    units_info = {}
    if model.options && model.options["UnitsOptions"]
      uo = model.options["UnitsOptions"]
      units_info = {
        "length_unit" => uo["LengthUnit"],
        "length_format" => uo["LengthFormat"],
        "length_precision" => uo["LengthPrecision"]
      }
    end

    {
      "title" => sanitize_string(model.title),
      "path" => sanitize_string(model.path),
      "units" => units_info,
      "materials" => materials,
      "layers" => layers,
      "model_attrs" => dump_attr_dicts(model)
    }
  end

  def run(mode: :abf_only, out_path: nil)
    model = Sketchup.active_model
    raise "Sketchup.active_model is nil" if model.nil?

    mode_sym = mode.to_sym
    root_entities = (mode_sym == :selection) ? model.selection.to_a : model.entities.to_a
    raw_results = []
    stats = {}

    inspect_entities(root_entities, mode: mode_sym, parent_path: [], results: raw_results, stats: stats)

    board_fallback = false
    final_boards = raw_results
    if mode_sym == :abf_only
      abf_boards = raw_results.select { |b| b["has_abf_attrs"] }
      if !abf_boards.empty?
        final_boards = abf_boards
      else
        board_fallback = true
        final_boards = raw_results.select { |b| b["is_board_shape"] }
      end
    end

    model_info = collect_model_info(model)
    payload = {
      "schema_version" => "moc_abf_dump_v1",
      "mode" => mode_sym.to_s,
      "board_fallback" => board_fallback,
      "stats" => {
        "visited_containers" => stats[:visited_containers] || 0,
        "leaf_candidates" => stats[:leaf_candidates] || 0,
        "exported_boards" => final_boards.length
      },
      "model_info" => model_info,
      "boards" => final_boards
    }

    target_path = out_path
    if target_path.nil? || target_path.to_s.strip.empty?
      base_dir = (!model.path.to_s.empty? && File.exist?(model.path)) ? File.dirname(model.path) : Dir.pwd
      stem = (!model.title.to_s.empty?) ? model.title : "untitled"
      target_path = File.join(base_dir, "#{stem}_abf_dump.json")
    end

    FileUtils.mkdir_p(File.dirname(target_path))
    File.open(target_path, "w:UTF-8") do |f|
      f.write(JSON.pretty_generate(payload))
    end

    puts "[MocAbfInspector] Exported #{final_boards.length} boards (mode=#{mode_sym}, board_fallback=#{board_fallback}) -> #{target_path}"
    target_path
  end

  def inspect_definition_silently(model, skp_path, mode: :abf_only, out_path:, source_name: nil)
    defn = begin
      model.definitions.load(skp_path, allow_newer: true)
    rescue ArgumentError
      model.definitions.load(skp_path)
    end
    raise "Khong nap duoc ComponentDefinition tu file: #{skp_path}" if defn.nil?

    begin
      mode_sym = mode.to_sym
      root_entities = defn.entities.to_a
      raw_results = []
      stats = {}

      inspect_entities(root_entities, mode: mode_sym, parent_path: [], results: raw_results, stats: stats)

      board_fallback = false
      final_boards = raw_results
      if mode_sym == :abf_only
        abf_boards = raw_results.select { |b| b["has_abf_attrs"] }
        if !abf_boards.empty?
          final_boards = abf_boards
        else
          board_fallback = true
          final_boards = raw_results.select { |b| b["is_board_shape"] }
        end
      end

      model_info = collect_model_info(model)
      model_info["title"] = sanitize_string(source_name || File.basename(skp_path.to_s, ".*"))
      model_info["path"] = sanitize_string(skp_path)
      defn_attrs = dump_attr_dicts(defn)
      unless defn_attrs.empty?
        model_info["model_attrs"] = (model_info["model_attrs"] || {}).merge(defn_attrs)
      end

      payload = {
        "schema_version" => "moc_abf_dump_v1",
        "mode" => mode_sym.to_s,
        "board_fallback" => board_fallback,
        "stats" => {
          "visited_containers" => stats[:visited_containers] || 0,
          "leaf_candidates" => stats[:leaf_candidates] || 0,
          "exported_boards" => final_boards.length
        },
        "model_info" => model_info,
        "boards" => final_boards
      }

      FileUtils.mkdir_p(File.dirname(out_path))
      File.open(out_path, "w:UTF-8") do |f|
        f.write(JSON.pretty_generate(payload))
      end

      {
        "exported_boards" => final_boards.length,
        "board_fallback" => board_fallback,
        "visited_containers" => stats[:visited_containers] || 0,
        "leaf_candidates" => stats[:leaf_candidates] || 0,
        "out_path" => out_path
      }
    ensure
      model.definitions.purge_unused rescue nil
    end
  end

  def write_headless_error(job_dir, msg)
    err_file = File.join(job_dir, "ERROR.log")
    File.open(err_file, "w:UTF-8") { |f| f.write(msg.to_s) }
  rescue => _e
    # ignore
  end

  def run_headless(attempt = 0)
    begin
      model = Sketchup.active_model
      if model.nil?
        if attempt < 10
          UI.start_timer(0.5, false) { run_headless(attempt + 1) }
          return
        else
          write_headless_error(JOB_DIR, "Sketchup.active_model van la nil sau 10 lan thu.")
          Sketchup.quit rescue nil
          return
        end
      end

      mode_placeholder = "__" + "INSPECT_MODE__"
      mode_sym = (INSPECT_MODE == mode_placeholder || INSPECT_MODE.to_s.strip.empty?) ? :abf_only : INSPECT_MODE.to_sym
      manifest_path = File.join(JOB_DIR, "manifest.json")
      raise "Khong tim thay manifest.json tai #{manifest_path}" unless File.exist?(manifest_path)

      manifest_items = JSON.parse(File.read(manifest_path, encoding: "UTF-8"))
      raise "manifest.json khong phai mang hop le" unless manifest_items.is_a?(Array)

      results = []
      succeeded = 0
      failed = 0

      manifest_items.each do |item|
        input_skp = item["input_skp"].to_s
        out_json = item["out_json"].to_s
        source_name = item["source_name"].to_s

        begin
          summary = inspect_definition_silently(
            model,
            input_skp,
            mode: mode_sym,
            out_path: out_json,
            source_name: source_name
          )
          succeeded += 1
          results << {
            "source_name" => source_name,
            "input_skp" => input_skp,
            "out_json" => out_json,
            "status" => "OK",
            "exported_boards" => summary["exported_boards"],
            "board_fallback" => summary["board_fallback"]
          }
        rescue Exception => item_err
          failed += 1
          results << {
            "source_name" => source_name,
            "input_skp" => input_skp,
            "out_json" => out_json,
            "status" => "ERROR",
            "error" => "#{item_err.class}: #{item_err.message}"
          }
        end
      end

      batch_result_path = File.join(JOB_DIR, "batch_result.json")
      batch_payload = {
        "mode" => mode_sym.to_s,
        "total" => manifest_items.length,
        "succeeded" => succeeded,
        "failed" => failed,
        "results" => results
      }
      File.open(batch_result_path, "w:UTF-8") do |f|
        f.write(JSON.pretty_generate(batch_payload))
      end

      flag_tmp = File.join(JOB_DIR, "SUCCESS.flag.tmp")
      flag_final = File.join(JOB_DIR, "SUCCESS.flag")
      File.open(flag_tmp, "w:UTF-8") do |f|
        f.write("OK|mode=#{mode_sym}|total=#{manifest_items.length}|succeeded=#{succeeded}|failed=#{failed}|pid=#{Process.pid}\n")
      end
      File.rename(flag_tmp, flag_final)
    rescue Exception => e
      write_headless_error(JOB_DIR, "#{e.class}: #{e.message}\n#{(e.backtrace || []).join("\n")}")
    ensure
      UI.start_timer(0.3, false) { Sketchup.quit rescue nil }
    end
  end
end

if !MocAbfInspector::JOB_DIR.to_s.strip.empty? && MocAbfInspector::JOB_DIR != ("__" + "JOB_DIR__")
  File.open(File.join(MocAbfInspector::JOB_DIR, "STARTED.log"), "w") { |f| f.write("STARTED pid=#{Process.pid} time=#{Time.now}\n") } rescue nil
  UI.start_timer(1.0, false) { MocAbfInspector.run_headless(0) }
end
