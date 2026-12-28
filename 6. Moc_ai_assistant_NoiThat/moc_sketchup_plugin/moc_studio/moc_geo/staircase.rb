# MỘC v6.5 (GĐ B) — Trụ cột 4: Cầu Thang Chuẩn Nhân Trắc Học (Thẳng / Chữ L / Chữ U + Lan Can)
# Bao gồm:
#   - Tự động tính bậc theo quy tắc Blondel Việt Nam (Riser 150-180mm, Tread 250-300mm, 2R+T ~ 600-630mm)
#   - Bản thang bê tông đỡ dưới + Mặt bậc gỗ nhô mũi 20mm + Chiếu nghỉ + Lan can kính 12mm + Tay vịn gỗ

module MocStudioV6
  module MocGeo
    module Staircase
      module_function

      def compute_metrics(total_height_mm:, step_count: nil, target_riser_mm: 165.0, tread_mm: 275.0)
        h = total_height_mm.to_f
        raise ArgumentError, "total_height_mm phai > 300mm." if h <= 300.0

        n = step_count ? [step_count.to_i, 2].max : [(h / target_riser_mm.to_f).round, 2].max
        riser = h / n.to_f
        tread = [tread_mm.to_f, 220.0].max
        blondel = 2.0 * riser + tread

        {
          step_count: n,
          riser_mm: riser.round(2),
          tread_mm: tread.round(2),
          blondel_mm: blondel.round(1),
          ergonomic_ok: (riser >= 145.0 && riser <= 185.0 && blondel >= 570.0 && blondel <= 660.0)
        }
      end

      def add_box_local(entities, x0, y0, z0, w, d, h, material: nil)
        pts = [
          Geom::Point3d.new(x0.mm, y0.mm, z0.mm),
          Geom::Point3d.new((x0 + w).mm, y0.mm, z0.mm),
          Geom::Point3d.new((x0 + w).mm, (y0 + d).mm, z0.mm),
          Geom::Point3d.new(x0.mm, (y0 + d).mm, z0.mm)
        ]
        face = PathUtils.add_clean_face(entities, pts, desired_normal: [0, 0, 1])
        return nil if face.nil?

        face.material = material if material
        face.back_material = material if material
        face.pushpull(h.mm)
        true
      end

      # Đùn đa giác XZ dọc trục +Y từ y_start dày thickness_y
      def extrude_xz_y(entities, pts_xz_mm, y_start_mm, thickness_y_mm, material: nil)
        pts_3d = pts_xz_mm.map { |p| Geom::Point3d.new(p[0].to_f.mm, y_start_mm.to_f.mm, p[1].to_f.mm) }
        face = PathUtils.add_clean_face(entities, pts_3d, desired_normal: [0, 1, 0])
        return nil if face.nil?

        face.material = material if material
        face.back_material = material if material
        face.pushpull(thickness_y_mm.to_f.mm)
        true
      end

      def build_flight_railing(flight_grp, step_count:, width_mm:, riser_mm:, tread_mm:, railing_side:, railing_height_mm:, mats:)
        side = railing_side.to_s.downcase
        return if side == "none" || step_count <= 0

        y_positions =
          case side
          when "left"
            [width_mm - 25.0]
          when "right"
            [25.0]
          when "both"
            [25.0, width_mm - 25.0]
          else
            [25.0]
          end

        total_run = step_count * tread_mm
        total_rise = step_count * riser_mm
        rh = [railing_height_mm.to_f, 800.0].max
        glass_t = 12.0

        y_positions.each_with_index do |y_pos, idx|
          rail_grp = flight_grp.entities.add_group
          rail_grp.name = "Lan_Can_#{idx + 1}"
          rail_grp.layer = flight_grp.layer

          # 1. Tấm kính cường lực 12mm chạy nghiêng song song độ dốc thang
          glass_grp = rail_grp.entities.add_group
          glass_grp.name = "Kinh_Lan_Can"
          glass_grp.layer = flight_grp.layer
          glass_poly_xz = [
            [0.0, riser_mm * 0.5],
            [total_run, total_rise],
            [total_run, total_rise + rh - 40.0],
            [0.0, riser_mm * 0.5 + rh - 40.0]
          ]
          extrude_xz_y(glass_grp.entities, glass_poly_xz, y_pos - glass_t * 0.5, glass_t, material: mats[:glass])
          glass_grp.material = mats[:glass]

          # 2. Tay vịn gỗ 55x45mm chạy dọc đỉnh kính bằng FollowMe chuẩn góc nghiêng
          handrail_profile = [
            [-27.5, -22.5], [27.5, -22.5], [27.5, 22.5], [-27.5, 22.5]
          ]
          handrail_path = [
            [0.0, y_pos, riser_mm * 0.5 + rh],
            [total_run, y_pos, total_rise + rh]
          ]
          MoldingsCeiling.extrude_profile_along_path(
            rail_grp.entities,
            path_3d_mm: handrail_path,
            profile_2d_mm: handrail_profile,
            closed: false,
            name: "Tay_Vin_Go",
            material: "Tay Vin Go Cau Thang",
            rgb: [152, 102, 62],
            layer_name: flight_grp.layer.name
          )
        end
      end

      def build_straight_flight(
        parent_entities,
        step_count:,
        width_mm:,
        riser_mm:,
        tread_mm:,
        tread_thickness_mm:,
        nosing_mm:,
        waist_thickness_mm:,
        railing_side:,
        railing_height_mm:,
        mats:,
        name: "Ve_Thang",
        layer_name: "8. Trang tri / Phao chi"
      )
        flight_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "stair_flight")

        # 1. Bản thang bê tông đỡ dưới (mặt cắt răng cưa + mặt dưới vát nghiêng đều)
        slab_grp = flight_grp.entities.add_group
        slab_grp.name = "Ban_Thang_Co_Bac"
        slab_grp.layer = flight_grp.layer

        xz = []
        xz << [0.0, 0.0]
        step_count.times do |i|
          x0 = i * tread_mm
          x1 = (i + 1) * tread_mm
          z_top = (i + 1) * riser_mm - tread_thickness_mm
          z_top = [z_top, 10.0].max
          xz << [x0, z_top]
          xz << [x1, z_top]
        end
        total_run = step_count * tread_mm
        total_rise = step_count * riser_mm
        pitch_len = Math.hypot(total_run, total_rise)
        drop_z = waist_thickness_mm * (pitch_len / [total_run, 1.0].max)
        xz << [total_run, [total_rise - tread_thickness_mm - drop_z, 0.0].max]
        bottom_x0 = [drop_z * (total_run / [total_rise, 1.0].max), total_run * 0.5].min
        xz << [bottom_x0, 0.0]

        extrude_xz_y(slab_grp.entities, xz, 0.0, width_mm, material: mats[:riser])
        slab_grp.material = mats[:riser]

        # 2. Mặt bậc gỗ nhô mũi nosing_mm
        treads_grp = flight_grp.entities.add_group
        treads_grp.name = "Mat_Bac_Go"
        treads_grp.layer = flight_grp.layer
        step_count.times do |i|
          x_t = i * tread_mm - nosing_mm
          z_t = (i + 1) * riser_mm - tread_thickness_mm
          add_box_local(
            treads_grp.entities,
            x_t,
            0.0,
            z_t,
            tread_mm + nosing_mm,
            width_mm,
            tread_thickness_mm,
            material: mats[:tread]
          )
        end
        treads_grp.material = mats[:tread]

        # 3. Lan can kính + Tay vịn gỗ
        build_flight_railing(
          flight_grp,
          step_count: step_count,
          width_mm: width_mm,
          riser_mm: riser_mm,
          tread_mm: tread_mm,
          railing_side: railing_side,
          railing_height_mm: railing_height_mm,
          mats: mats
        )

        flight_grp
      end

      def build_landing(parent_entities, x0, y0, z_top, w_x, d_y, thickness_mm, tread_thickness_mm, mats, layer_name)
        grp = MocGeo.new_tier2_group(parent_entities, "Chieu_Nghi", layer_name: layer_name, tag_kind: "stair_landing")
        slab_t = [thickness_mm - tread_thickness_mm, 60.0].max
        add_box_local(grp.entities, x0, y0, z_top - tread_thickness_mm - slab_t, w_x, d_y, slab_t, material: mats[:riser])
        add_box_local(grp.entities, x0, y0, z_top - tread_thickness_mm, w_x, d_y, tread_thickness_mm, material: mats[:tread])
        grp
      end

      def staircase(
        parent_entities = nil,
        type: "straight",
        origin_mm: [0.0, 0.0, 0.0],
        rotation_deg: 0.0,
        total_height_mm: 3300.0,
        width_mm: 1000.0,
        step_count: nil,
        target_riser_mm: 165.0,
        tread_mm: 275.0,
        tread_thickness_mm: 30.0,
        nosing_mm: 20.0,
        waist_thickness_mm: 140.0,
        turn: "left",
        landing_after: nil,
        well_gap_mm: 120.0,
        railing_side: "left",
        railing_height_mm: 900.0,
        name: "MOC_CauThang",
        layer_name: "8. Trang tri / Phao chi"
      )
        metrics = compute_metrics(
          total_height_mm: total_height_mm,
          step_count: step_count,
          target_riser_mm: target_riser_mm,
          tread_mm: tread_mm
        )
        n = metrics[:step_count]
        riser = metrics[:riser_mm]
        tread = metrics[:tread_mm]
        w = [width_mm.to_f, 650.0].max

        root_grp = MocGeo.new_tier2_group(parent_entities, name, layer_name: layer_name, tag_kind: "staircase")
        model = root_grp.model
        mats = {
          riser: MocGeo.ensure_material(model, "Co Bac Trang", [244, 243, 240], 1.0),
          tread: MocGeo.ensure_material(model, "Mat Bac Go", [165, 114, 68], 1.0),
          glass: MocGeo.ensure_material(model, "Kinh Lan Can", [175, 220, 238], 0.35)
        }

        stair_type = type.to_s.strip.downcase
        turn_dir = turn.to_s.strip.downcase == "right" ? "right" : "left"

        case stair_type
        when "l_shape"
          n1 = landing_after ? [[landing_after.to_i, 2].max, n - 2].min : (n / 2)
          n2 = n - n1 - 1
          n2 = [n2, 1].max
          landing_z = (n1 + 1) * riser

          build_straight_flight(
            root_grp.entities,
            step_count: n1,
            width_mm: w,
            riser_mm: riser,
            tread_mm: tread,
            tread_thickness_mm: tread_thickness_mm,
            nosing_mm: nosing_mm,
            waist_thickness_mm: waist_thickness_mm,
            railing_side: railing_side,
            railing_height_mm: railing_height_mm,
            mats: mats,
            name: "Ve_Thang_01",
            layer_name: layer_name
          )

          run1 = n1 * tread
          build_landing(root_grp.entities, run1, 0.0, landing_z, w, w, waist_thickness_mm, tread_thickness_mm, mats, layer_name)

          f2 = build_straight_flight(
            root_grp.entities,
            step_count: n2,
            width_mm: w,
            riser_mm: riser,
            tread_mm: tread,
            tread_thickness_mm: tread_thickness_mm,
            nosing_mm: nosing_mm,
            waist_thickness_mm: waist_thickness_mm,
            railing_side: railing_side,
            railing_height_mm: railing_height_mm,
            mats: mats,
            name: "Ve_Thang_02",
            layer_name: layer_name
          )
          if turn_dir == "left"
            tr_rot = Geom::Transformation.rotation(Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1), 90.degrees)
            tr_pos = Geom::Transformation.translation(Geom::Point3d.new((run1 + w).mm, w.mm, landing_z.mm))
            f2.transform!(tr_pos * tr_rot)
          else
            tr_rot = Geom::Transformation.rotation(Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1), -90.degrees)
            tr_pos = Geom::Transformation.translation(Geom::Point3d.new(run1.mm, 0.0.mm, landing_z.mm))
            f2.transform!(tr_pos * tr_rot)
          end

        when "u_shape"
          n1 = landing_after ? [[landing_after.to_i, 2].max, n - 2].min : (n / 2)
          n2 = n - n1 - 1
          n2 = [n2, 1].max
          landing_z = (n1 + 1) * riser
          gap = [well_gap_mm.to_f, 40.0].max

          build_straight_flight(
            root_grp.entities,
            step_count: n1,
            width_mm: w,
            riser_mm: riser,
            tread_mm: tread,
            tread_thickness_mm: tread_thickness_mm,
            nosing_mm: nosing_mm,
            waist_thickness_mm: waist_thickness_mm,
            railing_side: railing_side,
            railing_height_mm: railing_height_mm,
            mats: mats,
            name: "Ve_Thang_01",
            layer_name: layer_name
          )

          run1 = n1 * tread
          landing_y0 = turn_dir == "left" ? 0.0 : -(w + gap)
          landing_dy = 2.0 * w + gap
          build_landing(root_grp.entities, run1, landing_y0, landing_z, w, landing_dy, waist_thickness_mm, tread_thickness_mm, mats, layer_name)

          f2 = build_straight_flight(
            root_grp.entities,
            step_count: n2,
            width_mm: w,
            riser_mm: riser,
            tread_mm: tread,
            tread_thickness_mm: tread_thickness_mm,
            nosing_mm: nosing_mm,
            waist_thickness_mm: waist_thickness_mm,
            railing_side: railing_side,
            railing_height_mm: railing_height_mm,
            mats: mats,
            name: "Ve_Thang_02",
            layer_name: layer_name
          )
          tr_rot = Geom::Transformation.rotation(Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1), 180.degrees)
          y_f2 = turn_dir == "left" ? (2.0 * w + gap) : (-gap)
          tr_pos = Geom::Transformation.translation(Geom::Point3d.new(run1.mm, y_f2.mm, landing_z.mm))
          f2.transform!(tr_pos * tr_rot)

        else
          build_straight_flight(
            root_grp.entities,
            step_count: n,
            width_mm: w,
            riser_mm: riser,
            tread_mm: tread,
            tread_thickness_mm: tread_thickness_mm,
            nosing_mm: nosing_mm,
            waist_thickness_mm: waist_thickness_mm,
            railing_side: railing_side,
            railing_height_mm: railing_height_mm,
            mats: mats,
            name: "Ve_Thang_01",
            layer_name: layer_name
          )
        end

        # Đặt đúng gốc tọa độ & góc xoay mong muốn
        ox = (origin_mm[0] || 0.0).to_f
        oy = (origin_mm[1] || 0.0).to_f
        oz = (origin_mm[2] || 0.0).to_f
        tr = Geom::Transformation.translation(Geom::Point3d.new(ox.mm, oy.mm, oz.mm))
        if rotation_deg.to_f.abs > 1e-4
          tr = tr * Geom::Transformation.rotation(
            Geom::Point3d.new(0, 0, 0),
            Geom::Vector3d.new(0, 0, 1),
            rotation_deg.to_f.degrees
          )
        end
        root_grp.transform!(tr)

        root_grp.set_attribute("MOC_V6", "stair_type", stair_type)
        root_grp.set_attribute("MOC_V6", "step_count", n)
        root_grp.set_attribute("MOC_V6", "riser_mm", riser)
        root_grp.set_attribute("MOC_V6", "tread_mm", tread)
        root_grp.set_attribute("MOC_V6", "blondel_mm", metrics[:blondel_mm])
        root_grp
      end
    end

    module_function

    def staircase(parent_entities = nil, **kwargs)
      Staircase.staircase(parent_entities, **kwargs)
    end
  end
end
