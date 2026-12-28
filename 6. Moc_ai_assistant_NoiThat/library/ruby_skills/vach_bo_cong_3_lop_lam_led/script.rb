# Skill mẫu xưởng: Vách bo cong 3 lớp giật cấp + khe LED + rải lam gỗ bám cung cong
w = params["width_mm"].to_f
h = params["height_mm"].to_f
d = params["depth_mm"].to_f
r = params["radius_mm"].to_f
include_slats = params["include_slats"] == true
include_led = params["include_led"] == true

wing = w * 0.22
path_2d = [
  [0.0, 0.0],
  [wing, 0.0],
  [wing, d],
  [w - wing, d],
  [w - wing, 0.0],
  [w, 0.0]
]
radii = [0.0, r, r, r, r, 0.0]

layers = [
  {
    name: "Lop_01_Nen_Sau",
    offset_mm: 0.0,
    thickness_mm: 18.0,
    z_bottom_mm: 0.0,
    height_mm: h,
    material: "Vach Op Nen",
    rgb: [236, 232, 224]
  },
  {
    name: "Lop_02_Giat_Cap_Giua",
    offset_mm: 24.0,
    thickness_mm: 20.0,
    z_bottom_mm: 0.0,
    height_mm: h - 40.0,
    trim_start_mm: 220.0,
    trim_end_mm: 220.0,
    material: "Vach Op Da Van May",
    rgb: [244, 242, 238],
    led_groove: include_led ? { side: "back", width_mm: 12.0, height_mm: 12.0 } : nil
  },
  {
    name: "Lop_03_Noi_Diem_Nhan",
    offset_mm: 52.0,
    thickness_mm: 18.0,
    z_bottom_mm: 120.0,
    height_mm: h - 240.0,
    trim_start_mm: wing + 180.0,
    trim_end_mm: wing + 180.0,
    material: "Go Oc Cho Trang Tri",
    rgb: [138, 96, 66],
    led_groove: include_led ? { side: "back", width_mm: 12.0, height_mm: 12.0 } : nil
  }
]

wall_grp = geo.curved_wall_layers(
  entities,
  path_2d_mm: path_2d,
  layers: layers,
  radii_mm: radii,
  segments_per_arc: 16,
  name: "MOC_VachBoCong_3Lop"
)

if include_slats
  geo.slat_array_along_curve(
    wall_grp.entities,
    path_2d_mm: path_2d,
    radii_mm: radii,
    offset_mm: 18.0,
    slat_w_mm: 32.0,
    slat_d_mm: 20.0,
    spacing_mm: 18.0,
    height_mm: h,
    slat_profile: "half_round",
    start_offset_mm: 30.0,
    end_offset_mm: 30.0,
    name: "Lam_Go_Bam_Cong"
  )
end

result["group_name"] = wall_grp.name
log("Da dung vach bo cong 3 lop #{w.round}x#{h.round}mm (R=#{r.round}mm)")
