import type {
  AspectRatioOption,
  GeometryLock,
  InputSourceType,
  LensOption,
  MaterialCategory,
  ToolMode,
} from "./types";

export interface StylePreset {
  id: string;
  name: string;
  tagline: string;
  palette: Array<{ name: string; hex: string }>;
  promptSnippet: string;
}

export const STYLE_PRESETS: StylePreset[] = [
  {
    id: "luxury_modern",
    name: "Luxury Hiện đại",
    tagline: "Warm Cream, Champagne Gold, Óc chó mờ, Travertine, LED hắt khe",
    palette: [
      { name: "Warm Cream", hex: "#F2EBE1" },
      { name: "Champagne Gold", hex: "#C5A059" },
      { name: "Dark Walnut", hex: "#3B2B23" },
      { name: "Beige Travertine", hex: "#D6C7B2" },
      { name: "Cognac Leather", hex: "#A6633C" },
    ],
    promptSnippet:
      "Modern Luxury interior design featuring a refined palette of Warm Cream (#F2EBE1), Champagne Gold (#C5A059), Dark Walnut (#3B2B23), Beige Travertine (#D6C7B2), and Cognac Leather (#A6633C); gold-veined Calacatta marble, matte dark walnut veneer, beige fluted wall paneling, brushed champagne PVD stainless steel trims, softly curved millwork cabinetry edges, and multi-layered warm architectural cove LED lighting (3000K)",
  },
  {
    id: "light_luxury",
    name: "Light Luxury",
    tagline: "Sáng thanh lịch, đá trắng vân mây, đồng ánh nhẹ, kính trà",
    palette: [
      { name: "Ivory Mist", hex: "#F7F4EF" },
      { name: "Soft Taupe", hex: "#C8BEB2" },
      { name: "Brushed Brass", hex: "#C9A86A" },
      { name: "Smoked Glass", hex: "#544A43" },
    ],
    promptSnippet:
      "Light Luxury contemporary interior with airy ivory and soft taupe surfaces, bright honed white marble with subtle grey-gold veining, brushed brass slender accents, smoked tea-tinted glass cabinet doors, refined minimalist upholstery, and soft diffused daylight",
  },
  {
    id: "japandi",
    name: "Japandi",
    tagline: "Gỗ sồi tự nhiên, vải linen, tinh giản ấm áp",
    palette: [
      { name: "Oatmeal", hex: "#EFEAE1" },
      { name: "Natural Oak", hex: "#C6A47E" },
      { name: "Warm Clay", hex: "#A48A76" },
      { name: "Charcoal", hex: "#353331" },
    ],
    promptSnippet:
      "Japandi interior blending Japanese calm and Scandinavian craftsmanship, natural light oak timber, textured limewash plaster walls, organic linen fabrics, low-profile joinery with clean shadow gaps, soft natural daylight and serene minimalism",
  },
  {
    id: "modern_minimalist",
    name: "Modern Minimalist",
    tagline: "Mảng khối phẳng sạch, không tay nắm, ánh sáng tuyến tính",
    palette: [
      { name: "Pure Plaster", hex: "#F0EFEA" },
      { name: "Warm Grey", hex: "#9E9B95" },
      { name: "Matte Graphite", hex: "#2E3033" },
    ],
    promptSnippet:
      "Modern Minimalist architectural interior with crisp geometric planes, handleless flush cabinetry, microcement and matte lacquer finishes, recessed linear LED strips, restrained monochromatic warm grey palette, and gallery-grade natural lighting",
  },
  {
    id: "indochine",
    name: "Indochine",
    tagline: "Gỗ tối màu, mây đan, gạch bông tinh tế, phào chỉ thanh",
    palette: [
      { name: "Cream Lime", hex: "#F3ECD8" },
      { name: "Teak Brown", hex: "#4A3222" },
      { name: "Antique Brass", hex: "#B08D57" },
      { name: "Tropical Green", hex: "#355042" },
    ],
    promptSnippet:
      "Refined contemporary Indochine interior combining dark stained timber millwork, woven rattan cane inlays, subtle colonial moldings, warm cream walls, antique brass hardware, tropical accents, and warm atmospheric lighting",
  },
  {
    id: "contemporary",
    name: "Contemporary",
    tagline: "Cân bằng công năng, tương phản gỗ – đá – kim loại hiện đại",
    palette: [
      { name: "Alabaster", hex: "#F4F2EE" },
      { name: "Smoked Oak", hex: "#6B5644" },
      { name: "Slate Stone", hex: "#5A5D62" },
    ],
    promptSnippet:
      "Contemporary residential interior with balanced proportions, crisp joinery in smoked oak and matte laminate, honed limestone surfaces, curated designer lighting fixtures, and photorealistic architectural photography",
  },
  {
    id: "wabi_sabi",
    name: "Wabi-Sabi",
    tagline: "Hiệu ứng vữa xi măng thô mộc, gỗ tự nhiên bo mềm, yên tĩnh",
    palette: [
      { name: "Raw Sand", hex: "#DCD4C6" },
      { name: "Earth Taupe", hex: "#9A8F80" },
      { name: "Weathered Wood", hex: "#6A5A4B" },
    ],
    promptSnippet:
      "Wabi-Sabi organic minimalist interior featuring hand-troweled textured lime plaster walls, raw weathered timber with soft rounded profiles, matte travertine stone, natural ceramic decor, and poetic grazing sunlight",
  },
];

