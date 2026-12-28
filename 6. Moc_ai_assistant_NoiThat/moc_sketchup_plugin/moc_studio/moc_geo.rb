# MỘC v6.5 (GĐ B) — MocGeo Ruby SDK Core & Path Geometry Utilities
# Thư viện nguyên thủy hình học kiến trúc & nội thất 0 lỗi mặt/hướng cho SketchUp 2023+.
# 4 trụ cột:
#   1. moc_geo/curved_walls.rb      — Vách bo cong nhiều lớp, khe LED, rải lam bám cung cong, khối bo góc
#   2. moc_geo/moldings_ceiling.rb  — Phào chỉ FollowMe chuẩn góc cua, khung chỉ tường, nẹp inox, trần giật cấp
#   3. moc_geo/walls_openings.rb    — Tường xây, vách ngăn, trổ cửa đi/sổ/vòm, dựng tường từ CAD 2D
#   4. moc_geo/staircase.rb         — Cầu thang thẳng / chữ L / chữ U chuẩn nhân trắc học + lan can kính/tay vịn

require "sketchup.rb"

module MocStudioV6
  module MocGeo
    module PathUtils
      EPS_MM = 0.05

      module_function

      def to_point3d(raw)
        return raw.clone if raw.is_a?(Geom::Point3d)

        if raw.is_a?(Array)
          x = (raw[0] || 0.0).to_f
          y = (raw[1] || 0.0).to_f
          z = (raw[2] || 0.0).to_f
          return Geom::Point3d.new(x.mm, y.mm, z.mm)
        end
        Geom::Point3d.new(0, 0, 0)
      end

      def to_2d_mm(raw)
        if raw.is_a?(Geom::Point3d)
          [raw.x.to_mm.to_f, raw.y.to_mm.to_f]
        elsif raw.is_a?(Array)
          [(raw[0] || 0.0).to_f, (raw[1] || 0.0).to_f]
        else
          [0.0, 0.0]
        end
      end

      def dedupe_2d_mm(pts_2d, tol_mm = EPS_MM)
        out = []
        pts_2d.each do |raw|
          p = to_2d_mm(raw)
          if out.empty?
            out << p
          else
            dx = p[0] - out.last[0]
            dy = p[1] - out.last[1]
            out << p if Math.hypot(dx, dy) > tol_mm
          end
        end
        if out.length > 2
          dx = out.first[0] - out.last[0]
          dy = out.first[1] - out.last[1]
          out.pop if Math.hypot(dx, dy) <= tol_mm
        end
        out
      end

      def dedupe_point3d(pts, tol_mm = EPS_MM)
        tol = tol_mm.mm
        out = []
        pts.each do |pt|
          out << pt if out.empty? || out.last.distance(pt) > tol
        end
        if out.length > 2 && out.first.distance(out.last) <= tol
          out.pop
        end
        out
      end

      # Bo cong nhiều lần tại các đỉnh polyline 2D (hỗ trợ 1 bán kính chung hoặc mảng bán kính riêng từng đỉnh).
      # Tự động kẹp bán kính tối đa 45% cạnh kề để không bao giờ tự giao cắt/gãy cung.
      def fillet_polyline_2d(raw_pts_2d, radii_mm = 0.0, segments_per_arc: 16, closed: false)
        pts = dedupe_2d_mm(raw_pts_2d)
        n = pts.length
        return pts if n < 3

        segs = [segments_per_arc.to_i, 4].max
        radii_arr =
          if radii_mm.is_a?(Array)
            radii_mm.map(&:to_f)
          else
            Array.new(n, radii_mm.to_f)
          end

        return pts if radii_arr.all? { |r| r <= 0.1 }

        out = []
        idx_list = closed ? (0...n).to_a : (0...n).to_a

        idx_list.each do |i|
          if !closed && (i == 0 || i == n - 1)
            out << pts[i]
            next
          end

          p_prev = pts[(i - 1) % n]
          p_curr = pts[i]
          p_next = pts[(i + 1) % n]

          r_req = (radii_arr[i] || 0.0).to_f
          if r_req <= 0.1
            out << p_curr
            next
          end

          v1x = p_prev[0] - p_curr[0]
          v1y = p_prev[1] - p_curr[1]
          len1 = Math.hypot(v1x, v1y)

          v2x = p_next[0] - p_curr[0]
          v2y = p_next[1] - p_curr[1]
          len2 = Math.hypot(v2x, v2y)

          if len1 < 1.0 || len2 < 1.0
            out << p_curr
            next
          end

          u1x = v1x / len1
          u1y = v1y / len1
          u2x = v2x / len2
          u2y = v2y / len2

          dot = [[u1x * u2x + u1y * u2y, -1.0].max, 1.0].min
          angle = Math.acos(dot)
          # Góc quá thẳng hoặc quá gắt thì giữ nguyên đỉnh
          if angle > (Math::PI - 0.02) || angle < 0.05
            out << p_curr
            next
          end

          half = angle / 2.0
          tan_half = Math.tan(half)
          max_tangent = 0.45 * [len1, len2].min
          tangent_dist = r_req / tan_half
          if tangent_dist > max_tangent
            tangent_dist = max_tangent
            r_eff = tangent_dist * tan_half
          else
            r_eff = r_req
          end

          if r_eff <= 0.5
            out << p_curr
            next
          end

          t1 = [p_curr[0] + u1x * tangent_dist, p_curr[1] + u1y * tangent_dist]
          t2 = [p_curr[0] + u2x * tangent_dist, p_curr[1] + u2y * tangent_dist]

          bx = u1x + u2x
          by = u1y + u2y
          blen = Math.hypot(bx, by)
          if blen < 1e-6
            out << p_curr
            next
          end
          bx /= blen
          by /= blen

          center_dist = r_eff / Math.sin(half)
          cx = p_curr[0] + bx * center_dist
          cy = p_curr[1] + by * center_dist

          a1 = Math.atan2(t1[1] - cy, t1[0] - cx)
          a2 = Math.atan2(t2[1] - cy, t2[0] - cx)

          # Chọn chiều cung ngắn nhất từ a1 sang a2
          da = a2 - a1
          da -= 2.0 * Math::PI while da > Math::PI
          da += 2.0 * Math::PI while da < -Math::PI

          (0..segs).each do |k|
            ang = a1 + da * (k.to_f / segs.to_f)
            out << [cx + r_eff * Math.cos(ang), cy + r_eff * Math.sin(ang)]
          end
        end

        dedupe_2d_mm(out)
      end

      # Offset đường polyline 2D (mở hoặc kín) theo chiều pháp tuyến trái (+offset_mm) hoặc phải (-offset_mm).
      # Có miter limit chống văng đỉnh tại góc nhọn.
      def offset_polyline_2d(raw_pts_2d, offset_mm, closed: false, miter_limit: 2.5)
        pts = dedupe_2d_mm(raw_pts_2d)
        n = pts.length
        return pts if n < 2 || offset_mm.to_f.abs < 1e-4

        d = offset_mm.to_f
        seg_count = closed ? n : (n - 1)
        normals = []

        seg_count.times do |i|
          p0 = pts[i]
          p1 = pts[(i + 1) % n]
          dx = p1[0] - p0[0]
          dy = p1[1] - p0[1]
          len = Math.hypot(dx, dy)
          if len < 1e-6
            normals << [0.0, 1.0]
          else
            # Pháp tuyến trái của vector (dx, dy) là (-dy, dx)
            normals << [-dy / len, dx / len]
          end
        end

        out = []
        n.times do |i|
          if !closed && i == 0
            nx, ny = normals[0]
            out << [pts[0][0] + nx * d, pts[0][1] + ny * d]
          elsif !closed && i == n - 1
            nx, ny = normals[n - 2]
            out << [pts[i][0] + nx * d, pts[i][1] + ny * d]
          else
            n_prev = normals[(i - 1) % seg_count]
            n_curr = normals[i % seg_count]
            bx = n_prev[0] + n_curr[0]
            by = n_prev[1] + n_curr[1]
            blen = Math.hypot(bx, by)
            if blen < 1e-6
              out << [pts[i][0] + n_curr[0] * d, pts[i][1] + n_curr[1] * d]
            else
              bx /= blen
              by /= blen
              denom = bx * n_curr[0] + by * n_curr[1]
              scale = denom.abs > 0.2 ? (1.0 / denom) : miter_limit
              scale = miter_limit if scale > miter_limit
              scale = -miter_limit if scale < -miter_limit
              out << [pts[i][0] + bx * d * scale, pts[i][1] + by * d * scale]
            end
          end
        end

        dedupe_2d_mm(out)
      end

      def polyline_length_2d(raw_pts_2d, closed: false)
        pts = dedupe_2d_mm(raw_pts_2d)
        return 0.0 if pts.length < 2

        total = 0.0
        seg_count = closed ? pts.length : (pts.length - 1)
        seg_count.times do |i|
          p0 = pts[i]
          p1 = pts[(i + 1) % pts.length]
          total += Math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        end
        total
      end

      # Lấy mẫu các điểm đều nhau dọc theo polyline 2D (dùng cho rải lam/nan dọc vách cong nhiều lần).
      def sample_along_2d_path(raw_pts_2d, step_mm, start_offset_mm: 0.0, end_offset_mm: 0.0, closed: false)
        pts = dedupe_2d_mm(raw_pts_2d)
        return [] if pts.length < 2 || step_mm.to_f <= 0.1

        segments = []
        cum = 0.0
        seg_count = closed ? pts.length : (pts.length - 1)
        seg_count.times do |i|
          p0 = pts[i]
          p1 = pts[(i + 1) % pts.length]
          dx = p1[0] - p0[0]
          dy = p1[1] - p0[1]
          len = Math.hypot(dx, dy)
          next if len < 1e-6

          tx = dx / len
          ty = dy / len
          segments << {
            p0: p0,
            p1: p1,
            len: len,
            s0: cum,
            s1: cum + len,
            tx: tx,
            ty: ty,
            nx: -ty,
            ny: tx
          }
          cum += len
        end

        return [] if segments.empty?

        usable_end = cum - end_offset_mm.to_f
        s_curr = start_offset_mm.to_f
        return [] if s_curr > usable_end

        samples = []
        seg_idx = 0
        while s_curr <= usable_end + 1e-3
          s_clamped = [[s_curr, 0.0].max, cum].min
          while seg_idx < segments.length - 1 && s_clamped > segments[seg_idx][:s1] + 1e-6
            seg_idx += 1
          end
          seg = segments[seg_idx]
          local_s = s_clamped - seg[:s0]
          px = seg[:p0][0] + seg[:tx] * local_s
          py = seg[:p0][1] + seg[:ty] * local_s
          samples << {
            x: px,
            y: py,
            tx: seg[:tx],
            ty: seg[:ty],
            nx: seg[:nx],
            ny: seg[:ny],
            distance_mm: s_clamped
          }
          s_curr += step_mm.to_f
        end

        samples
      end

      # Tạo face sạch, tự đảo chiều nếu ngược với desired_normal (chống ngược mặt SketchUp).
      def add_clean_face(entities, pts_3d, desired_normal: nil)
        cleaned = dedupe_point3d(pts_3d)
        return nil if cleaned.length < 3

        face = entities.add_face(cleaned)
        return nil if face.nil?

        if desired_normal
          dn =
            if desired_normal.is_a?(Geom::Vector3d)
              desired_normal
            else
              Geom::Vector3d.new(desired_normal[0].to_f, desired_normal[1].to_f, desired_normal[2].to_f)
            end
          face.reverse! if dn.length > 1e-6 && face.normal.dot(dn) < 0.0
        end
        face
      end

      # Đùn 1 vòng kín 2D (tọa độ mm) lên cao height_mm từ cao độ z_bottom_mm, hỗ trợ lỗ khoét.
      def extrude_polygon_z(entities, outer_2d_mm, z_bottom_mm, height_mm, holes_2d_mm: [], material: nil)
        h = height_mm.to_f
        return nil if h.abs < 0.1

        z0 = z_bottom_mm.to_f
        outer_pts = dedupe_2d_mm(outer_2d_mm).map { |p| Geom::Point3d.new(p[0].mm, p[1].mm, z0.mm) }
        return nil if outer_pts.length < 3

        desired_nz = h >= 0 ? 1.0 : -1.0
        before_faces = entities.grep(Sketchup::Face)
        face = add_clean_face(entities, outer_pts, desired_normal: [0, 0, desired_nz])
        return nil if face.nil?

        holes_2d_mm.each do |hole|
          h_pts = dedupe_2d_mm(hole).map { |p| Geom::Point3d.new(p[0].mm, p[1].mm, z0.mm) }
          next if h_pts.length < 3

          h_face = entities.add_face(h_pts)
          if h_face && h_face.valid? && h_face != face
            h_face.erase!
          end
        end

        # SketchUp có thể tái tạo handle face ngoài sau khi khoét lỗ -> truy tìm lại face hợp lệ
        unless face.valid?
          candidates = (entities.grep(Sketchup::Face) - before_faces).select(&:valid?)
          candidates = entities.grep(Sketchup::Face).select(&:valid?) if candidates.empty?
          face = candidates.max_by(&:area)
        end
        return nil if face.nil? || !face.valid?

        face.reverse! if face.normal.z * desired_nz < 0.0
        face.material = material if material
        face.back_material = material if material
        face.pushpull(h.abs.mm)
        true
      end

      # Dựng khối dải tường/vách kín dọc theo path 2D (hỗ trợ cả đường mở & khép kín).
      def build_ribbon_solid(entities, path_2d_mm, offset_mm, thickness_mm, z_bottom_mm, height_mm, closed: false, material: nil)
        pts = dedupe_2d_mm(path_2d_mm)
        t = thickness_mm.to_f
        return false if pts.length < 2 || t.abs < 0.1 || height_mm.to_f.abs < 0.1

        inner_edge = offset_mm.to_f.abs < 1e-4 ? pts : offset_polyline_2d(pts, offset_mm, closed: closed)
        outer_edge = offset_polyline_2d(pts, offset_mm.to_f + t, closed: closed)
        return false if inner_edge.length < 2 || outer_edge.length < 2

        if closed
          # Đường khép kín: mặt ngoài là outer, lỗ bên trong là inner (tự so diện tích)
          area_in = polygon_signed_area_2d(inner_edge).abs
          area_out = polygon_signed_area_2d(outer_edge).abs
          if area_out >= area_in
            extrude_polygon_z(entities, outer_edge, z_bottom_mm, height_mm, holes_2d_mm: [inner_edge], material: material)
          else
            extrude_polygon_z(entities, inner_edge, z_bottom_mm, height_mm, holes_2d_mm: [outer_edge], material: material)
          end
        else
          loop_2d = inner_edge + outer_edge.reverse
          extrude_polygon_z(entities, loop_2d, z_bottom_mm, height_mm, material: material)
        end
      end

      def polygon_signed_area_2d(pts_2d)
        n = pts_2d.length
        return 0.0 if n < 3

        sum = 0.0
        n.times do |i|
          p0 = pts_2d[i]
          p1 = pts_2d[(i + 1) % n]
          sum += (p0[0] * p1[1] - p1[0] * p0[1])
        end
        0.5 * sum
      end
    end

    module_function

    def resolve_entities(parent_entities = nil)
      return parent_entities unless parent_entities.nil?

      model = Sketchup.active_model
      raise "Khong co model SketchUp dang mo." if model.nil?

      model.active_entities
    end

    def ensure_layer(model, layer_name)
      lname = layer_name.to_s.strip
      lname = "8. Trang tri / Phao chi" if lname.empty?
      model.layers[lname] || model.layers.add(lname)
    end

    def ensure_material(model, mat_name, rgb = nil, alpha = 1.0)
      return nil if mat_name.nil? || mat_name.to_s.strip.empty?

      mname = mat_name.to_s.strip
      mat = model.materials[mname] || model.materials.add(mname)
      if rgb.is_a?(Array) && rgb.length >= 3
        mat.color = Sketchup::Color.new(rgb[0].to_i, rgb[1].to_i, rgb[2].to_i)
      end
      mat.alpha = alpha.to_f if alpha.to_f < 1.0
      mat
    end

    def new_tier2_group(parent_entities, name, layer_name: "8. Trang tri / Phao chi", tag_kind: "moc_geo")
      ents = resolve_entities(parent_entities)
      model = ents.model
      grp = ents.add_group
      grp.name = name.to_s
      grp.layer = ensure_layer(model, layer_name)
      grp.set_attribute("MOC_V6", "tier", 2)
      grp.set_attribute("MOC_V6", "is_abf_protected", false)
      grp.set_attribute("MOC_V6", "geo_kind", tag_kind.to_s)
      grp
    end
  end
end

require_relative "moc_geo/curved_walls"
require_relative "moc_geo/moldings_ceiling"
require_relative "moc_geo/walls_openings"
require_relative "moc_geo/staircase"
