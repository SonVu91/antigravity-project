require 'sketchup.rb'
require 'json'

module SiteSurveyPro
  module Importer
    TAG_NAMES = %w[01_San 02_Tuong 03_Cot 04_DamTran 05_HopRem 06_MEP_Markers].freeze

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
          v_map = {}
          verts.each { |v| v_map[v['id']] = v }

          # 01_San
          floor_grp = model.active_entities.add_group
          floor_grp.name = "01_San_#{room['name']}"
          floor_grp.layer = tags['01_San']
          floor_xy = verts.map { |v| [v['x'].to_f, v['y'].to_f] }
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
            len = Math.hypot(ex - sx, ey - sy)
            next if len < 1.0

            ux = (ex - sx) / len
            uy = (ey - sy) / len
            # Outward normal for CW inner-face polygon in screen coords
            nx = uy
            ny = -ux
            thick = (w['thickness'] || 110).to_f

            add_seg = lambda do |s_off, e_off, z0, z1|
              next if e_off <= s_off || z1 <= z0
              p0 = [sx + ux * s_off, sy + uy * s_off]
              p1 = [sx + ux * e_off, sy + uy * e_off]
              p2 = [p1[0] + nx * thick, p1[1] + ny * thick]
              p3 = [p0[0] + nx * thick, p0[1] + ny * thick]
              add_box(wall_grp.entities, [p0, p1, p2, p3], z0, z1, offset_x)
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

          # 03_Cot
          cols = room['columns'] || []
          unless cols.empty?
            col_grp = model.active_entities.add_group
            col_grp.name = "03_Cot_#{room['name']}"
            col_grp.layer = tags['03_Cot']
            cols.each do |c|
              cx, cy = c['x'].to_f, c['y'].to_f
              cw, cd = c['width'].to_f, c['depth'].to_f
              add_box(col_grp.entities, [[cx, cy], [cx + cw, cy], [cx + cw, cy + cd], [cx, cy + cd]], 0.0, ceil_h, offset_x)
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