export const TOOL_MODE_OPTIONS: Array<{
  id: ToolMode;
  label: string;
  shortLabel: string;
  description: string;
}> = [
  {
    id: "render_ai",
    label: "Render AI",
    shortLabel: "Render AI",
    description:
      "Biến viewport 3ds Max, Corona thô, phác thảo tay hoặc phòng trống thành phối cảnh chân thực.",
  },
  {
    id: "inpaint_annotate",
    label: "Sửa Vùng Chọn & Ghi Chú",
    shortLabel: "Sửa Vùng Chọn",
    description:
      "Vẽ Mask khoanh vùng hoặc kéo mũi tên + ghi chú trực tiếp trên ảnh để sửa cục bộ.",
  },
  {
    id: "material_swap",
    label: "Đổi Vật Liệu",
    shortLabel: "Đổi Vật Liệu",
    description:
      "Áp mẫu vân gỗ, đá marble, vải hoặc inox PVD lên bề mặt hoặc vùng khoanh chọn.",
  },
  {
    id: "relighting",
    label: "Ánh Sáng & Đặt Đèn",
    shortLabel: "Ánh Sáng",
    description:
      "Chỉnh khung giờ nắng 5:00–23:00 và chấm điểm đặt đèn LED hắt khe, đèn ấm, cửa lấy sáng.",
  },
  {
    id: "multi_angle",
    label: "Đồng Bộ Nhiều Góc",
    shortLabel: "Đồng Bộ Góc",
    description:
      "Ghim 1 ảnh Master Reference để khóa vật liệu, bảng màu và ánh sáng cho các góc viewport khác.",
  },
  {
    id: "floorplan_2d",
    label: "Đổ Màu Floorplan 2D",
    shortLabel: "Floorplan 2D",
    description:
      "Tải bản vẽ mặt bằng AutoCAD 2D để đổ màu vật liệu có bóng đổ hoặc dựng phối cảnh 3D cắt nóc.",
  },
];

