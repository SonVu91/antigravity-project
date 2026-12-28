# Skill mẫu xưởng: Trần thạch cao giật cấp bo góc + khe LED hắt sáng
rw = params["room_w_mm"].to_f
rd = params["room_d_mm"].to_f
cz = params["ceiling_z_mm"].to_f
drop = params["drop_mm"].to_f
bw = params["border_width_mm"].to_f
r = params["radius_mm"].to_f
include_led = params["include_led"] == true

boundary = [[0.0, 0.0], [rw, 0.0], [rw, rd], [0.0, rd]]
grp = geo.ceiling_tray(
  entities,
  boundary_2d_mm: boundary,
  ceiling_z_mm: cz,
  drop_mm: drop,
  border_width_mm: bw,
  radii_mm: r,
  include_led: include_led,
  name: "MOC_TranGiatCap_BoGoc"
)

result["group_name"] = grp.name
log("Da dung tran giat cap #{rw.round}x#{rd.round}mm (cao #{cz.round}mm, R=#{r.round}mm)")
