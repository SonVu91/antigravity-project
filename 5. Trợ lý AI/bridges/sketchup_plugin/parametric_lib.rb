# frozen_string_literal: true
# Parametric 3D Modeling Library for SketchUp 2023 (All inputs in millimeters)

module Antigravity3D
  module ParametricLib
    extend self

    def ensure_tag(model, tag_name)
      return nil if tag_name.nil? || tag_name.to_s.strip.empty?
      layers = model.layers
      layers[tag_name] || layers.add(tag_name)
    end

    def ensure_material(model, mat_name, rgb = [215, 205, 190])
      return nil if mat_name.nil? || mat_name.to_s.strip.empty?
      mats = model.materials
      mat = mats[mat_name]
      unless mat
        mat = mats.add(mat_name)
        mat.color = Sketchup::Color.new(rgb[0], rgb[1], rgb[2])
      end
      mat
    end

    def add_box_entities(entities, x_mm, y_mm, z_mm, w_mm, d_mm, h_mm, material = nil)
      x = x_mm.to_f.mm
      y = y_mm.to_f.mm
      z = z_mm.to_f.mm
      w = w_mm.to_f.mm
      d = d_mm.to_f.mm
      h = h_mm.to_f.mm

      pts = [
        Geom::Point3d.new(x, y, z),
        Geom::Point3d.new(x + w, y, z),
        Geom::Point3d.new(x + w, y + d, z),
        Geom::Point3d.new(x, y + d, z)
      ]
      face = entities.add_face(pts)
      face.reverse! if face.normal.z < 0
      face.pushpull(h)
      if material
        entities.grep(Sketchup::Face).each { |f| f.material = material; f.back_material = material }
      end
      face
    end

    def create_box(model, params)
      w = (params['width_mm'] || 1000).to_f
      d = (params['depth_mm'] || 600).to_f
      h = (params['height_mm'] || 810).to_f
      x = (params['x_mm'] || 0).to_f
      y = (params['y_mm'] || 0).to_f
      z = (params['z_mm'] || 0).to_f
      name = params['name'] || "Box_#{w.to_i}x#{d.to_i}x#{h.to_i}"
      tag_name = params['tag'] || '02_Cabinetry_General'
      mat_name = params['material'] || 'MAT_Wood_AnCuong_Default'

      group = model.active_entities.add_group
      group.name = name
      tag = ensure_tag(model, tag_name)
      group.layer = tag if tag
      mat = ensure_material(model, mat_name)
      add_box_entities(group.entities, 0, 0, 0, w, d, h, mat)

      tr = Geom::Transformation.translation(Geom::Vector3d.new(x.mm, y.mm, z.mm))
      group.transform!(tr)
      if params['rotation_deg'] && params['rotation_deg'].to_f != 0.0
        rot = Geom::Transformation.rotation(
          Geom::Point3d.new(x.mm, y.mm, z.mm),
          Geom::Vector3d.new(0, 0, 1),
          params['rotation_deg'].to_f.degrees
        )
        group.transform!(rot)
      end
      group
    end

    def create_wall(model, params)
      s = params['start_mm'] || [0, 0]
      e = params['end_mm'] || [3000, 0]
      thick = (params['thickness_mm'] || 110).to_f
      height = (params['height_mm'] || 2700).to_f
      dx = e[0].to_f - s[0].to_f
      dy = e[1].to_f - s[1].to_f
      length = Math.sqrt(dx * dx + dy * dy)
      return nil if length < 1.0

      angle_rad = Math.atan2(dy, dx)
      group = model.active_entities.add_group
      group.name = params['wall_id'] || "Wall_#{length.to_i}mm"
      tag = ensure_tag(model, params['layer'] || '01_Architecture_Wall')
      group.layer = tag if tag
      mat = ensure_material(model, 'MAT_Paint_White_Matte', [242, 240, 236])

      add_box_entities(group.entities, 0, -thick / 2.0, 0, length, thick, height, mat)
      tr_rot = Geom::Transformation.rotation(ORIGIN, Z_AXIS, angle_rad)
      tr_mov = Geom::Transformation.translation(Geom::Vector3d.new(s[0].to_f.mm, s[1].to_f.mm, 0))
      group.transform!(tr_mov * tr_rot)
      group
    end

    def create_parametric_cabinet(model, params)
      w = (params['width_mm'] || 1800).to_f
      d = (params['depth_mm'] || 600).to_f
      h = (params['height_mm'] || 820).to_f
      x = (params['x_mm'] || 0).to_f
      y = (params['y_mm'] || 0).to_f
      z = (params['z_mm'] || 0).to_f
      plinth_h = (params['plinth_height_mm'] || 100).to_f
      door_thick = 18.0
      gap = 3.0
      carcass_d = [d - door_thick, 100.0].max

      group = model.active_entities.add_group
      group.name = params['name'] || "Cabinet_#{w.to_i}x#{d.to_i}x#{h.to_i}"
      tag = ensure_tag(model, params['tag'] || '02_Cabinetry_General')
      group.layer = tag if tag

      mat_carcass = ensure_material(model, params['carcass_material'] || 'MAT_Wood_AnCuong_Carcass', [230, 226, 220])
      mat_door = ensure_material(model, params['door_material'] || 'MAT_Wood_AnCuong_MS388', [176, 146, 114])
      mat_plinth = ensure_material(model, 'MAT_Plinth_Dark', [60, 60, 60])

      # 1. Plinth (recessed 40mm from front)
      if plinth_h > 0 && h > plinth_h + 100
        g_plinth = group.entities.add_group
        g_plinth.name = 'Plinth'
        add_box_entities(g_plinth.entities, 0, 40.0, 0, w, [carcass_d - 40.0, 80.0].max, plinth_h, mat_plinth)
      else
        plinth_h = 0.0
      end

      # 2. Carcass body
      g_body = group.entities.add_group
      g_body.name = 'Carcass'
      add_box_entities(g_body.entities, 0, door_thick, plinth_h, w, carcass_d, h - plinth_h, mat_carcass)

      # 3. Doors (auto-divided so each door is ~450-550mm wide, with 3mm gap)
      door_count = [(w / 480.0).round, 1].max
      door_w = (w - gap * (door_count + 1)) / door_count.to_f
      door_h = [h - plinth_h - gap * 2.0, 50.0].max

      door_count.times do |i|
        dx = gap + i * (door_w + gap)
        g_door = group.entities.add_group
        g_door.name = "Door_#{i + 1}"
        add_box_entities(g_door.entities, dx, 0.0, plinth_h + gap, door_w, door_thick, door_h, mat_door)
      end

      tr = Geom::Transformation.translation(Geom::Vector3d.new(x.mm, y.mm, z.mm))
      group.transform!(tr)
      if params['rotation_deg'] && params['rotation_deg'].to_f != 0.0
        rot = Geom::Transformation.rotation(
          Geom::Point3d.new(x.mm, y.mm, z.mm),
          Z_AXIS,
          params['rotation_deg'].to_f.degrees
        )
        group.transform!(rot)
      end
      group
    end

    def create_wall_panel(model, params)
      w = (params['width_mm'] || 2400).to_f
      d = (params['depth_mm'] || 35).to_f
      h = (params['height_mm'] || 2700).to_f
      x = (params['x_mm'] || 0).to_f
      y = (params['y_mm'] || 0).to_f
      z = (params['z_mm'] || 0).to_f
      slat_w = (params['slat_width_mm'] || 25).to_f
      slat_gap = (params['slat_gap_mm'] || 15).to_f
      backing_d = 12.0
      slat_d = [d - backing_d, 10.0].max

      group = model.active_entities.add_group
      group.name = params['name'] || "WallPanel_#{w.to_i}x#{h.to_i}"
      tag = ensure_tag(model, params['tag'] || '03_WallPanel_General')
      group.layer = tag if tag

      mat_back = ensure_material(model, 'MAT_WallPanel_Backing', [75, 70, 66])
      mat_slat = ensure_material(model, params['material'] || 'MAT_Wood_Fluted_Oak', [185, 150, 110])

      g_back = group.entities.add_group
      g_back.name = 'Backing'
      add_box_entities(g_back.entities, 0, slat_d, 0, w, backing_d, h, mat_back)

      step = slat_w + slat_gap
      count = (w / step).floor
      count.times do |i|
        g_slat = group.entities.add_group
        g_slat.name = "Slat_#{i + 1}"
        add_box_entities(g_slat.entities, i * step, 0.0, 0.0, slat_w, slat_d, h, mat_slat)
      end

      tr = Geom::Transformation.translation(Geom::Vector3d.new(x.mm, y.mm, z.mm))
      group.transform!(tr)
      if params['rotation_deg'] && params['rotation_deg'].to_f != 0.0
        rot = Geom::Transformation.rotation(
          Geom::Point3d.new(x.mm, y.mm, z.mm),
          Z_AXIS,
          params['rotation_deg'].to_f.degrees
        )
        group.transform!(rot)
      end
      group
    end

    def create_smart_proxy(model, params)
      category = (params['category'] || 'furniture').to_s.downcase
      style_tags = Array(params['style_tags']).map(&:to_s).join('_')
      style_tags = 'modern' if style_tags.empty?
      w = (params['width_mm'] || 2000).to_f
      d = (params['depth_mm'] || 900).to_f
      h = (params['height_mm'] || 800).to_f
      x = (params['x_mm'] || 0).to_f
      y = (params['y_mm'] || 0).to_f
      z = (params['z_mm'] || 0).to_f

      proxy_name = "PROXY__#{category}__#{style_tags}__#{w.to_i}x#{d.to_i}x#{h.to_i}"
      group = model.active_entities.add_group
      group.name = proxy_name
      tag = ensure_tag(model, '04_Proxy_LooseFurniture')
      group.layer = tag if tag

      mat = ensure_material(model, 'MAT_Proxy_Placeholder', [120, 175, 220])
      mat.alpha = 0.45
      add_box_entities(group.entities, 0, 0, 0, w, d, h, mat)

      group.set_attribute('antigravity_proxy', 'category', category)
      group.set_attribute('antigravity_proxy', 'style_tags', style_tags)
      group.set_attribute('antigravity_proxy', 'width_mm', w)
      group.set_attribute('antigravity_proxy', 'depth_mm', d)
      group.set_attribute('antigravity_proxy', 'height_mm', h)
      group.set_attribute('antigravity_proxy', 'rotation_deg', (params['rotation_deg'] || 0).to_f)

      tr = Geom::Transformation.translation(Geom::Vector3d.new(x.mm, y.mm, z.mm))
      group.transform!(tr)
      if params['rotation_deg'] && params['rotation_deg'].to_f != 0.0
        rot = Geom::Transformation.rotation(
          Geom::Point3d.new(x.mm, y.mm, z.mm),
          Z_AXIS,
          params['rotation_deg'].to_f.degrees
        )
        group.transform!(rot)
      end
      group
    end
  end
end
