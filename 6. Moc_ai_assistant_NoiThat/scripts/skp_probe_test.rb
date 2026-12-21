# MỘC v5.5.1 — Script Ruby test cứng SketchUp 2023 xuất ép VERSION_2020 qua SUCCESS.flag
# Placeholder __JOB_DIR__ sẽ được scripts/test_skp_headless.py thay bằng C:/Temp/moc_skp_job/<job_id>

JOB_DIR = "__JOB_DIR__"
OUT_SKP = File.join(JOB_DIR, "probe_box_v2020.skp")
FLAG_TMP = File.join(JOB_DIR, "SUCCESS.flag.tmp")
FLAG_FINAL = File.join(JOB_DIR, "SUCCESS.flag")
ERR_FILE = File.join(JOB_DIR, "ERROR.log")
START_LOG = File.join(JOB_DIR, "STARTED.log")

File.open(START_LOG, "w") { |f| f.write("STARTED pid=#{Process.pid} time=#{Time.now}\n") } rescue nil

def moc_write_error(msg)
  File.open(ERR_FILE, "w") { |f| f.write(msg.to_s) }
rescue => _e
  # ignore
end

def moc_run_probe(attempt = 0)
  begin
    model = Sketchup.active_model
    if model.nil?
      if attempt < 10
        Sketchup.file_new rescue nil
        UI.start_timer(0.5, false) { moc_run_probe(attempt + 1) }
        return
      else
        moc_write_error("Sketchup.active_model van la nil sau 10 lan thu.")
        Sketchup.quit rescue nil
        return
      end
    end

    model.start_operation("MOC_Probe_Box", true)
    entities = model.active_entities
    entities.clear!
    grp = entities.add_group
    grp.name = "MOC_PROBE_BOX_600x600x820"

    # Tạo mặt đáy 600mm x 600mm (Coordinate Contract: bắt buộc dùng .mm)
    pts = [
      Geom::Point3d.new(0.0.mm, 0.0.mm, 0.0.mm),
      Geom::Point3d.new(600.0.mm, 0.0.mm, 0.0.mm),
      Geom::Point3d.new(600.0.mm, 600.0.mm, 0.0.mm),
      Geom::Point3d.new(0.0.mm, 600.0.mm, 0.0.mm)
    ]
    face = grp.entities.add_face(pts)
    if face.nil?
      raise "Khong tao duoc face cho khoi thu nghiem."
    end

    # Kiểm tra hướng face.normal trước khi pushpull theo trục +Z
    face.reverse! if face.normal.z < 0.0
    face.pushpull(820.0.mm)
    model.commit_operation

    # Lưu ép VERSION_2020
    saved = model.save(OUT_SKP, Sketchup::Model::VERSION_2020)
    if !saved || !File.exist?(OUT_SKP) || File.size(OUT_SKP) <= 0
      raise "Luu file SKP VERSION_2020 that bai hoac size == 0."
    end

    # Ghi cờ hoàn tất theo cơ chế atomic rename
    File.open(FLAG_TMP, "w") do |f|
      f.write("OK|version=2020|size=#{File.size(OUT_SKP)}|pid=#{Process.pid}\n")
    end
    File.rename(FLAG_TMP, FLAG_FINAL)
  rescue => e
    moc_write_error("#{e.class}: #{e.message}\n#{(e.backtrace || []).join("\n")}")
  ensure
    UI.start_timer(0.3, false) { Sketchup.quit rescue nil }
  end
end

UI.start_timer(0.5, false) { moc_run_probe(0) }
