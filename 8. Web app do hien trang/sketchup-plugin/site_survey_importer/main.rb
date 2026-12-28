require 'sketchup.rb'
require 'json'

module SiteSurveyPro
  module Importer
    TAG_NAMES = %w[00_KhungVuong_AnToan 01_San 02_Tuong 03_Cot 04_DamTran 05_HopRem 06_MEP_Markers].freeze

    def self.ensure_tags(model)
      tags = {}
      TAG_NAMES.each do |name|
        tags[name] = model.layers[name] || model.layers.add(name)
      end
      tags
    end

    def self.pt3d(x_mm, y_mm, z_mm = 0, offset_x_mm = 0)
      Geom::Point3d.new((x_mm + offset_x_mm).mm, (-y_mm).mm, z_mm.mm)
    end

    def self.add_box(entities, pts_xy, z0_mm, z1_mm, offset_x_mm = 0)
      return if pts_xy.length < 3 || z1_mm <= z0_mm
      base_pts = pts_xy.map { |p| pt3d(p[0], p[1], z0_mm, offset_x_mm) }
      face = entities.add_face(base_pts)
      return unless face
      # Ensure upward normal (+Z) before pushpull so no reversed faces occur
      face.reverse! if face.normal.z < 0
      face.pushpull((z1_mm - z0_mm).mm)
    end

    def self.add_cylinder(entities, cx_mm, cy_mm, radius_mm, z0_mm, z1_mm, offset_x_mm = 0, segs = 24)
      return if radius_mm <= 1.0 || z1_mm <= z0_mm
      center = pt3d(cx_mm, cy_mm, z0_mm, offset_x_mm)
      edges = entities.add_circle(center, Geom::Vector3d.new(0, 0, 1), radius_mm.mm, segs)
      return unless edges && !edges.empty?
      face = entities.add_face(edges)
      return unless face
      face.reverse! if face.normal.z < 0
      face.pushpull((z1_mm - z0_mm).mm)
    end

    def self.compute_arc_geom(sx, sy, ex, ey, sagitta)
      return nil if sagitta.nil? || sagitta.abs < 1.0
      chord = Math.hypot(ex - sx, ey - sy)
      return nil if chord < 10.0
      dir = sagitta >= 0 ? 1.0 : -1.0
      h = [sagitta.abs, chord / 2.0 - 0.5].min
      return nil if h < 0.5
      r = (chord * chord) / (8.0 * h) + h / 2.0
      ux = (ex - sx) / chord
      uy = (ey - sy) / chord
      nx = uy * dir
      ny = -ux * dir
      mx = (sx + ex) / 2.0
      my = (sy + ey) / 2.0
      apex_x = mx + nx * h
      apex_y = my + ny * h
      cx = mx - nx * (r - h)
      cy = my - ny * (r - h)
      a1 = Math.atan2(sy - cy, sx - cx)
      am = Math.atan2(apex_y - cy, apex_x - cx)
      dm = am - a1
      dm -= Math::PI * 2 while dm > Math::PI
      dm += Math::PI * 2 while dm < -Math::PI
      ang_dir = dm >= 0 ? 1.0 : -1.0
      sweep = 2.0 * dm.abs
      { cx: cx, cy: cy, r: r, a1: a1, ang_dir: ang_dir, sweep: sweep, arc_len: r * sweep, sag: dir * h }
    end

    def self.point_on_arc(arc, dist_mm)
      t = arc[:arc_len] > 1e-3 ? (dist_mm / arc[:arc_len]) : 0.0
      ang = arc[:a1] + arc[:ang_dir] * arc[:sweep] * t
      ca = Math.cos(ang)
      sa = Math.sin(ang)
      tx = -arc[:ang_dir] * sa
      ty = arc[:ang_dir] * ca
      { x: arc[:cx] + ca * arc[:r], y: arc[:cy] + sa * arc[:r], nx: ty, ny: -tx }
    end

    def self.import_json_file
      path = UI.openpanel('Chọn file Site-Survey Pro (.survey.json)', '', 'Survey JSON|*.json||')
      return unless path

      data = JSON.parse(File.read(path, encoding: 'UTF-8'))
      rooms = data['rooms'] || []
      return if rooms.empty?

      model = Sketchup.active_model
      model.start_operation('Site-Survey Pro Import', true)
      begin
        tags = ensure_tags(model)
        offset_x = 0.0

        rooms.each_with_index do |room, r_idx|
          verts = room['vertices'] || []
          walls = room['walls'] || []
          next if verts.length < 3

          ceil_h = (room['ceilingHeight'] || 2700).to_f
          v_raw = {}
          verts.each { |v| v_raw[v['id']] = [v['x'].to_f, v['y'].to_f] }

          # Rotate & translate room so Datum Wall (datumWallId or first wall) aligns strictly to SketchUp Red Axis (0 deg)
          datum_wall = (room['datumWallId'] && walls.find { |w| w['id'] == room['datumWallId'] }) || walls[0]
          ox, oy, cos_a, sin_a = 0.0, 0.0, 1.0, 0.0
          if datum_wall && v_raw[datum_wall['startVertexId']] && v_raw[datum_wall['endVertexId']]
            ds = v_raw[datum_wall['startVertexId']]
            de = v_raw[datum_wall['endVertexId']]
            theta = Math.atan2(de[1] - ds[1], de[0] - ds[0])
            ox, oy = ds[0], ds[1]
            cos_a = Math.cos(-theta)
            sin_a = Math.sin(-theta)
          end

          xform = lambda do |px, py|
            dx = px - ox
            dy = py - oy
            [dx * cos_a - dy * sin_a, dx * sin_a + dy * cos_a]
          end

          v_map = {}
          verts.each do |v|
            tx, ty = xform.call(v['x'].to_f, v['y'].to_f)
            v_map[v['id']] = { 'x' => tx, 'y' => ty }
          end

          # 00_KhungVuong_AnToan (Safe 90-deg Reference Guide aligned with SketchUp Red/Green Axes)
          xs_all = v_map.values.map { |p| p['x'] }
          ys_all = v_map.values.map { |p| p['y'] }
          safe_grp = model.active_entities.add_group
          safe_grp.name = "00_KhungVuong_AnToan_#{room['name']}"
          safe_grp.layer = tags['00_KhungVuong_AnToan']
          min_x, max_x = xs_all.min, xs_all.max
          min_y, max_y = ys_all.min, ys_all.max
          safe_pts = [
            pt3d(min_x, min_y, 2.0, offset_x),
            pt3d(max_x, min_y, 2.0, offset_x),
            pt3d(max_x, max_y, 2.0, offset_x),
            pt3d(min_x, max_y, 2.0, offset_x)
          ]
          4.times { |i| safe_grp.entities.add_line(safe_pts[i], safe_pts[(i + 1) % 4]) }

          # 01_San (traces curved walls smoothly)
          floor_grp = model.active_entities.add_group
          floor_grp.name = "01_San_#{room['name']}"
          floor_grp.layer = tags['01_San']
          floor_xy = []
          walls.each do |w|
            vs = v_map[w['startVertexId']]
            ve = v_map[w['endVertexId']]
            next unless vs && ve
            arc = compute_arc_geom(vs['x'], vs['y'], ve['x'], ve['y'], w['arcSagitta']&.to_f)
            if arc
              segs = [[(arc[:sweep] / Math::PI * 24.0).round, 12].max, 36].min
              segs.times do |i|
                pt = point_on_arc(arc, arc[:arc_len] * i / segs.to_f)
                floor_xy << [pt[:x], pt[:y]]
              end
            else
              floor_xy << [vs['x'], vs['y']]
            end
          end
          floor_xy = verts.map { |v| [v_map[v['id']]['x'], v_map[v['id']]['y']] } if floor_xy.length < 3
          add_box(floor_grp.entities, floor_xy, -120.0, 0.0, offset_x)

          # 02_Tuong (with opening cutouts C1/C2)
          wall_grp = model.active_entities.add_group
          wall_grp.name = "02_Tuong_#{room['name']}"
          wall_grp.layer = tags['02_Tuong']

          beam_grp = model.active_entities.add_group
          beam_grp.name = "04_DamTran_#{room['name']}"
          beam_grp.layer = tags['04_DamTran']

          curtain_grp = model.active_entities.add_group
          curtain_grp.name = "05_HopRem_#{room['name']}"
          curtain_grp.layer = tags['05_HopRem']

          mep_grp = model.active_entities.add_group
          mep_grp.name = "06_MEP_#{room['name']}"
          mep_grp.layer = tags['06_MEP_Markers']

          walls.each do |w|
            vs = v_map[w['startVertexId']]
            ve = v_map[w['endVertexId']]
            next unless vs && ve

            sx, sy = vs['x'].to_f, vs['y'].to_f
            ex, ey = ve['x'].to_f, ve['y'].to_f
            chord_len = Math.hypot(ex - sx, ey - sy)
            next if chord_len < 1.0

            ux = (ex - sx) / chord_len
            uy = (ey - sy) / chord_len
            # Outward normal for CW inner-face polygon in screen coords
            nx = uy
            ny = -ux
            thick = (w['thickness'] || 110).to_f
            arc = compute_arc_geom(sx, sy, ex, ey, w['arcSagitta']&.to_f)
            len = arc ? arc[:arc_len] : chord_len

            add_seg = lambda do |s_off, e_off, z0, z1|
              next if e_off <= s_off || z1 <= z0
              if arc
                total_segs = [[(arc[:sweep] / Math::PI * 24.0).round, 12].max, 36].min
                sub_segs = [[(total_segs * (e_off - s_off) / [arc[:arc_len], 1.0].max).round, 2].max, 36].min
                sub_segs.times do |i|
                  d0 = s_off + (e_off - s_off) * i / sub_segs.to_f
                  d1 = s_off + (e_off - s_off) * (i + 1) / sub_segs.to_f
                  p0i = point_on_arc(arc, d0)
                  p1i = point_on_arc(arc, d1)
                  p0 = [p0i[:x], p0i[:y]]
                  p1 = [p1i[:x], p1i[:y]]
                  p2 = [p1i[:x] + p1i[:nx] * thick, p1i[:y] + p1i[:ny] * thick]
                  p3 = [p0i[:x] + p0i[:nx] * thick, p0i[:y] + p0i[:ny] * thick]
                  add_box(wall_grp.entities, [p0, p1, p2, p3], z0, z1, offset_x)
                end
              else
                p0 = [sx + ux * s_off, sy + uy * s_off]
                p1 = [sx + ux * e_off, sy + uy * e_off]
                p2 = [p1[0] + nx * thick, p1[1] + ny * thick]
                p3 = [p0[0] + nx * thick, p0[1] + ny * thick]
                add_box(wall_grp.entities, [p0, p1, p2, p3], z0, z1, offset_x)
              end
            end

            openings = (w['openings'] || []).sort_by { |o| o['offsetFromStart'].to_f }
            if openings.empty?
              add_seg.call(0.0, len, 0.0, ceil_h)
            else
              cursor = 0.0
              openings.each do |op|
                s = [[op['offsetFromStart'].to_f, cursor].max, len].min
                e = [[op['offsetFromStart'].to_f + op['width'].to_f, s].max, len].min
                add_seg.call(cursor, s, 0.0, ceil_h) if s > cursor
                c1 = op['sillHeight'].to_f
                c2 = op['height'].to_f
                add_seg.call(s, e, 0.0, [c1, ceil_h].min) if c1 > 0
                add_seg.call(s, e, c1 + c2, ceil_h) if (c1 + c2) < ceil_h
                cursor = e
              end
              add_seg.call(cursor, len, 0.0, ceil_h) if cursor < len
            end

            # Beams
            (w['beams'] || []).each do |b|
              b_s = b['offsetFromStart'].to_f
              b_e = b_s + b['length'].to_f
              dep = b['depth'].to_f
              drop = b['dropHeight'].to_f
              p0 = [sx + ux * b_s, sy + uy * b_s]
              p1 = [sx + ux * b_e, sy + uy * b_e]
              p2 = [p1[0] - nx * dep, p1[1] - ny * dep]
              p3 = [p0[0] - nx * dep, p0[1] - ny * dep]
              add_box(beam_grp.entities, [p0, p1, p2, p3], ceil_h - drop, ceil_h, offset_x)
            end

            # Curtain boxes
            (w['curtainBoxes'] || []).each do |cb|
              c_s = cb['offsetFromStart'].to_f
              c_e = c_s + cb['length'].to_f
              cw = cb['width'].to_f
              cd = cb['depth'].to_f
              p0 = [sx + ux * c_s, sy + uy * c_s]
              p1 = [sx + ux * c_e, sy + uy * c_e]
              p2 = [p1[0] - nx * cw, p1[1] - ny * cw]
              p3 = [p0[0] - nx * cw, p0[1] - ny * cw]
              add_box(curtain_grp.entities, [p0, p1, p2, p3], ceil_h - cd, ceil_h, offset_x)
            end

            # MEP Markers
            (w['mepPoints'] || []).each do |m|
              mx = sx + ux * m['offsetFromStart'].to_f - nx * 20.0
              my = sy + uy * m['offsetFromStart'].to_f - ny * 20.0
              mz = m['elevationZ'].to_f
              box = [[mx - 40, my - 40], [mx + 40, my - 40], [mx + 40, my + 40], [mx - 40, my + 40]]
              add_box(mep_grp.entities, box, [0.0, mz - 40].max, mz + 40, offset_x)
            end
          end

          # 03_Cot (rectangular prisms or native 24-segment SketchUp cylinders for round columns)
          cols = room['columns'] || []
          unless cols.empty?
            col_grp = model.active_entities.add_group
            col_grp.name = "03_Cot_#{room['name']}"
            col_grp.layer = tags['03_Cot']
            cols.each do |c|
              cx, cy = xform.call(c['x'].to_f, c['y'].to_f)
              cw, cd = c['width'].to_f, c['depth'].to_f
              if c['shape'] == 'round'
                r = cw / 2.0
                add_cylinder(col_grp.entities, cx + r, cy + r, r, 0.0, ceil_h, offset_x, 24)
              else
                add_box(col_grp.entities, [[cx, cy], [cx + cw, cy], [cx + cw, cy + cd], [cx, cy + cd]], 0.0, ceil_h, offset_x)
              end
            end
          end

          xs = verts.map { |v| v['x'].to_f }
          offset_x += (xs.max - xs.min) + 2000.0
        end

        # Auto create Top Scene
        model.pages.add('Top_SiteSurvey') unless model.pages['Top_SiteSurvey']
        model.active_view.zoom_extents
        model.commit_operation
        UI.messagebox("Site-Survey Pro: Đã nhập thành công #{rooms.length} phòng (đơn vị mm, chuẩn 0mm)!")
      rescue => e
        model.abort_operation
        UI.messagebox("Lỗi nhập Site-Survey JSON: #{e.message}")
      end
    end

    unless file_loaded?(__FILE__)
      menu = UI.menu('Extensions')
      menu.add_item('Site-Survey Pro: Nhập .survey.json') { import_json_file }
      file_loaded(__FILE__)
    end
  end
end
