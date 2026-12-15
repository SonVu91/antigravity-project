import { saveMediaRecord, saveProjectToDb } from '../db/database';
import type { MediaRecord, PageImageSlot, PortfolioPage, PortfolioProject, ProjectSettings } from '../types/portfolio';
import { applyBrandDefaultsToSettings } from './brandDefaults';
import { formatTodayDate } from './dateUtils';

function escapeXml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function svgToBlob(svg: string): Blob {
  return new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
}

function createArchitecturalRenderSvg(options: {
  title: string;
  subtitle: string;
  wallTop: string;
  wallBottom: string;
  accent: string;
  floor: string;
  variant: 'living' | 'kitchen' | 'master' | 'detail';
}): string {
  const { title, subtitle, wallTop, wallBottom, accent, floor, variant } = options;

  const decor =
    variant === 'living'
      ? `
        <rect x="260" y="170" width="520" height="310" rx="6" fill="#2A2623" stroke="${accent}" stroke-width="3" opacity="0.9"/>
        <rect x="290" y="200" width="460" height="250" fill="url(#winGrad)"/>
        <rect x="860" y="210" width="420" height="230" rx="4" fill="#181615" stroke="${accent}" stroke-width="2"/>
        <rect x="885" y="235" width="370" height="180" fill="#221F1D"/>
        <rect x="300" y="545" width="760" height="175" rx="22" fill="#D9CEC2"/>
        <rect x="330" y="505" width="700" height="80" rx="18" fill="#E7DDD2"/>
        <rect x="460" y="750" width="440" height="72" rx="12" fill="#3A2F28" stroke="${accent}" stroke-width="2"/>
        <ellipse cx="680" cy="835" rx="420" ry="38" fill="#000" opacity="0.18"/>
        <circle cx="1170" cy="495" r="46" fill="${accent}" opacity="0.22"/>
        <line x1="1170" y1="495" x2="1170" y2="750" stroke="${accent}" stroke-width="5"/>
      `
      : variant === 'kitchen'
        ? `
          <rect x="180" y="190" width="1240" height="440" rx="6" fill="#2A2521"/>
          <rect x="210" y="220" width="280" height="390" fill="#3C322A" stroke="${accent}" stroke-width="1.5"/>
          <rect x="520" y="220" width="560" height="170" fill="#463B32" stroke="${accent}" stroke-width="1.5"/>
          <rect x="520" y="405" width="560" height="110" fill="#F2ECE4" opacity="0.92"/>
          <rect x="1110" y="220" width="280" height="390" fill="#3C322A" stroke="${accent}" stroke-width="1.5"/>
          <rect x="330" y="580" width="940" height="190" rx="8" fill="#EDE6DD"/>
          <rect x="330" y="580" width="940" height="28" rx="4" fill="${accent}"/>
          <circle cx="580" cy="145" r="24" fill="${accent}" opacity="0.85"/>
          <circle cx="800" cy="145" r="24" fill="${accent}" opacity="0.85"/>
          <circle cx="1020" cy="145" r="24" fill="${accent}" opacity="0.85"/>
          <line x1="580" y1="0" x2="580" y2="121" stroke="${accent}" stroke-width="3"/>
          <line x1="800" y1="0" x2="800" y2="121" stroke="${accent}" stroke-width="3"/>
          <line x1="1020" y1="0" x2="1020" y2="121" stroke="${accent}" stroke-width="3"/>
        `
        : variant === 'master'
          ? `
            <rect x="260" y="180" width="1080" height="430" rx="8" fill="#24201E" stroke="${accent}" stroke-width="2"/>
            <line x1="460" y1="180" x2="460" y2="610" stroke="${accent}" stroke-width="1.5" opacity="0.4"/>
            <line x1="1140" y1="180" x2="1140" y2="610" stroke="${accent}" stroke-width="1.5" opacity="0.4"/>
            <rect x="420" y="420" width="760" height="210" rx="18" fill="#D5C8BA"/>
            <rect x="460" y="450" width="320" height="95" rx="14" fill="#F4EFE9"/>
            <rect x="820" y="450" width="320" height="95" rx="14" fill="#F4EFE9"/>
            <rect x="380" y="565" width="840" height="245" rx="22" fill="#EAE2D8"/>
            <rect x="380" y="695" width="840" height="115" rx="16" fill="${accent}" opacity="0.88"/>
            <rect x="220" y="580" width="120" height="140" rx="8" fill="#3B312A"/>
            <rect x="1260" y="580" width="120" height="140" rx="8" fill="#3B312A"/>
            <circle cx="280" cy="520" r="34" fill="#F7E4C3" opacity="0.75"/>
            <circle cx="1320" cy="520" r="34" fill="#F7E4C3" opacity="0.75"/>
          `
          : `
            <rect x="190" y="170" width="480" height="620" rx="8" fill="#3C3129" stroke="${accent}" stroke-width="2"/>
            <rect x="720" y="170" width="690" height="290" rx="8" fill="#EAE3DA"/>
            <rect x="720" y="500" width="330" height="290" rx="8" fill="#2A2522" stroke="${accent}" stroke-width="2"/>
            <rect x="1080" y="500" width="330" height="290" rx="8" fill="${accent}" opacity="0.82"/>
            <circle cx="430" cy="480" r="130" fill="${accent}" opacity="0.22"/>
            <circle cx="1065" cy="315" r="76" fill="#C2A890" opacity="0.35"/>
          `;

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" width="1600" height="1000">
    <defs>
      <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${wallTop}"/>
        <stop offset="68%" stop-color="${wallBottom}"/>
        <stop offset="100%" stop-color="${floor}"/>
      </linearGradient>
      <linearGradient id="winGrad" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#F7E8D0" stop-opacity="0.85"/>
        <stop offset="100%" stop-color="#9A836B" stop-opacity="0.55"/>
      </linearGradient>
      <radialGradient id="glow" cx="50%" cy="28%" r="60%">
        <stop offset="0%" stop-color="#FFF4DF" stop-opacity="0.22"/>
        <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <rect width="1600" height="1000" fill="url(#bg)"/>
    <rect y="680" width="1600" height="320" fill="${floor}"/>
    <line x1="0" y1="680" x2="1600" y2="680" stroke="${accent}" stroke-width="2" opacity="0.45"/>
    <rect width="1600" height="1000" fill="url(#glow)"/>
    ${decor}
    <rect x="64" y="882" width="540" height="66" rx="6" fill="#121212" fill-opacity="0.58"/>
    <text x="90" y="914" font-family="sans-serif" font-size="22" font-weight="700" letter-spacing="3" fill="#FFFFFF">${escapeXml(title)}</text>
    <text x="90" y="938" font-family="sans-serif" font-size="14" letter-spacing="1.5" fill="${accent}">${escapeXml(subtitle)}</text>
  </svg>`;
}

function createFloorPlanSvg(floorTitle: string, rooms: Array<{ x: number; y: number; w: number; h: number; label: string }>): string {
  const roomRects = rooms
    .map(
      (r) => `
      <rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="#FBF9F6" stroke="#2D2926" stroke-width="5"/>
      <text x="${r.x + r.w / 2}" y="${r.y + r.h / 2}" text-anchor="middle" dominant-baseline="middle" font-family="sans-serif" font-size="18" font-weight="600" fill="#524A43" letter-spacing="1">${escapeXml(r.label)}</text>
    `,
    )
    .join('');

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 560" width="800" height="560">
    <rect width="800" height="560" fill="#FFFFFF"/>
    <g opacity="0.16" stroke="#9A8F84" stroke-width="1">
      <line x1="40" y1="60" x2="760" y2="60"/>
      <line x1="40" y1="500" x2="760" y2="500"/>
      <line x1="40" y1="60" x2="40" y2="500"/>
      <line x1="760" y1="60" x2="760" y2="500"/>
    </g>
    ${roomRects}
    <text x="400" y="532" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="700" letter-spacing="3" fill="#2D2926">${escapeXml(floorTitle)}</text>
  </svg>`;
}

