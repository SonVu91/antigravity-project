# Skill mẫu xưởng: Tường xây trổ cửa vòm bán nguyệt
len = params["length_mm"].to_f
h = params["height_mm"].to_f
t = params["thickness_mm"].to_f
dw = params["door_width_mm"].to_f
dh = params["door_height_mm"].to_f
offset = [(len - dw) * 0.5, 100.0].max

grp = geo.wall_with_openings(
  entities,
  start_mm: [0.0, 0.0],
  end_mm: [len, 0.0],
  height_mm: h,
  thickness_mm: t,
  openings: [
    { offset_mm: offset, width_mm: dw, sill_mm: 0.0, height_mm: dh, shape: "arch", arch_segments: 18 }
  ],
  name: "MOC_Tuong_CuaVom"
)

result["group_name"] = grp.name
log("Da dung tuong #{len.round}x#{h.round}mm tro cua vom #{dw.round}x#{dh.round}mm")
