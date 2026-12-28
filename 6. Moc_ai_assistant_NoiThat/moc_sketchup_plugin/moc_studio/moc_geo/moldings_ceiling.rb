# MỘC v6.5 (GĐ B) — Trụ cột 2: Phào Chỉ, Nẹp Inox & Trần Thạch Cao Giật Cấp
# Bao gồm:
#   - MocGeo.extrude_profile_along_path : Chạy FollowMe chuẩn góc cua với hệ trục trực giao (T, U, V)
#   - MocGeo.molding_frame              : Khung chỉ tường áp khít theo wall_normal
#   - MocGeo.ceiling_tray               : Trần thạch cao giật cấp có khe hắt LED (hỗ trợ bo góc)

module MocStudioV6
  module MocGeo
    module MoldingsCeiling
      # Thư viện mặt cắt phào/nẹp chuẩn (đơn vị mm trong hệ trục cục bộ [u: vươn ngang, v: chiều cao])
      PROFILE_PRESETS = {
        "crown_classic" => [
          [0.0, 0.0], [18.0, 0.0], [22.0, -14.0], [42.0, -28.0],
          [56.0, -52.0], [72.0, -64.0], [80.0, -80.0], [0.0, -80.0]
        ],
        "crown_modern" => [
          [0.0, 0.0], [60.0, 0.0], [60.0, -18.0], [22.0, -55.0], [0.0, -55.0]
        ],
        "baseboard_90" => [
          [0.0, 0.0], [15.0, 0.0], [15.0, 74.0], [10.0, 82.0], [6.0, 90.0], [0.0, 90.0]
        ],
        "wall_trim_30" => [
          [0.0, 0.0], [15.0, 0.0], [15.0, 10.0], [10.0, 18.0], [12.0, 26.0], [6.0, 30.0], [0.0, 30.0]
        ],
        "wall_trim_45" => [
          [0.0, 0.0], [20.0, 0.0], [20.0, 14.0], [14.0, 24.0], [16.0, 36.0], [8.0, 45.0], [0.0, 45.0]
        ],
        "inox_t_10" => [
          [-5.0, 0.0], [5.0, 0.0], [5.0, 2.0], [1.5, 2.0], [1.5, 8.0],
          [-1.5, 8.0], [-1.5, 2.0], [-5.0, 2.0]
        ],
        "inox_u_10" => [
          [-5.0, 0.0], [5.0, 0.0], [5.0, 10.0], [3.5, 10.0], [3.5, 1.5],
          [-3.5, 1.5], [-3.5, 10.0], [-5.0, 10.0]
        ],
        "led_channel_18" => [
          [-9.0, 0.0], [9.0, 0.0], [9.0, 10.0], [-9.0, 10.0]
        ]
      }.freeze

      module_function

      def resolve_profile_2d(profile_2d_mm, profile_preset)
        if profile_2d_mm.is_a?(Array) && profile_2d_mm.length >= 3
          return profile_2d_mm.map { |p| [p[0].to_f, p[1].to_f] }
        end
        key = profile_preset.to_s.strip.downcase
        PROFILE_PRESETS[key] || PROFILE_PRESETS["crown_modern"]
      end

      def compute_segment_frame(p0, p1)
        t_vec = p1 - p0
        return nil if t_vec.length < 1e-6

        t_vec.normalize!
        ref_up = t_vec.z.abs < 0.95 ? Geom::Vector3d.new(0, 0, 1) : Geom::Vector3d.new(1, 0, 0)
        u_vec = t_vec.cross(ref_up)
        u_vec = Geom::Vector3d.new(1, 0, 0) if u_vec.length < 1e-6
        u_vec.normalize!
        v_vec = u_vec.cross(t_vec).normalize
        [t_vec, u_vec, v_vec]
      end

      def extrude_profile_along_path(
        parent_entities = nil,
        path_3d_mm:,
        profile_2d_mm: nil,
        profile_preset: "crown_modern",
        closed: false,
        flip_u: false,
        flip_v: false,
        name: "MOC_PhaoChi",
        material: "Phao Chi",
        rgb: [245, 244, 240],
        layer_name: "8. Trang tri / Phao chi"
      )
        raw_pts = path_3d_mm.map { |p| PathUtils.to_point3d(p) }
        pts = PathUtils.dedupe_point3d(raw_pts)
        raise ArgumentError, "path_3d_mm can it nhat 2 diem." if pts.length < 2

        loop_pts = closed ? (pts + [pts.first]) : pts
        frame = compute_segment_frame(loop_pts[0], loop_pts[1])
        raise ArgumentError, "Doan dau cua path_3d_mm qua ngan." if frame.nil?

        t_vec, u_vec, v_vec = frame
        u_vec.reverse! if flip_u
        v_vec.reverse! if flip_v

        prof = resolve_profile_2d(profile_2d_mm, profile_preset)
        p0 = loop_pts[0]
        prof_pts_3d = prof.map do |uv|
          u_in = uv[0].to_f.mm
          v_in = uv[1].to_f.mm
          Geom::Point3d.new(
            p0.x + u_vec.x * u_in + v_vec.x * v_in,
            p0.y + u_vec.y * u_in + v_vec.y * v_in,
            p0.z + u_vec.z * u_in + v_vec.z * v_in
          )
        end

        grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "molding_followme")
        mat = MocGeo.ensure_material(grp.model, material, rgb, 1.0)

        # Tạo đường dẫn trong group tạm để FollowMe sạch, sau đó dọn cạnh thừa không thuộc mặt nào
        path_edges = grp.entities.add_edges(loop_pts)
        face = PathUtils.add_clean_face(grp.entities, prof_pts_3d, desired_normal: t_vec)
        if face.nil? || path_edges.nil? || path_edges.empty?
          grp.erase! if grp.valid?
          raise "Khong tao duoc mat cat phao FollowMe."
        end

        face.material = mat if mat
        face.back_material = mat if mat
        face.followme(path_edges)

        # Dọn các cạnh đường dẫn bị dư không dính mặt
        stray_edges = grp.entities.grep(Sketchup::Edge).select { |e| e.valid? && e.faces.empty? }
        grp.entities.erase_entities(stray_edges) unless stray_edges.empty?

        grp.material = mat if mat
        grp
      end

      def molding_frame(
        parent_entities = nil,
        origin_mm: [0.0, 0.0, 0.0],
        width_mm:,
        height_mm:,
        wall_normal: [0.0, 1.0, 0.0],
        profile_preset: "wall_trim_30",
        profile_2d_mm: nil,
        inset_mm: 0.0,
        name: "MOC_KhungChi",
        material: "Phao Chi",
        rgb: [245, 244, 240],
        layer_name: "8. Trang tri / Phao chi"
      )
        w = width_mm.to_f - 2.0 * inset_mm.to_f
        h = height_mm.to_f - 2.0 * inset_mm.to_f
        raise ArgumentError, "Kich thuoc khung chi sau khi tru inset phai > 20mm." if w <= 20.0 || h <= 20.0

        n = Geom::Vector3d.new(wall_normal[0].to_f, wall_normal[1].to_f, wall_normal[2].to_f)
        n = Geom::Vector3d.new(0, 1, 0) if n.length < 1e-6
        n.normalize!

        up = n.z.abs < 0.95 ? Geom::Vector3d.new(0, 0, 1) : Geom::Vector3d.new(0, 1, 0)
        right = up.cross(n).normalize
        up_ortho = n.cross(right).normalize

        ox = (origin_mm[0] || 0.0).to_f + right.x * inset_mm.to_f + up_ortho.x * inset_mm.to_f
        oy = (origin_mm[1] || 0.0).to_f + right.y * inset_mm.to_f + up_ortho.y * inset_mm.to_f
        oz = (origin_mm[2] || 0.0).to_f + right.z * inset_mm.to_f + up_ortho.z * inset_mm.to_f

        p0 = [ox, oy, oz]
        p1 = [ox + right.x * w, oy + right.y * w, oz + right.z * w]
        p2 = [p1[0] + up_ortho.x * h, p1[1] + up_ortho.y * h, p1[2] + up_ortho.z * h]
        p3 = [ox + up_ortho.x * h, oy + up_ortho.y * h, oz + up_ortho.z * h]

        extrude_profile_along_path(
          parent_entities,
          path_3d_mm: [p0, p1, p2, p3],
          profile_2d_mm: profile_2d_mm,
          profile_preset: profile_preset,
          closed: true,
          name: name,
          material: material,
          rgb: rgb,
          layer_name: layer_name
        )
      end

      def ceiling_tray(
        parent_entities = nil,
        boundary_2d_mm:,
        ceiling_z_mm: 2800.0,
        drop_mm: 180.0,
        border_width_mm: 450.0,
        slab_thickness_mm: 15.0,
        cove_lip_mm: 60.0,
        cove_lip_h_mm: 55.0,
        include_led: true,
        radii_mm: 0.0,
        segments_per_arc: 16,
        name: "MOC_TranGiatCap",
        material: "Tran Thach Cao",
        rgb: [248, 248, 246],
        layer_name: "8. Trang tri / Phao chi"
      )
        outer = PathUtils.dedupe_2d_mm(boundary_2d_mm)
        raise ArgumentError, "boundary_2d_mm can it nhat 3 dinh." if outer.length < 3

        # Chuẩn hóa chiều ngược kim đồng hồ (CCW) để pháp tuyến trái (+offset) luôn hướng VÀO TRONG phòng
        outer.reverse! if PathUtils.polygon_signed_area_2d(outer) < 0.0

        inner_raw = PathUtils.offset_polyline_2d(outer, border_width_mm.to_f, closed: true)
        inner =
          if radii_mm.to_f > 0.5
            PathUtils.fillet_polyline_2d(inner_raw, radii_mm.to_f, segments_per_arc: segments_per_arc, closed: true)
          else
            inner_raw
          end

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "ceiling_tray")
        model = root_grp.model
        mat = MocGeo.ensure_material(model, material, rgb, 1.0)
        z_top = ceiling_z_mm.to_f
        z_drop = z_top - drop_mm.to_f

        # 1. Tấm trần cốt trên (lõi kín)
        slab_grp = root_grp.entities.add_group
        slab_grp.name = "Tran_Cot_Tren"
        slab_grp.layer = MocGeo.ensure_layer(model, layer_name)
        PathUtils.extrude_polygon_z(slab_grp.entities, outer, z_top, slab_thickness_mm.to_f, material: mat)
        slab_grp.material = mat if mat

        # 2. Vành trần giật cấp xung quanh (khoét lõi giữa)
        valid_inner = inner.length >= 3 && PathUtils.polygon_signed_area_2d(inner).abs > 1000.0
        border_grp = root_grp.entities.add_group
        border_grp.name = "Vanh_Tran_Giat_Cap"
        border_grp.layer = MocGeo.ensure_layer(model, layer_name)
        PathUtils.extrude_polygon_z(
          border_grp.entities,
          outer,
          z_drop,
          drop_mm.to_f,
          holes_2d_mm: valid_inner ? [inner] : [],
          material: mat
        )
        border_grp.material = mat if mat

        # 3. Gờ khe hắt sáng (Cove Lip) + Dải LED hắt trần
        if valid_inner && cove_lip_mm.to_f > 5.0
          lip_inner = PathUtils.offset_polyline_2d(inner, cove_lip_mm.to_f, closed: true)
          if lip_inner.length >= 3 && PathUtils.polygon_signed_area_2d(lip_inner).abs > 500.0
            lip_grp = root_grp.entities.add_group
            lip_grp.name = "Go_Khe_Hat_Sang"
            lip_grp.layer = MocGeo.ensure_layer(model, layer_name)
            # Bản đáy vươn ra trong lõi + gờ chắn đèn đứng cao cove_lip_h_mm
            PathUtils.extrude_polygon_z(
              lip_grp.entities,
              inner,
              z_drop,
              15.0,
              holes_2d_mm: [lip_inner],
              material: mat
            )
            lip_wall_outer = PathUtils.offset_polyline_2d(lip_inner, -15.0, closed: true)
            if lip_wall_outer.length >= 3
              lip_wall_grp = lip_grp.entities.add_group
              lip_wall_grp.name = "Go_Chan_Den"
              lip_wall_grp.layer = MocGeo.ensure_layer(model, layer_name)
              PathUtils.extrude_polygon_z(
                lip_wall_grp.entities,
                lip_wall_outer,
                z_drop + 15.0,
                [cove_lip_h_mm.to_f - 15.0, 15.0].max,
                holes_2d_mm: [lip_inner],
                material: mat
              )
              lip_wall_grp.material = mat if mat
            end
            lip_grp.material = mat if mat

            if include_led
              led_outer = PathUtils.offset_polyline_2d(inner, 8.0, closed: true)
              led_inner = PathUtils.offset_polyline_2d(inner, 22.0, closed: true)
              if led_outer.length >= 3 && led_inner.length >= 3
                led_grp = root_grp.entities.add_group
                led_grp.name = "LED_Hat_Tran"
                led_grp.layer = MocGeo.ensure_layer(model, "ABF_LED7")
                led_mat = MocGeo.ensure_material(model, "Den LED Gam Tu", [255, 240, 196], 1.0)
                PathUtils.extrude_polygon_z(
                  led_grp.entities,
                  led_outer,
                  z_drop + 16.0,
                  12.0,
                  holes_2d_mm: [led_inner],
                  material: led_mat
                )
                led_grp.material = led_mat if led_mat
              end
            end
          end
        end

        root_grp
      end
    end

    module_function

    def extrude_profile_along_path(parent_entities = nil, **kwargs)
      MoldingsCeiling.extrude_profile_along_path(parent_entities, **kwargs)
    end

    def molding_frame(parent_entities = nil, **kwargs)
      MoldingsCeiling.molding_frame(parent_entities, **kwargs)
    end

    def ceiling_tray(parent_entities = nil, **kwargs)
      MoldingsCeiling.ceiling_tray(parent_entities, **kwargs)
    end
  end
end
