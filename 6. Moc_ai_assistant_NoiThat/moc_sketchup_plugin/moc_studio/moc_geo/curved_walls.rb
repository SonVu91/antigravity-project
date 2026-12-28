# MỘC v6.5 (GĐ B) — Trụ cột 1: Vách Trang Trí & Vách Bo Cong Nhiều Lớp
# Bao gồm:
#   - MocGeo.curved_wall_layers     : Vách bo cong nhiều lần / đa tầng giật cấp + khe LED hắt
#   - MocGeo.slat_array_along_curve : Rải lam/nan gỗ (vuông hoặc bán nguyệt) bám đều cung cong
#   - MocGeo.rounded_box            : Khối hộp bo cong 4 góc đứng (bàn đảo, quầy bar, bục kệ TV)

module MocStudioV6
  module MocGeo
    module CurvedWalls
      module_function

      # Cắt ngắn đầu/cuối polyline 2D mở theo trim_start_mm & trim_end_mm (dùng cho lớp giật cấp hẹp hơn lớp nền).
      def trim_open_polyline_2d(pts_2d, trim_start_mm, trim_end_mm)
        pts = PathUtils.dedupe_2d_mm(pts_2d)
        return pts if pts.length < 2

        ts = [trim_start_mm.to_f, 0.0].max
        te = [trim_end_mm.to_f, 0.0].max
        return pts if ts < 0.1 && te < 0.1

        total = PathUtils.polyline_length_2d(pts, closed: false)
        return pts if total <= ts + te + 5.0

        s_start = ts
        s_end = total - te
        out = []
        cum = 0.0

        (pts.length - 1).times do |i|
          p0 = pts[i]
          p1 = pts[i + 1]
          dx = p1[0] - p0[0]
          dy = p1[1] - p0[1]
          len = Math.hypot(dx, dy)
          next if len < 1e-6

          seg_s0 = cum
          seg_s1 = cum + len
          cum = seg_s1

          next if seg_s1 < s_start - 1e-6
          break if seg_s0 > s_end + 1e-6

          t0 = seg_s0 < s_start ? ((s_start - seg_s0) / len) : 0.0
          t1 = seg_s1 > s_end ? ((s_end - seg_s0) / len) : 1.0
          t0 = [[t0, 0.0].max, 1.0].min
          t1 = [[t1, 0.0].max, 1.0].min

          q0 = [p0[0] + dx * t0, p0[1] + dy * t0]
          q1 = [p0[0] + dx * t1, p0[1] + dy * t1]
          out << q0 if out.empty?
          out << q1
        end

        PathUtils.dedupe_2d_mm(out)
      end

      def build_led_strip(root_grp, path_2d, offset_mm, thickness_mm, z_bottom_mm, height_mm, led_spec, closed)
        return unless led_spec.is_a?(Hash)

        model = root_grp.model
        led_grp = root_grp.entities.add_group
        led_grp.name = "LED_Hat_Khe"
        led_grp.layer = MocGeo.ensure_layer(model, "ABF_LED7")
        led_mat = MocGeo.ensure_material(model, "Den LED Gam Tu", [255, 240, 196], 1.0)

        side = (led_spec[:side] || led_spec["side"] || "back").to_s.downcase
        led_w = (led_spec[:width_mm] || led_spec["width_mm"] || 12.0).to_f
        led_h = (led_spec[:height_mm] || led_spec["height_mm"] || 12.0).to_f

        case side
        when "top"
          PathUtils.build_ribbon_solid(
            led_grp.entities,
            path_2d,
            offset_mm + thickness_mm * 0.2,
            [led_w, thickness_mm * 0.6].min,
            z_bottom_mm + height_mm,
            led_h,
            closed: closed,
            material: led_mat
          )
        when "bottom"
          PathUtils.build_ribbon_solid(
            led_grp.entities,
            path_2d,
            offset_mm + thickness_mm * 0.2,
            [led_w, thickness_mm * 0.6].min,
            z_bottom_mm - led_h,
            led_h,
            closed: closed,
            material: led_mat
          )
        else
          # Mặc định "back": dải LED âm sau lưng lớp vách tạo khe hắt ánh sáng viền
          back_offset = [offset_mm - led_w, 0.0].max
          PathUtils.build_ribbon_solid(
            led_grp.entities,
            path_2d,
            back_offset,
            led_w,
            z_bottom_mm + 20.0,
            [height_mm - 40.0, 50.0].max,
            closed: closed,
            material: led_mat
          )
        end
        led_grp.material = led_mat
        led_grp
      end

      def curved_wall_layers(
        parent_entities = nil,
        path_2d_mm:,
        layers:,
        radii_mm: 0.0,
        segments_per_arc: 16,
        closed: false,
        name: "MOC_VachBoCong",
        layer_name: "8. Trang tri / Phao chi"
      )
        base_path = PathUtils.fillet_polyline_2d(
          path_2d_mm,
          radii_mm,
          segments_per_arc: segments_per_arc,
          closed: closed
        )
        raise ArgumentError, "path_2d_mm can it nhat 2 diem hop le." if base_path.length < 2
        raise ArgumentError, "layers can it nhat 1 lop vach." unless layers.is_a?(Array) && !layers.empty?

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "curved_wall_layers")
        model = root_grp.model
        built_layers = 0

        layers.each_with_index do |cfg, idx|
          next unless cfg.is_a?(Hash)

          l_name = (cfg[:name] || cfg["name"] || format("Layer_%02d", idx + 1)).to_s
          offset_mm = (cfg[:offset_mm] || cfg["offset_mm"] || 0.0).to_f
          thickness_mm = (cfg[:thickness_mm] || cfg["thickness_mm"] || 18.0).to_f
          z_bottom_mm = (cfg[:z_bottom_mm] || cfg["z_bottom_mm"] || 0.0).to_f
          height_mm = (cfg[:height_mm] || cfg["height_mm"] || 2700.0).to_f
          trim_start_mm = (cfg[:trim_start_mm] || cfg["trim_start_mm"] || 0.0).to_f
          trim_end_mm = (cfg[:trim_end_mm] || cfg["trim_end_mm"] || 0.0).to_f
          mat_name = cfg[:material] || cfg["material"] || "Vach Trang Tri"
          rgb = cfg[:rgb] || cfg["rgb"] || [228, 222, 212]
          alpha = (cfg[:alpha] || cfg["alpha"] || 1.0).to_f
          led_groove = cfg[:led_groove] || cfg["led_groove"]

          layer_path = closed ? base_path : trim_open_polyline_2d(base_path, trim_start_mm, trim_end_mm)
          next if layer_path.length < 2

          sub = root_grp.entities.add_group
          sub.name = l_name
          sub.layer = MocGeo.ensure_layer(model, layer_name)
          mat = MocGeo.ensure_material(model, mat_name, rgb, alpha)

          ok = PathUtils.build_ribbon_solid(
            sub.entities,
            layer_path,
            offset_mm,
            thickness_mm,
            z_bottom_mm,
            height_mm,
            closed: closed,
            material: mat
          )
          if ok
            sub.material = mat if mat
            built_layers += 1
            if led_groove
              led_cfg = led_groove.is_a?(Hash) ? led_groove : { side: "back", width_mm: 12.0, height_mm: 12.0 }
              build_led_strip(root_grp, layer_path, offset_mm, thickness_mm, z_bottom_mm, height_mm, led_cfg, closed)
            end
          else
            sub.erase! if sub.valid?
          end
        end

        root_grp.set_attribute("MOC_V6", "built_layers", built_layers)
        root_grp
      end

      def build_single_slat_2d(sample, slat_w, slat_d, profile_kind)
        cx = sample[:x]
        cy = sample[:y]
        tx = sample[:tx]
        ty = sample[:ty]
        nx = sample[:nx]
        ny = sample[:ny]
        hw = slat_w * 0.5

        if profile_kind == "half_round"
          # Lam bán nguyệt (mặt sau phẳng áp vách, mặt trước bo tròn bán kính = hw hoặc sâu slat_d)
          pts = []
          pts << [cx - tx * hw, cy - ty * hw]
          segs = 8
          (0..segs).each do |k|
            ang = Math::PI * (1.0 - k.to_f / segs.to_f)
            u = Math.cos(ang) * hw
            v = Math.sin(ang) * slat_d
            pts << [cx + tx * u + nx * v, cy + ty * u + ny * v]
          end
          pts << [cx + tx * hw, cy + ty * hw]
          PathUtils.dedupe_2d_mm(pts)
        else
          # Lam chữ nhật chuẩn xưởng
          [
            [cx - tx * hw, cy - ty * hw],
            [cx + tx * hw, cy + ty * hw],
            [cx + tx * hw + nx * slat_d, cy + ty * hw + ny * slat_d],
            [cx - tx * hw + nx * slat_d, cy - ty * hw + ny * slat_d]
          ]
        end
      end

      def slat_array_along_curve(
        parent_entities = nil,
        path_2d_mm:,
        slat_w_mm: 35.0,
        slat_d_mm: 25.0,
        spacing_mm: 20.0,
        z_bottom_mm: 0.0,
        height_mm: 2700.0,
        radii_mm: 0.0,
        segments_per_arc: 16,
        offset_mm: 0.0,
        slat_profile: "rect",
        start_offset_mm: 25.0,
        end_offset_mm: 25.0,
        closed: false,
        material: "Go Lam Trang Tri",
        rgb: [185, 138, 92],
        name: "MOC_LamCong",
        layer_name: "8. Trang tri / Phao chi"
      )
        base_path = PathUtils.fillet_polyline_2d(
          path_2d_mm,
          radii_mm,
          segments_per_arc: segments_per_arc,
          closed: closed
        )
        placed_path = offset_mm.to_f.abs < 1e-4 ? base_path : PathUtils.offset_polyline_2d(base_path, offset_mm, closed: closed)
        step = slat_w_mm.to_f + spacing_mm.to_f
        raise ArgumentError, "slat_w_mm + spacing_mm phai > 0." if step <= 0.5

        samples = PathUtils.sample_along_2d_path(
          placed_path,
          step,
          start_offset_mm: start_offset_mm,
          end_offset_mm: end_offset_mm,
          closed: closed
        )

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "slat_array_along_curve")
        model = root_grp.model
        mat = MocGeo.ensure_material(model, material, rgb, 1.0)
        profile_kind = slat_profile.to_s.downcase

        slat_count = 0
        samples.each_with_index do |smp, idx|
          slat_grp = root_grp.entities.add_group
          slat_grp.name = format("Lam_%03d", idx + 1)
          slat_grp.layer = MocGeo.ensure_layer(model, layer_name)
          poly_2d = build_single_slat_2d(smp, slat_w_mm.to_f, slat_d_mm.to_f, profile_kind)
          ok = PathUtils.extrude_polygon_z(slat_grp.entities, poly_2d, z_bottom_mm, height_mm, material: mat)
          if ok
            slat_grp.material = mat if mat
            slat_count += 1
          else
            slat_grp.erase! if slat_grp.valid?
          end
        end

        root_grp.set_attribute("MOC_V6", "slat_count", slat_count)
        root_grp
      end

      def rounded_box(
        parent_entities = nil,
        origin_mm: [0.0, 0.0, 0.0],
        w_mm:,
        d_mm:,
        h_mm:,
        radius_mm: 40.0,
        segments: 12,
        name: "MOC_KhoiBoCong",
        material: "Go Trang Tri",
        rgb: [215, 195, 170],
        layer_name: "8. Trang tri / Phao chi"
      )
        w = w_mm.to_f
        d = d_mm.to_f
        h = h_mm.to_f
        raise ArgumentError, "w_mm, d_mm, h_mm phai > 0." if w <= 0.0 || d <= 0.0 || h <= 0.0

        ox = (origin_mm[0] || 0.0).to_f
        oy = (origin_mm[1] || 0.0).to_f
        oz = (origin_mm[2] || 0.0).to_f

        r_eff = [radius_mm.to_f, 0.48 * [w, d].min].min
        rect = [
          [ox, oy],
          [ox + w, oy],
          [ox + w, oy + d],
          [ox, oy + d]
        ]
        outline = r_eff > 0.5 ? PathUtils.fillet_polyline_2d(rect, r_eff, segments_per_arc: segments, closed: true) : rect

        grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "rounded_box")
        mat = MocGeo.ensure_material(grp.model, material, rgb, 1.0)
        PathUtils.extrude_polygon_z(grp.entities, outline, oz, h, material: mat)
        grp.material = mat if mat
        grp
      end
    end

    module_function

    def curved_wall_layers(parent_entities = nil, **kwargs)
      CurvedWalls.curved_wall_layers(parent_entities, **kwargs)
    end

    def slat_array_along_curve(parent_entities = nil, **kwargs)
      CurvedWalls.slat_array_along_curve(parent_entities, **kwargs)
    end

    def rounded_box(parent_entities = nil, **kwargs)
      CurvedWalls.rounded_box(parent_entities, **kwargs)
    end
  end
end
