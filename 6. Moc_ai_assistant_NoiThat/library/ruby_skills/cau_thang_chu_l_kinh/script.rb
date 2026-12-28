# Skill mẫu xưởng: Cầu thang chuẩn Blondel + lan can kính + tay vịn gỗ
grp = geo.staircase(
  entities,
  type: params["stair_type"].to_s,
  origin_mm: [0.0, 0.0, 0.0],
  total_height_mm: params["total_height_mm"].to_f,
  width_mm: params["width_mm"].to_f,
  tread_mm: params["tread_mm"].to_f,
  turn: params["turn"].to_s,
  railing_side: params["railing_side"].to_s,
  name: "MOC_CauThang_ChuanXuong"
)

result["group_name"] = grp.name
result["step_count"] = grp.get_attribute("MOC_V6", "step_count")
result["riser_mm"] = grp.get_attribute("MOC_V6", "riser_mm")
log("Da dung cau thang #{params['stair_type']} cao #{params['total_height_mm']}mm")