export const INPUT_SOURCE_OPTIONS: Array<{
  id: InputSourceType;
  label: string;
  hint: string;
  recommendedLock: GeometryLock;
  promptInstruction: string;
}> = [
  {
    id: "3dsmax_clay",
    label: "3ds Max Viewport / Clay",
    hint: "Khóa cứng hình khối dựng 3D, AI lên vật liệu & ánh sáng",
    recommendedLock: "strict",
    promptInstruction:
      "Input is a 3ds Max architectural viewport / clay white-grey 3D render. Preserve every modeled cabinet volume, ceiling soffit, partition, window opening, and camera perspective with strict accuracy while applying photorealistic PBR materials and Corona-grade global illumination.",
  },
  {
    id: "corona_draft",
    label: "Corona Draft (Enhance khử noise)",
    hint: "Ảnh Corona ít pass còn noise — nâng độ thật vật liệu & ánh sáng",
    recommendedLock: "strict",
    promptInstruction:
      "ENHANCE CORONA DRAFT RENDER MODE: Input is an early low-pass Corona Renderer draft with Monte Carlo noise and flat material reflections. Denoise cleanly, sharpen micro-textures (wood grain pores, honed stone veining, brushed PVD metal reflections, fabric weave), enrich contact shadows and global illumination realism, while strictly preserving the exact layout, furniture design, and color scheme.",
  },
  {
    id: "empty_room",
    label: "Hiện trạng / Phòng trống",
    hint: "Giữ tường, trần, sàn, cửa sổ; AI bố trí nội thất mới",
    recommendedLock: "balanced",
    promptInstruction:
      "Input is a real site photograph of an empty or existing room. Retain the structural shell (walls, columns, beams, ceiling height, windows, door positions, and camera viewpoint) while furnishing and finishing the interior cohesively.",
  },
  {
    id: "hand_sketch",
    label: "Phác thảo tay (Sketch)",
    hint: "Giữ bố cục nét phác thảo, diễn họa thành ảnh thật",
    recommendedLock: "balanced",
    promptInstruction:
      "Input is a hand-drawn interior perspective sketch. Respect the sketched spatial composition, focal cabinetry, and proportions while translating linework into a photorealistic architectural photograph.",
  },
  {
    id: "autocad_2d",
    label: "Mặt bằng AutoCAD 2D",
    hint: "Đổ màu mặt bằng kỹ thuật hoặc dựng phối cảnh 3D cắt nóc",
    recommendedLock: "strict",
    promptInstruction:
      "Input is an AutoCAD 2D architectural floorplan CAD drawing. Strictly respect every wall thickness, doorway swing, cabinetry footprint, and furniture block from the CAD linework.",
  },
];

export const ROOM_TYPES: Array<{ id: string; label: string; en: string }> = [
  { id: "living_room", label: "Phòng khách", en: "living room" },
  { id: "kitchen_dining", label: "Bếp – Ăn", en: "open kitchen and dining area" },
  { id: "bedroom", label: "Phòng ngủ", en: "master bedroom" },
  { id: "bathroom_vanity", label: "WC / Vanity", en: "luxury bathroom and vanity" },
  { id: "office", label: "Văn phòng", en: "executive office" },
  { id: "showroom", label: "Showroom", en: "architectural interior showroom" },
];

export const GEOMETRY_LOCK_OPTIONS: Array<{
  id: GeometryLock;
  label: string;
  hint: string;
}> = [
  {
    id: "strict",
    label: "Strict",
    hint: "Khóa chặt đường nét 3ds Max / AutoCAD",
  },
  {
    id: "balanced",
    label: "Balanced",
    hint: "Giữ bố cục chính, tinh chỉnh chi tiết đẹp hơn",
  },
  {
    id: "creative",
    label: "Creative",
    hint: "Tự do đề xuất concept cho phòng trống / sketch sơ",
  },
];

export const ASPECT_RATIO_OPTIONS: Array<{
  id: AspectRatioOption;
  label: string;
}> = [
  { id: "original", label: "Giữ gốc" },
  { id: "16:9", label: "16:9" },
  { id: "4:3", label: "4:3" },
  { id: "3:4", label: "3:4" },
  { id: "1:1", label: "1:1" },
];

export const LENS_OPTIONS: Array<{
  id: LensOption;
  label: string;
  prompt: string;
}> = [
  {
    id: "24mm",
    label: "24mm Wide",
    prompt: "24mm architectural tilt-shift wide-angle lens with strict vertical correction",
  },
  {
    id: "35mm",
    label: "35mm Natural",
    prompt: "35mm natural architectural interior lens with balanced depth and zero barrel distortion",
  },
  {
    id: "50mm",
    label: "50mm Detail",
    prompt: "50mm detail interior photography lens highlighting joinery craftsmanship and material texture",
  },
];

export interface PromptChip {
  id: string;
  label: string;
  en: string;
}

