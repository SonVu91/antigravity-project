# MỘC v6.5 (GĐ B) — Trụ cột 3: Tường Xây, Vách Ngăn & Ô Cửa (Từ Mặt Bằng / CAD 2D)
# Bao gồm:
#   - MocGeo.wall_with_openings     : Dựng đoạn tường + trổ sạch cửa đi / cửa sổ / cửa vòm (0 ProBoolean)
#   - MocGeo.walls_from_polyline    : Dựng chuỗi tường liên tiếp theo polyline mặt bằng
#   - MocGeo.walls_from_cad_segments: Dựng hệ tường 3D trực tiếp từ `cad_segments_mm` của SelectionReader

module MocStudioV6
  module MocGeo
    module WallsOpenings
      module_function

      def build_opening_loop_xz(offset_u, width_u, sill_z, open_h, shape_kind, arch_segs)
        u0 = offset_u.to_f
        u1 = u0 + width_u.to_f
        z0 = sill_z.to_f
        z1 = z0 + open_h.to_f

        if shape_kind == "arch"
          r = [width_u.to_f * 0.5, open_h.to_f * 0.5].min
          spring_z = z1 - r
          cx = (u0 + u1) * 0.5
          segs = [arch_segs.to_i, 8].max
          pts = []
          pts << Geom::Point3d.new(u0.mm, 0.0.mm, z0.mm)
          pts << Geom::Point3d.new(u1.mm, 0.0.mm, z0.mm)
          (0..segs).each do |k|
            ang = Math::PI * (k.to_f / segs.to_f)
            px = cx + r * Math.cos(ang)
            pz = spring_z + r * Math.sin(ang)
            pts << Geom::Point3d.new(px.mm, 0.0.mm, pz.mm)
          end
          PathUtils.dedupe_point3d(pts)
        else
          [
            Geom::Point3d.new(u0.mm, 0.0.mm, z0.mm),
            Geom::Point3d.new(u1.mm, 0.0.mm, z0.mm),
            Geom::Point3d.new(u1.mm, 0.0.mm, z1.mm),
            Geom::Point3d.new(u0.mm, 0.0.mm, z1.mm)
          ]
        end
      end

      def face_inside_opening?(face, op)
        bb = face.bounds
        u_min = bb.min.x.to_mm
        u_max = bb.max.x.to_mm
        z_min = bb.min.z.to_mm
        z_max = bb.max.z.to_mm
        tol = 1.5
        u_min >= (op[:u0] - tol) && u_max <= (op[:u1] + tol) &&
          z_min >= (op[:z0] - tol) && z_max <= (op[:z1] + tol)
      end

      def wall_with_openings(
        parent_entities = nil,
        start_mm:,
        end_mm:,
        height_mm: 3000.0,
        thickness_mm: 110.0,
        z_bottom_mm: 0.0,
        openings: [],
        center_aligned: false,
        material: "Tuong Xay",
        rgb: [236, 234, 228],
        name: "MOC_Tuong",
        layer_name: "00_TUONG_COT_DAM"
      )
        p0 = PathUtils.to_2d_mm(start_mm)
        p1 = PathUtils.to_2d_mm(end_mm)
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        len = Math.hypot(dx, dy)
        h = height_mm.to_f
        t = thickness_mm.to_f
        raise ArgumentError, "Doan tuong qua ngan (< 10mm) hoac chieu cao/day <= 0." if len < 10.0 || h <= 0.0 || t <= 0.0

        grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "wall_with_openings")
        mat = MocGeo.ensure_material(grp.model, material, rgb, 1.0)

        # Vẽ biên dạng tường trên mặt phẳng cục bộ XZ (y = 0)
        wall_pts = [
          Geom::Point3d.new(0.0.mm, 0.0.mm, 0.0.mm),
          Geom::Point3d.new(len.mm, 0.0.mm, 0.0.mm),
          Geom::Point3d.new(len.mm, 0.0.mm, h.mm),
          Geom::Point3d.new(0.0.mm, 0.0.mm, h.mm)
        ]
        base_face = PathUtils.add_clean_face(grp.entities, wall_pts, desired_normal: [0, 1, 0])
        raise "Khong tao duoc mat tuong." if base_face.nil?

        # Chuẩn hóa & vẽ các lỗ cửa (cửa đi / cửa sổ / cửa vòm) trực tiếp lên mặt tường
        clean_openings = []
        (openings || []).each do |raw_op|
          next unless raw_op.is_a?(Hash)

          u0 = (raw_op[:offset_mm] || raw_op["offset_mm"] || 0.0).to_f
          ow = (raw_op[:width_mm] || raw_op["width_mm"] || 900.0).to_f
          sill = (raw_op[:sill_mm] || raw_op["sill_mm"] || 0.0).to_f
          oh = (raw_op[:height_mm] || raw_op["height_mm"] || 2200.0).to_f
          shape = (raw_op[:shape] || raw_op["shape"] || "rect").to_s.downcase
          arch_segs = (raw_op[:arch_segments] || raw_op["arch_segments"] || 16).to_i

          # Kẹp an toàn trong biên tường
          u0 = [[u0, 10.0].max, len - 20.0].min
          ow = [ow, len - u0 - 10.0].min
          sill = [[sill, 0.0].max, h - 50.0].min
          oh = [oh, h - sill - 10.0].min
          next if ow <= 20.0 || oh <= 20.0

          loop_pts = build_opening_loop_xz(u0, ow, sill, oh, shape, arch_segs)
          grp.entities.add_face(loop_pts)
          clean_openings << { u0: u0, u1: u0 + ow, z0: sill, z1: sill + oh }
        end

        # Xóa đúng các mặt có toàn bộ bounding box nằm gọn trong vùng lỗ cửa (không bao giờ xóa nhầm mặt tường bao ngoài)
        unless clean_openings.empty?
          faces_to_erase = grp.entities.grep(Sketchup::Face).select do |f|
            next false unless f.valid?

            clean_openings.any? { |op| face_inside_opening?(f, op) }
          end
          faces_to_erase.each { |f| f.erase! if f.valid? }
        end

        # Đùn toàn bộ các mảng tường còn lại theo trục +Y dày thickness_mm
        wall_faces = grp.entities.grep(Sketchup::Face).select(&:valid?)
        wall_faces.each do |wf|
          wf.reverse! if wf.normal.y < 0.0
          wf.material = mat if mat
          wf.back_material = mat if mat
          wf.pushpull(t.mm)
        end

        # Nếu căn tim tường thì dịch cục bộ -thickness/2 theo Y trước khi xoay vào vị trí thực
        y_shift = center_aligned ? (-t * 0.5) : 0.0
        yaw = Math.atan2(dy, dx)
        tr_local = Geom::Transformation.translation(Geom::Point3d.new(0.0.mm, y_shift.mm, 0.0.mm))
        tr_rot = Geom::Transformation.rotation(Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1), yaw)
        tr_pos = Geom::Transformation.translation(Geom::Point3d.new(p0[0].mm, p0[1].mm, z_bottom_mm.to_f.mm))
        grp.transform!(tr_pos * tr_rot * tr_local)

        grp.material = mat if mat
        grp.set_attribute("MOC_V6", "opening_count", clean_openings.length)
        grp
      end

      def walls_from_polyline(
        parent_entities = nil,
        polyline_2d_mm:,
        height_mm: 3000.0,
        thickness_mm: 110.0,
        z_bottom_mm: 0.0,
        closed: false,
        center_aligned: false,
        openings_by_segment: {},
        material: "Tuong Xay",
        rgb: [236, 234, 228],
        name: "MOC_HeTuong",
        layer_name: "00_TUONG_COT_DAM"
      )
        pts = PathUtils.dedupe_2d_mm(polyline_2d_mm)
        raise ArgumentError, "polyline_2d_mm can it nhat 2 diem." if pts.length < 2

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "walls_from_polyline")
        seg_count = closed ? pts.length : (pts.length - 1)
        ops_map = openings_by_segment.is_a?(Hash) ? openings_by_segment : {}
        built = 0

        seg_count.times do |i|
          p0 = pts[i]
          p1 = pts[(i + 1) % pts.length]
          next if Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 15.0

          seg_ops = ops_map[i] || ops_map[i.to_s] || []
          wall_with_openings(
            root_grp.entities,
            start_mm: p0,
            end_mm: p1,
            height_mm: height_mm,
            thickness_mm: thickness_mm,
            z_bottom_mm: z_bottom_mm,
            openings: seg_ops,
            center_aligned: center_aligned,
            material: material,
            rgb: rgb,
            name: format("Tuong_%02d", i + 1),
            layer_name: layer_name
          )
          built += 1
        end

        root_grp.set_attribute("MOC_V6", "wall_segment_count", built)
        root_grp
      end

      def walls_from_cad_segments(
        parent_entities = nil,
        cad_segments_mm:,
        height_mm: 3000.0,
        thickness_mm: 110.0,
        z_bottom_mm: 0.0,
        min_length_mm: 150.0,
        center_aligned: true,
        material: "Tuong Xay",
        rgb: [236, 234, 228],
        name: "MOC_TuongCAD",
        layer_name: "00_TUONG_COT_DAM"
      )
        raise ArgumentError, "cad_segments_mm rong." unless cad_segments_mm.is_a?(Array) && !cad_segments_mm.empty?

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "walls_from_cad")
        min_len = [min_length_mm.to_f, 20.0].max
        built = 0

        cad_segments_mm.each_with_index do |seg, idx|
          next unless seg.is_a?(Array) && seg.length >= 2

          p0 = PathUtils.to_2d_mm(seg[0])
          p1 = PathUtils.to_2d_mm(seg[1])
          next if Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < min_len

          wall_with_openings(
            root_grp.entities,
            start_mm: p0,
            end_mm: p1,
            height_mm: height_mm,
            thickness_mm: thickness_mm,
            z_bottom_mm: z_bottom_mm,
            openings: [],
            center_aligned: center_aligned,
            material: material,
            rgb: rgb,
            name: format("TuongCAD_%03d", idx + 1),
            layer_name: layer_name
          )
          built += 1
        end

        root_grp.set_attribute("MOC_V6", "wall_segment_count", built)
        root_grp
      end
    end

    module_function

    def wall_with_openings(parent_entities = nil, **kwargs)
      WallsOpenings.wall_with_openings(parent_entities, **kwargs)
    end

    def walls_from_polyline(parent_entities = nil, **kwargs)
      WallsOpenings.walls_from_polyline(parent_entities, **kwargs)
    end

    def walls_from_cad_segments(parent_entities = nil, **kwargs)
      WallsOpenings.walls_from_cad_segments(parent_entities, **kwargs)
    end
  end
end
