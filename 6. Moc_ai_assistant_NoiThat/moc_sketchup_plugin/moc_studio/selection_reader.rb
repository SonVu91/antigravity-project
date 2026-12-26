# MỘC v6.5 (GĐ A) — Deep Selection Reader & Scene Summary cho SketchUp 2023+
# Đọc sâu đa ngữ cảnh: Face (pháp tuyến + loop), Edge/Curve/Arc, CAD 2D Group,
# BoundingBox và tag metadata ẩn `MOC_V6` của tủ Tầng 1 (bảo vệ chuẩn ABF).

require "sketchup.rb"
require "json"

module MocStudioV6
  module SelectionReader
    MAX_FACES = 20
    MAX_PATHS = 40
    MAX_GROUPS = 20
    MAX_CAD_SEGMENTS = 200

    module_function

    def point_to_mm(pt)
      [pt.x.to_mm.round(2), pt.y.to_mm.round(2), pt.z.to_mm.round(2)]
    end

    def vector_to_arr(vec)
      v = vec.length > 1e-9 ? vec.normalize : Geom::Vector3d.new(0, 0, 1)
      [v.x.round(4), v.y.round(4), v.z.round(4)]
    end

    def bounds_to_hash(bb)
      {
        "w" => bb.width.to_mm.round(1),
        "d" => bb.depth.to_mm.round(1),
        "h" => bb.height.to_mm.round(1),
        "x" => bb.min.x.to_mm.round(1),
        "y" => bb.min.y.to_mm.round(1),
        "z" => bb.min.z.to_mm.round(1)
      }
    end

    def extract_moc_tier1_metadata(entity)
      return nil unless entity && entity.respond_to?(:get_attribute)

      tier = entity.get_attribute("MOC_V6", "tier")
      spec_str = entity.get_attribute("MOC_V6", "spec_json")
      return nil if tier.nil? && (spec_str.nil? || spec_str.to_s.strip.empty?)

      parsed_spec = nil
      if spec_str && !spec_str.to_s.strip.empty?
        begin
          parsed_spec = JSON.parse(spec_str.to_s)
        rescue => _e
          parsed_spec = nil
        end
      end

      {
        "tier" => (tier || 1).to_i,
        "cabinet_id" => entity.get_attribute("MOC_V6", "cabinet_id").to_s,
        "cabinet_type" => entity.get_attribute("MOC_V6", "cabinet_type").to_s,
        "is_abf_protected" => entity.get_attribute("MOC_V6", "is_abf_protected") != false,
        "group_name" => entity.respond_to?(:name) ? entity.name.to_s : "",
        "spec" => parsed_spec
      }
    end

    def find_tier1_in_selection_or_path(model, selection)
      selection.each do |ent|
        meta = extract_moc_tier1_metadata(ent)
        return meta if meta
      end

      path = model.active_path
      if path.is_a?(Array)
        path.reverse_each do |ancestor|
          meta = extract_moc_tier1_metadata(ancestor)
          return meta if meta
        end
      end

      nil
    end

    def classify_face_orientation(normal)
      nz = normal.z
      return "horizontal_up" if nz > 0.95
      return "horizontal_down" if nz < -0.95
      return "vertical_wall" if nz.abs < 0.05

      "sloped"
    end

    def compute_face_local_dims(outer_pts, normal)
      return [0.0, 0.0] if outer_pts.length < 3

      n = normal.normalize
      ref = n.z.abs < 0.9 ? Geom::Vector3d.new(0, 0, 1) : Geom::Vector3d.new(1, 0, 0)
      u_axis = ref.cross(n)
      u_axis = Geom::Vector3d.new(1, 0, 0) if u_axis.length < 1e-6
      u_axis.normalize!
      v_axis = n.cross(u_axis).normalize

      origin = outer_pts.first
      us = []
      vs = []
      outer_pts.each do |p|
        d = p - origin
        us << d.dot(u_axis)
        vs << d.dot(v_axis)
      end

      w_mm = ((us.max - us.min).to_mm).round(1)
      h_mm = ((vs.max - vs.min).to_mm).round(1)
      [w_mm, h_mm]
    end

    def serialize_face(face, tr)
      outer_pts = face.outer_loop.vertices.map { |v| v.position.transform(tr) }
      inner_loops = face.loops.reject(&:outer?).map do |lp|
        lp.vertices.map { |v| point_to_mm(v.position.transform(tr)) }
      end

      n_world = face.normal.transform(tr)
      n_world = n_world.length > 1e-9 ? n_world.normalize : Geom::Vector3d.new(0, 0, 1)

      # Tính tâm trung bình outer loop
      cx = outer_pts.inject(0.0) { |s, p| s + p.x } / outer_pts.length
      cy = outer_pts.inject(0.0) { |s, p| s + p.y } / outer_pts.length
      cz = outer_pts.inject(0.0) { |s, p| s + p.z } / outer_pts.length
      center_pt = Geom::Point3d.new(cx, cy, cz)

      w_mm, h_mm = compute_face_local_dims(outer_pts, n_world)
      area_mm2 = (face.area * (25.4 * 25.4)).round(1)

      {
        "entity_id" => face.entityID,
        "area_mm2" => area_mm2,
        "normal" => vector_to_arr(n_world),
        "plane_orientation" => classify_face_orientation(n_world),
        "center_mm" => point_to_mm(center_pt),
        "width_mm" => w_mm,
        "height_mm" => h_mm,
        "outer_loop_mm" => outer_pts.map { |p| point_to_mm(p) },
        "inner_loops_mm" => inner_loops,
        "material_name" => face.material ? face.material.display_name.to_s : "",
        "layer_name" => face.layer ? face.layer.name.to_s : "Layer0"
      }
    end

    def chain_loose_edges(edges, tr)
      return [] if edges.empty?

      remaining = edges.dup
      chains = []

      while !remaining.empty? && chains.length < MAX_PATHS
        seed = remaining.shift
        pts = [seed.start.position.transform(tr), seed.end.position.transform(tr)]
        total_len = seed.length

        extended = true
        while extended
          extended = false
          remaining.each_with_index do |e, idx|
            p0 = e.start.position.transform(tr)
            p1 = e.end.position.transform(tr)
            if p0.distance(pts.last) < 0.05.mm
              pts << p1
              total_len += e.length
              remaining.delete_at(idx)
              extended = true
              break
            elsif p1.distance(pts.last) < 0.05.mm
              pts << p0
              total_len += e.length
              remaining.delete_at(idx)
              extended = true
              break
            elsif p1.distance(pts.first) < 0.05.mm
              pts.unshift(p0)
              total_len += e.length
              remaining.delete_at(idx)
              extended = true
              break
            elsif p0.distance(pts.first) < 0.05.mm
              pts.unshift(p1)
              total_len += e.length
              remaining.delete_at(idx)
              extended = true
              break
            end
          end
        end

        is_closed = pts.length >= 3 && pts.first.distance(pts.last) < 0.1.mm
        chains << {
          "is_arc" => false,
          "is_closed" => is_closed,
          "length_mm" => total_len.to_mm.round(1),
          "point_count" => pts.length,
          "points_mm" => pts.map { |p| point_to_mm(p) }
        }
      end

      chains
    end

    def serialize_edges_and_curves(edges, tr)
      paths = []
      seen_curves = {}
      loose_edges = []

      edges.each do |edge|
        curve = edge.curve
        if curve
          next if seen_curves[curve.object_id]

          seen_curves[curve.object_id] = true
          pts = curve.vertices.map { |v| v.position.transform(tr) }
          is_closed = pts.length >= 3 && pts.first.distance(pts.last) < 0.1.mm
          info = {
            "is_arc" => curve.is_a?(Sketchup::ArcCurve),
            "is_closed" => is_closed,
            "length_mm" => curve.length.to_mm.round(1),
            "point_count" => pts.length,
            "points_mm" => pts.map { |p| point_to_mm(p) }
          }
          if curve.is_a?(Sketchup::ArcCurve)
            info["radius_mm"] = curve.radius.to_mm.round(2)
            info["center_mm"] = point_to_mm(curve.center.transform(tr))
            info["normal"] = vector_to_arr(curve.normal.transform(tr))
            info["start_angle_deg"] = curve.start_angle.radians.round(2)
            info["end_angle_deg"] = curve.end_angle.radians.round(2)
          end
          paths << info
          break if paths.length >= MAX_PATHS
        else
          loose_edges << edge
        end
      end

      if paths.length < MAX_PATHS && !loose_edges.empty?
        chained = chain_loose_edges(loose_edges, tr)
        chained.each do |ch|
          paths << ch
          break if paths.length >= MAX_PATHS
        end
      end

      paths
    end

    def serialize_group_or_component(ent, parent_tr)
      local_tr = parent_tr * ent.transformation
      ents = ent.is_a?(Sketchup::Group) ? ent.entities : ent.definition.entities
      bb = ent.bounds
      bounds_h = bounds_to_hash(bb)

      edge_list = ents.grep(Sketchup::Edge)
      face_list = ents.grep(Sketchup::Face)
      sub_groups = ents.grep(Sketchup::Group).length + ents.grep(Sketchup::ComponentInstance).length

      is_cad_2d = (bounds_h["h"] <= 1.0 && edge_list.length >= 2 && face_list.empty?)
      cad_segments = []
      if is_cad_2d
        edge_list.first(MAX_CAD_SEGMENTS).each do |e|
          p0 = e.start.position.transform(local_tr)
          p1 = e.end.position.transform(local_tr)
          cad_segments << [point_to_mm(p0), point_to_mm(p1)]
        end
      end

      tier1_meta = extract_moc_tier1_metadata(ent)

      {
        "entity_id" => ent.entityID,
        "entity_type" => ent.is_a?(Sketchup::Group) ? "Group" : "ComponentInstance",
        "name" => ent.name.to_s,
        "definition_name" => ent.respond_to?(:definition) ? ent.definition.name.to_s : "",
        "layer_name" => ent.layer ? ent.layer.name.to_s : "Layer0",
        "material_name" => ent.material ? ent.material.display_name.to_s : "",
        "bounds_mm" => bounds_h,
        "edge_count" => edge_list.length,
        "face_count" => face_list.length,
        "child_group_count" => sub_groups,
        "is_cad_2d" => is_cad_2d,
        "cad_segments_mm" => cad_segments,
        "is_moc_tier1" => !tier1_meta.nil?
      }
    end

    def read_context(model = Sketchup.active_model)
      return { "ok" => false, "error" => "Khong co model SketchUp dang mo." } if model.nil?

      sel = model.selection
      if sel.empty?
        return {
          "ok" => true,
          "selection_count" => 0,
          "selection_kind" => "empty",
          "bounds" => nil,
          "moc_tier1" => nil,
          "faces" => [],
          "paths" => [],
          "groups" => []
        }
      end

      edit_tr = model.respond_to?(:edit_transform) ? model.edit_transform : Geom::Transformation.new

      bb = Geom::BoundingBox.new
      sel.each { |ent| bb.add(ent.bounds) if ent.respond_to?(:bounds) }
      bounds_h = bb.empty? ? nil : bounds_to_hash(bb)

      tier1_meta = find_tier1_in_selection_or_path(model, sel)

      selected_faces = sel.grep(Sketchup::Face)
      selected_edges = sel.grep(Sketchup::Edge)
      selected_groups = sel.select { |e| e.is_a?(Sketchup::Group) || e.is_a?(Sketchup::ComponentInstance) }

      faces_data = selected_faces.first(MAX_FACES).map { |f| serialize_face(f, edit_tr) }
      paths_data = serialize_edges_and_curves(selected_edges, edit_tr)
      groups_data = selected_groups.first(MAX_GROUPS).map { |g| serialize_group_or_component(g, edit_tr) }

      kind =
        if !tier1_meta.nil?
          "moc_tier1_cabinet"
        elsif !faces_data.empty? && groups_data.empty? && paths_data.empty?
          "face"
        elsif !paths_data.empty? && faces_data.empty? && groups_data.empty?
          "curve_path"
        elsif !groups_data.empty? && groups_data.all? { |g| g["is_cad_2d"] }
          "cad_2d_group"
        elsif !groups_data.empty? && faces_data.empty? && paths_data.empty?
          "group_or_component"
        else
          "mixed"
        end

      {
        "ok" => true,
        "selection_count" => sel.length,
        "selection_kind" => kind,
        "bounds" => bounds_h,
        "moc_tier1" => tier1_meta,
        "faces" => faces_data,
        "paths" => paths_data,
        "groups" => groups_data
      }
    rescue => e
      { "ok" => false, "error" => "#{e.class}: #{e.message}" }
    end

    def read_scene_summary(model = Sketchup.active_model)
      return { "ok" => false, "error" => "Khong co model SketchUp dang mo." } if model.nil?

      top_groups = []
      model.entities.each do |ent|
        next unless ent.is_a?(Sketchup::Group) || ent.is_a?(Sketchup::ComponentInstance)
        break if top_groups.length >= 40

        tier1_meta = extract_moc_tier1_metadata(ent)
        top_groups << {
          "entity_id" => ent.entityID,
          "name" => ent.name.to_s,
          "layer_name" => ent.layer ? ent.layer.name.to_s : "Layer0",
          "bounds_mm" => bounds_to_hash(ent.bounds),
          "is_moc_tier1" => !tier1_meta.nil?,
          "cabinet_type" => tier1_meta ? tier1_meta["cabinet_type"] : nil
        }
      end

      uo = model.options["UnitsOptions"]
      length_unit = uo ? uo["LengthUnit"] : nil

      {
        "ok" => true,
        "sketchup_version" => Sketchup.version.to_s,
        "model_title" => model.title.to_s,
        "model_path" => model.path.to_s,
        "length_unit_code" => length_unit,
        "total_entities" => model.entities.length,
        "selection_count" => model.selection.length,
        "layers" => model.layers.map(&:name),
        "materials" => model.materials.map(&:display_name),
        "top_groups" => top_groups
      }
    rescue => e
      { "ok" => false, "error" => "#{e.class}: #{e.message}" }
    end
  end
end