function makeSlot(imageId?: string, caption?: string): PageImageSlot {
  return {
    id: crypto.randomUUID(),
    imageId,
    fitMode: 'contain',
    zoom: 1,
    offsetX: 0,
    offsetY: 0,
    caption,
  };
}

export async function createStarterDemoProject(): Promise<PortfolioProject> {
  const projectId = crypto.randomUUID();
  const now = Date.now();

  const mediaDefs: Array<{ key: string; fileName: string; svg: string; width: number; height: number }> = [
    {
      key: 'living1',
      fileName: 'demo-living-01.svg',
      width: 1600,
      height: 1000,
      svg: createArchitecturalRenderSvg({
        title: 'PHỐI CẢNH PHÒNG KHÁCH - GÓC 01',
        subtitle: 'DEMO RENDER 3D • GỖ ÓC CHÓ & ĐÁ TỰ NHIÊN',
        wallTop: '#292421',
        wallBottom: '#3B342E',
        accent: '#C2A890',
        floor: '#4E4237',
        variant: 'living',
      }),
    },
    {
      key: 'kitchen1',
      fileName: 'demo-kitchen-01.svg',
      width: 1600,
      height: 1000,
      svg: createArchitecturalRenderSvg({
        title: 'PHỐI CẢNH BẾP & BÀN ĂN - GÓC 02',
        subtitle: 'DEMO RENDER 3D • ĐẢO BẾP ĐÁ CALACATTA',
        wallTop: '#24201D',
        wallBottom: '#342D28',
        accent: '#D4B79C',
        floor: '#52463B',
        variant: 'kitchen',
      }),
    },
    {
      key: 'master1',
      fileName: 'demo-master-01.svg',
      width: 1600,
      height: 1000,
      svg: createArchitecturalRenderSvg({
        title: 'PHÒNG NGỦ MASTER - GÓC CHÍNH',
        subtitle: 'DEMO RENDER 3D • VÁCH ĐẦU GIƯỜNG NỈ & VENEER',
        wallTop: '#1F1C1A',
        wallBottom: '#312A25',
        accent: '#C2A890',
        floor: '#493D33',
        variant: 'master',
      }),
    },
    {
      key: 'detail1',
      fileName: 'demo-detail-01.svg',
      width: 1600,
      height: 1000,
      svg: createArchitecturalRenderSvg({
        title: 'CHI TIẾT VẬT LIỆU & DECOR',
        subtitle: 'DEMO RENDER 3D • MOODBOARD VẬT LIỆU HOÀN THIỆN',
        wallTop: '#23201E',
        wallBottom: '#2F2A26',
        accent: '#C8AE95',
        floor: '#3D342D',
        variant: 'detail',
      }),
    },
    {
      key: 'fp1',
      fileName: 'demo-floorplan-t1.svg',
      width: 800,
      height: 560,
      svg: createFloorPlanSvg('MẶT BẰNG TẦNG 1 - KHÁCH & BẾP', [
        { x: 70, y: 80, w: 360, h: 390, label: 'PHÒNG KHÁCH' },
        { x: 430, y: 80, w: 300, h: 240, label: 'BẾP - ĂN' },
        { x: 430, y: 320, w: 170, h: 150, label: 'SẢNH THANG' },
        { x: 600, y: 320, w: 130, h: 150, label: 'WC 1' },
      ]),
    },
    {
      key: 'fp2',
      fileName: 'demo-floorplan-t2.svg',
      width: 800,
      height: 560,
      svg: createFloorPlanSvg('MẶT BẰNG TẦNG 2 - PHÒNG NGỦ', [
        { x: 70, y: 80, w: 400, h: 390, label: 'PHÒNG NGỦ MASTER' },
        { x: 470, y: 80, w: 260, h: 210, label: 'THAY ĐỒ' },
        { x: 470, y: 290, w: 260, h: 180, label: 'WC MASTER' },
      ]),
    },
  ];

  const ids: Record<string, string> = {};
  for (const def of mediaDefs) {
    const id = crypto.randomUUID();
    ids[def.key] = id;
    const blob = svgToBlob(def.svg);
    const record: MediaRecord = {
      id,
      projectId,
      blob,
      thumbBlob: blob,
      width: def.width,
      height: def.height,
      mimeType: 'image/svg+xml',
      fileName: def.fileName,
      createdAt: now,
    };
    await saveMediaRecord(record);
  }

  const fp1Id = crypto.randomUUID();
  const fp2Id = crypto.randomUUID();

  const pages: PortfolioPage[] = [
    {
      id: crypto.randomUUID(),
      order: 0,
      type: 'cover',
      layoutId: 'cover-1',
      roomName: '',
      subTitle: 'PHƯƠNG ÁN PHỐI CẢNH 3D NỘI THẤT',
      images: [makeSlot(ids.living1)],
      paddingMode: 'bleed',
    },
    {
      id: crypto.randomUUID(),
      order: 1,
      type: 'divider',
      layoutId: 'divider-1',
      roomName: 'PHÒNG KHÁCH - BẾP',
      subTitle: 'TẦNG 1 • KHÔNG GIAN SINH HOẠT CHUNG',
      floorPlanId: fp1Id,
      images: [makeSlot(), makeSlot(), makeSlot()],
      paddingMode: 'bleed',
    },
    {
      id: crypto.randomUUID(),
      order: 2,
      type: 'content',
      layoutId: 'content-1',
      roomName: 'PHÒNG KHÁCH - BẾP',
      materialNotes: 'Gỗ óc chó tự nhiên phủ dầu lau mờ, đá Vicostone Calacatta, sofa da bò Ý màu kem ấm.',
      materialSwatches: [
        { hex: '#2A2521', label: 'Gỗ óc chó' },
        { hex: '#4E4237', label: 'Gỗ trầm' },
        { hex: '#C2A890', label: 'Gỗ sồi tự nhiên' },
        { hex: '#E7DDD2', label: 'Kem sáng' },
      ],
      images: [makeSlot(ids.living1, 'Góc nhìn chính từ cửa ra vào')],
      cameraPin: { x: 26, y: 74, angle: 315, visible: true },
      paddingMode: 'bleed',
    },
    {
      id: crypto.randomUUID(),
      order: 3,
      type: 'content',
      layoutId: 'content-3',
      roomName: 'PHÒNG KHÁCH - BẾP',
      materialNotes: 'Hệ tủ bếp Acrylic kết hợp Veneer óc chó, mặt đảo đá thạch anh chống ố.',
      images: [
        makeSlot(ids.kitchen1, 'Khu vực bếp & đảo bếp'),
        makeSlot(ids.detail1, 'Chi tiết vật liệu hoàn thiện'),
      ],
      cameraPin: { x: 64, y: 42, angle: 165, visible: true },
      paddingMode: 'framed',
      splitOrientation: 'horizontal',
      splitRatio: '65-35',
    },
    {
      id: crypto.randomUUID(),
      order: 4,
      type: 'divider',
      layoutId: 'divider-3',
      roomName: 'PHÒNG NGỦ MASTER',
      subTitle: 'TẦNG 2 • KHÔNG GIAN NGHỈ NGƠI RIÊNG TƯ',
      floorPlanId: fp2Id,
      images: [makeSlot(), makeSlot(), makeSlot()],
      paddingMode: 'bleed',
    },
    {
      id: crypto.randomUUID(),
      order: 5,
      type: 'content',
      layoutId: 'content-2',
      roomName: 'PHÒNG NGỦ MASTER',
      materialNotes: 'Vách đầu giường bọc nỉ Bỉ kết hợp nẹp đồng xước mờ, sàn gỗ kỹ thuật xương cá.',
      images: [makeSlot(ids.master1, 'Toàn cảnh phòng ngủ Master')],
      cameraPin: { x: 34, y: 72, angle: 330, visible: true },
      paddingMode: 'bleed',
    },
    {
      id: crypto.randomUUID(),
      order: 6,
      type: 'content',
      layoutId: 'content-4',
      roomName: 'PHÒNG NGỦ MASTER',
      materialNotes: 'Ánh sáng gián tiếp 3000K tạo chiều sâu thư giãn.',
      images: [
        makeSlot(ids.master1, 'Phối cảnh chính'),
        makeSlot(ids.detail1, 'Chi tiết vật liệu'),
        makeSlot(ids.living1, 'Liên kết ánh sáng'),
      ],
      cameraPin: { x: 42, y: 45, angle: 210, visible: true },
      paddingMode: 'framed',
    },
  ];

  const baseDemoSettings: ProjectSettings = {
    projectName: 'HỒ SƠ THIẾT KẾ\nNỘI THẤT',
    coverTitleFontSize: 60,
    investorName: 'Mr. A',
    address: 'THANH HÓA',
    scope: 'THIẾT KẾ NỘI THẤT',
    documentDate: formatTodayDate(),
    documentDateAuto: true,
    documentCode: 'HS-01',
    studioName: '3S DECOR',
    logoScale: 1,
    showStudioNameWithLogo: true,
    floorPlans: [
      { id: fp1Id, name: 'Tầng 1', imageId: ids.fp1 },
      { id: fp2Id, name: 'Tầng 2', imageId: ids.fp2 },
    ],
    showFloorPlanBox: true,
    labelLanguage: 'vi',
    theme: 'x-luxury',
    fontPairing: 'sans-modern',
    showPageNumbers: true,
  };

  const settings = await applyBrandDefaultsToSettings(projectId, baseDemoSettings);

  const project: PortfolioProject = {
    id: projectId,
    name: 'Hồ sơ Mẫu — 3S DECOR',
    schemaVersion: 3,
    createdAt: now,
    updatedAt: now,
    settings,
    pages,
  };

  await saveProjectToDb(project);
  return project;
}