export const CONSTRUCTION_MATERIAL_CHIPS: PromptChip[] = [
  {
    id: "plywood_wpb",
    label: "Tủ gỗ Plywood 17.5mm / WPB",
    en: "precision custom cabinetry crafted from 17.5mm moisture-resistant plywood and WPB panels with crisp 2mm reveal joints",
  },
  {
    id: "curved_millwork",
    label: "Chi tiết bo cong mềm mại",
    en: "smoothly curved fluted wood cabinet corners and rounded architectural drywall/millwork edges",
  },
  {
    id: "pvd_champagne",
    label: "Nẹp inox PVD Champagne",
    en: "slender brushed champagne-gold PVD stainless steel inlay trims and recessed cabinet handles",
  },
  {
    id: "mitered_stone_40mm",
    label: "Mặt đá ghép 40mm",
    en: "40mm thick mitered stone countertop with continuous bookmatched waterfall edge veining",
  },
  {
    id: "cove_led",
    label: "Đèn LED hắt khe âm tủ",
    en: "concealed 3000K warm architectural LED strip lighting recessed inside cabinet grooves, toe-kicks, and ceiling coves",
  },
  {
    id: "tea_glass_slim",
    label: "Cánh kính trà khung nhôm slim",
    en: "ultra-slim matte bronze aluminum-framed cabinet doors with smoked tea-tinted tempered glass and warm interior shelf illumination",
  },
  {
    id: "matte_walnut",
    label: "Gỗ óc chó bóng mờ",
    en: "natural matte dark American walnut wood veneer with fine open-pore grain",
  },
  {
    id: "calacatta_gold",
    label: "Đá Calacatta Gold",
    en: "honed Calacatta Gold Italian marble slab with dramatic warm amber and soft grey veining",
  },
  {
    id: "travertine",
    label: "Đá Travertine",
    en: "natural beige matte Roman Travertine stone cladding with subtle horizontal linear pores",
  },
  {
    id: "cognac_leather",
    label: "Da Cognac",
    en: "supple full-grain Cognac brown leather upholstery with refined saddle stitching",
  },
];

export const LIGHTING_CHIPS: PromptChip[] = [
  {
    id: "natural_daylight",
    label: "Tự nhiên ban ngày",
    en: "bright soft natural daylight streaming through sheer curtains with balanced interior bounce light",
  },
  {
    id: "golden_afternoon",
    label: "Nắng xiên chiều",
    en: "warm golden-hour diagonal afternoon sunlight casting long soft architectural shadows across floor and wall paneling",
  },
  {
    id: "cozy_evening",
    label: "Ấm cúng buổi tối",
    en: "intimate evening ambiance with layered 3000K warm indirect lighting, soft pendant glow, and deep twilight outside windows",
  },
  {
    id: "architectural_led",
    label: "Đèn LED hắt khe kiến trúc",
    en: "crisp architectural recessed cove LED lighting and spotlight wall grazing emphasizing wood flutes and stone texture",
  },
];

export const MATERIAL_CATEGORIES: Array<{ id: MaterialCategory; label: string }> = [
  { id: "wood", label: "Gỗ / Plywood" },
  { id: "stone", label: "Đá Marble / Granite" },
  { id: "metal", label: "Inox PVD / Kim loại" },
  { id: "fabric", label: "Vải / Da" },
  { id: "glass", label: "Kính / Gương" },
  { id: "other", label: "Khác" },
];

export const DEFAULT_ARCHITECTURAL_NEGATIVE_PROMPT =
  "tilted vertical lines, fisheye distortion, warped walls or ceilings, floating light fixtures, impossible joinery seams, unrealistic glossy plastic wood texture, cluttered random artifacts, watermark, low-resolution blur, cartoon or CGI plastic look";

export const DEFAULT_EXCHANGE_RATE = 25500;
export const DEFAULT_IMAGE_MODEL = "gemini-nano-banana-3";
export const PRO_IMAGE_MODEL = "gemini-3-pro-image-preview";
export const DEFAULT_VISION_MODEL = "gemini-2.5-flash";