export async function createBlankProject(name = 'Dự án mới'): Promise<PortfolioProject> {
  const projectId = crypto.randomUUID();
  const now = Date.now();

  const baseBlankSettings: ProjectSettings = {
    projectName: 'HỒ SƠ THIẾT KẾ\nNỘI THẤT',
    coverTitleFontSize: 60,
    investorName: 'Mr. A',
    address: 'THANH HÓA',
    scope: 'THIẾT KẾ NỘI THẤT',
    documentDate: formatTodayDate(),
    documentDateAuto: true,
    documentCode: 'HS-01',
    studioName: '3S DECOR',
    logoScale: 1,
    showStudioNameWithLogo: true,
    floorPlans: [],
    showFloorPlanBox: true,
    labelLanguage: 'vi',
    theme: 'x-luxury',
    fontPairing: 'sans-modern',
    showPageNumbers: true,
  };

  const settings = await applyBrandDefaultsToSettings(projectId, baseBlankSettings);

  const project: PortfolioProject = {
    id: projectId,
    name,
    schemaVersion: 3,
    createdAt: now,
    updatedAt: now,
    settings,
    pages: [
      {
        id: crypto.randomUUID(),
        order: 0,
        type: 'cover',
        layoutId: 'cover-1',
        roomName: '',
        subTitle: 'PHƯƠNG ÁN PHỐI CẢNH 3D NỘI THẤT',
        images: [makeSlot()],
        paddingMode: 'bleed',
      },
      {
        id: crypto.randomUUID(),
        order: 1,
        type: 'divider',
        layoutId: 'divider-1',
        roomName: 'PHÒNG KHÁCH - BẾP',
        images: [makeSlot(), makeSlot(), makeSlot()],
        paddingMode: 'bleed',
      },
      {
        id: crypto.randomUUID(),
        order: 2,
        type: 'content',
        layoutId: 'content-1',
        roomName: 'PHÒNG KHÁCH - BẾP',
        images: [makeSlot()],
        cameraPin: { x: 50, y: 50, angle: 0, visible: true },
        paddingMode: 'bleed',
      },
    ],
  };

  await saveProjectToDb(project);
  return project;
}
