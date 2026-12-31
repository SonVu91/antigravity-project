"""Mine quantitative BrandStandards, master_blocks.dxf, and brand_specs/*.md from project dumps."""

from __future__ import annotations

import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf.addons import Importer

from core.dxf_ingestor import ingest_project_dxf
from core.schemas import BlockSpec, BrandOverrides, BrandStandards


def _norm(text: str) -> str:
    s = unicodedata.normalize("NFD", text.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s.replace("đ", "d")).strip()


def _pick_dominant_layer(
    layer_totals: Counter[str], keywords: Tuple[str, ...], fallback: str
) -> str:
    candidates = [
        (name, cnt)
        for name, cnt in layer_totals.items()
        if any(kw in _norm(name) for kw in keywords)
    ]
    if not candidates:
        return fallback
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[0][0]


def _export_master_blocks(
    raw_dxf_paths: List[Path],
    target_block_names: List[str],
    output_dxf_path: Path,
) -> List[str]:
    """Extract canonical block definitions into a single clean master_blocks.dxf."""
    output_dxf_path.parent.mkdir(parents=True, exist_ok=True)
    target_doc = ezdxf.new("R2018")
    target_doc.header["$INSUNITS"] = 4  # mm

    remaining = set(target_block_names)
    exported: List[str] = []

    for src_path in raw_dxf_paths:
        if not remaining:
            break
        src_doc = ezdxf.readfile(str(src_path))
        found_here = [bn for bn in list(remaining) if bn in src_doc.blocks]
        if not found_here:
            continue

        importer = Importer(src_doc, target_doc)
        for bn in found_here:
            try:
                importer.import_block(bn)
                exported.append(bn)
                remaining.discard(bn)
            except Exception:
                pass
        importer.finalize()

    target_doc.saveas(str(output_dxf_path))
    return sorted(exported)


def _write_brand_specs_markdown(
    specs_dir: Path,
    standards: BrandStandards,
    kitchen_mode_counts: Dict[str, int],
    exported_blocks: List[str],
) -> None:
    """Generate the 5 Markdown brand spec documents + README.md."""
    specs_dir.mkdir(parents=True, exist_ok=True)

    # README.md
    readme = (
        f"# Bộ Quy Chuẩn Thiết Kế — {standards.brand_name}\n\n"
        f"- **Mã thương hiệu gốc (`brand_id`):** `{standards.brand_id}`\n"
        f"- **Số công trình đã phân tích:** `{standards.source_project_count}`\n"
        f"- **Đơn vị chuẩn:** `{standards.unit}`\n"
        f"- **Kiểu Bếp–Quầy phát hiện trong kho mẫu:** "
        f"`SPLIT_COUNTER_KITCHEN` = {kitchen_mode_counts.get('SPLIT_COUNTER_KITCHEN', 0)} dự án, "
        f"`COMBINED_KITCHEN_COUNTER` = {kitchen_mode_counts.get('COMBINED_KITCHEN_COUNTER', 0)} dự án\n"
        f"- **Số Block chuẩn đã trích xuất vào `blocks/master_blocks.dxf`:** `{len(exported_blocks)}`\n\n"
        "## Danh mục tài liệu\n"
        "1. [01_mat_bang_cong_nang.md](01_mat_bang_cong_nang.md) — Bảng Block nội thất, Layer chuẩn & Công thái học\n"
        "2. [02_quay_pho_va_bep.md](02_quay_pho_va_bep.md) — Quy chuẩn 2 mô hình Bếp–Quầy (Tách 2 khu & Gộp 1 khu chung)\n"
        "3. [03_dien_nuoc_mep.md](03_dien_nuoc_mep.md) — Tiêu chuẩn Điện 3 pha, ổ cắm, cấp thoát nước & bẫy mỡ\n"
        "4. [04_tran_den_hvac.md](04_tran_den_hvac.md) — Tiêu chuẩn Đèn thả bàn ăn, downlight, quạt & hút mùi\n"
        "5. [05_ghi_chu_ky_thuat.md](05_ghi_chu_ky_thuat.md) — Thư viện ghi chú kỹ thuật lặp lại nhiều nhất\n"
    )
    (specs_dir / "README.md").write_text(readme, encoding="utf-8")

    # 01_mat_bang_cong_nang.md
    rows = []
    for role, b in sorted(standards.blocks_catalog.items()):
        rows.append(
            f"| `{role}` | `{b.block_name}` | {b.w_mm:.0f} × {b.d_mm:.0f} | {b.seats} | {b.occurrences} | `{b.layer_hint}` |"
        )
    block_table = "\n".join(rows) if rows else "| *(chưa có)* | | | | | |"
    layer_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in standards.layers.items())
    doc01 = (
        f"# 01. Mặt Bằng Công Năng & Thư Viện Block — {standards.brand_name}\n\n"
        "## 1. Bảng Layer Chuẩn\n"
        "| Vai trò | Tên Layer thực tế |\n|---|---|\n"
        f"{layer_rows}\n\n"
        "## 2. Danh Mục Block Chuẩn (trích từ 23 công trình)\n"
        "| Vai trò | Tên Block chuẩn | Kích thước W×D (mm) | Số ghế | Tần suất | Layer |\n"
        "|---|---|---:|---:|---:|---|\n"
        f"{block_table}\n\n"
        "## 3. Thông Số Công Thái Học (Ergonomics)\n"
        f"- Lối đi chính tối thiểu: `{standards.ergonomics.main_aisle_min_mm:.0f} mm` "
        f"(khuyến nghị `{standards.ergonomics.main_aisle_preferred_mm:.0f} mm`)\n"
        f"- Khoảng kéo ghế: `{standards.ergonomics.chair_pullback_mm:.0f} mm`\n"
        f"- Khoảng cách lưng ghế đối lưng: `{standards.ergonomics.table_to_table_back_to_back_mm:.0f} mm`\n"
        f"- Lối thao tác nhân viên trong quầy: `{standards.ergonomics.counter_staff_aisle_min_mm:.0f} mm`\n"
    )
    (specs_dir / "01_mat_bang_cong_nang.md").write_text(doc01, encoding="utf-8")

    # 02_quay_pho_va_bep.md
    sp = standards.kitchen_counter_presets["SPLIT_COUNTER_KITCHEN"]
    cb = standards.kitchen_counter_presets["COMBINED_KITCHEN_COUNTER"]
    doc02 = (
        f"# 02. Quy Chuẩn Bếp & Quầy Phở — {standards.brand_name}\n\n"
        "Hệ thống hỗ trợ 2 mô hình bố cục Bếp–Quầy:\n\n"
        "## Mô hình 1: `SPLIT_COUNTER_KITCHEN` (Tách làm 2 khu)\n"
        f"- **Quầy phở & thu ngân (mặt tiền):** `{sp.counter_w_mm:.0f} × {sp.counter_d_mm:.0f} mm`\n"
        f"- **Bếp phụ / sơ chế / rửa bát (tách phía sau):** tối thiểu `{sp.back_kitchen_min_w_mm:.0f} × {sp.back_kitchen_min_d_mm:.0f} mm`\n"
        f"- **Hành lang thao tác nhân viên:** `≥ {sp.staff_aisle_min_mm:.0f} mm`\n\n"
        "## Mô hình 2: `COMBINED_KITCHEN_COUNTER` (Gộp làm 1 khu Bếp–Quầy chung)\n"
        f"- **Cụm Bếp–Quầy liên hoàn duy nhất:** `{cb.counter_w_mm:.0f} × {cb.counter_d_mm:.0f} mm`\n"
        f"- **Hành lang thao tác bên trong:** `≥ {cb.staff_aisle_min_mm:.0f} mm`\n"
        "- Phù hợp quán gọn nhân sự (1–2 người vận hành bếp) hoặc mặt bằng cần tối ưu không gian ăn uống liền mạch.\n"
    )
    (specs_dir / "02_quay_pho_va_bep.md").write_text(doc02, encoding="utf-8")

    # 03_dien_nuoc_mep.md
    mep = standards.mep_rules
    doc03 = (
        f"# 03. Tiêu Chuẩn Điện – Nước (MEP) — {standards.brand_name}\n\n"
        f"- **Nguồn cụm nồi phở điện:** `{mep.pho_pot_power}` — quy cách `{mep.pho_pot_cable_spec}` (cao độ `{mep.pho_pot_elevation_z_mm:.0f} mm`)\n"
        f"- **Ổ cắm thiết bị (thu ngân, tủ mát, quạt):** cao độ chuẩn `{mep.outlet_elevation_z_mm:.0f} mm`\n"
        f"- **Hố ga tách mỡ (Grease Trap):** `{'Bắt buộc' if mep.grease_trap_required else 'Tùy chọn'}` tại tuyến thoát quầy phở & khu rửa bát\n"
    )
    (specs_dir / "03_dien_nuoc_mep.md").write_text(doc03, encoding="utf-8")

    # 04_tran_den_hvac.md
    doc04 = (
        f"# 04. Tiêu Chuẩn Trần – Đèn – Quạt & Hút Mùi — {standards.brand_name}\n\n"
        f"- **Đèn thả bàn ăn:** `{'Rải đúng tâm từng bàn ăn' if mep.lighting_pendant_over_table_center else 'Theo lưới chung'}`\n"
        f"- **Lưới đèn Downlight (lối đi, bếp, WC):** bước lưới chuẩn `{mep.downlight_grid_spacing_mm:.0f} mm`\n"
        "- **Hệ thống hút mùi:** Tự động vẽ khung chụp hút mùi theo cụm nồi phở và tuyến ống thoát gợi ý (1 tuyến gọn cho `COMBINED`, 2 nhánh cho `SPLIT`).\n"
    )
    (specs_dir / "04_tran_den_hvac.md").write_text(doc04, encoding="utf-8")

    # 05_ghi_chu_ky_thuat.md
    notes_md = "\n".join(f"- {n}" for n in standards.standard_notes) or "- *(Chưa có ghi chú lặp lại ≥ 3 dự án)*"
    doc05 = (
        f"# 05. Thư Viện Ghi Chú Kỹ Thuật Chuẩn — {standards.brand_name}\n\n"
        "Tổng hợp các ghi chú / tiêu đề xuất hiện lặp lại từ `≥ 3` công trình thực tế (đã giải mã sạch Unicode):\n\n"
        f"{notes_md}\n"
    )
    (specs_dir / "05_ghi_chu_ky_thuat.md").write_text(doc05, encoding="utf-8")


def mine_brand_standards(
    brand_dir: Path,
    brand_id: str = "pho_ly_quoc_su",
    brand_name: str = "Phở Lý Quốc Sư",
    file_prefix: str = "PLQS",
) -> Tuple[BrandStandards, List[str]]:
    """Run full Stage 1 extraction & mining over all raw_dxf/*.dxf in `brand_dir`."""
    brand_dir = Path(brand_dir).resolve()
    raw_dir = brand_dir / "raw_dxf"
    extracted_dir = brand_dir / "extracted"
    blocks_dir = brand_dir / "blocks"
    specs_dir = brand_dir / "brand_specs"
    extracted_dir.mkdir(parents=True, exist_ok=True)

    dxf_files = sorted(raw_dir.glob("*.dxf"))
    if not dxf_files:
        raise FileNotFoundError(f"No project DXF files found in {raw_dir}")

    layer_totals: Counter[str] = Counter()
    role_block_counts: Dict[str, Counter[str]] = defaultdict(Counter)
    role_block_dims: Dict[Tuple[str, str], List[Tuple[float, float]]] = defaultdict(list)
    role_block_layers: Dict[Tuple[str, str], Counter[str]] = defaultdict(Counter)
    note_project_presence: Counter[str] = Counter()
    note_canonical_text: Dict[str, str] = {}
    kitchen_mode_counts: Counter[str] = Counter()

    for path in dxf_files:
        dump = ingest_project_dxf(path)
        (extracted_dir / f"{path.stem}.json").write_text(
            json.dumps(dump, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        kitchen_mode_counts[dump["detected_kitchen_mode"]] += 1

        for linfo in dump["layers"]:
            layer_totals[linfo["name"]] += linfo["count"]

        for ins in dump["inserts"]:
            role = ins.get("role")
            if not role:
                continue
            bname = ins["block_name"]
            role_block_counts[role][bname] += 1
            if ins["w_mm"] > 0 and ins["d_mm"] > 0:
                role_block_dims[(role, bname)].append((ins["w_mm"], ins["d_mm"]))
            role_block_layers[(role, bname)][ins["layer"]] += 1

        seen_notes_in_project = set()
        for t in dump["texts"]:
            txt = t["text"].strip()
            if len(txt) < 6 or len(txt) > 220:
                continue
            # Skip pure numeric or dimension-like strings
            if re.fullmatch(r"[\d\s.,xX×+\-/:()%°Ø±mMcC]+", txt):
                continue
            key = _norm(txt)
            if key not in seen_notes_in_project:
                seen_notes_in_project.add(key)
                note_project_presence[key] += 1
                note_canonical_text.setdefault(key, txt)

    # Build canonical layers mapping from real layer stats
    layers_map = {
        "wall_existing": _pick_dominant_layer(layer_totals, ("tuong", "wall"), "Tuong"),
        "wall_new": "WALL_NEW",
        "partition_new": "PARTITION_NEW",
        "furniture": _pick_dominant_layer(layer_totals, ("noithat", "noi that", "vat dung"), "NOITHAT"),
        "dim": _pick_dominant_layer(layer_totals, ("dim",), "DIM"),
        "text_note": _pick_dominant_layer(layer_totals, ("text", "ghi chu"), "TEXT"),
        "hatch": _pick_dominant_layer(layer_totals, ("hatch",), "HATCH"),
        "door": _pick_dominant_layer(layer_totals, ("cua", "door"), "A-Cua"),
        "mep_electric": _pick_dominant_layer(layer_totals, ("dien", "elec", "mep"), "MEP_ELECTRIC"),
        "mep_plumbing": _pick_dominant_layer(layer_totals, ("nuoc", "plumb", "thoat"), "MEP_PLUMBING"),
        "ceiling_lighting": _pick_dominant_layer(layer_totals, ("den", "tran", "light"), "CEILING_LIGHTING"),
    }

    # Build canonical blocks catalog
    blocks_catalog: Dict[str, BlockSpec] = {}
    canonical_block_names: List[str] = []
    for role, counts in sorted(role_block_counts.items()):
        top_block, top_cnt = counts.most_common(1)[0]
        dims = role_block_dims.get((role, top_block), [])
        med_w = round(statistics.median([d[0] for d in dims]), 1) if dims else 0.0
        med_d = round(statistics.median([d[1] for d in dims]), 1) if dims else 0.0
        dom_layer = (
            role_block_layers[(role, top_block)].most_common(1)[0][0]
            if role_block_layers[(role, top_block)]
            else layers_map["furniture"]
        )
        seats = 4 if role == "TABLE_4" else (2 if role == "TABLE_2" else (6 if role == "TABLE_6" else 0))
        blocks_catalog[role] = BlockSpec(
            role=role,
            block_name=top_block,
            w_mm=med_w,
            d_mm=med_d,
            seats=seats,
            occurrences=sum(counts.values()),
            layer_hint=dom_layer,
            source_blocks=[bn for bn, _ in counts.most_common(5)],
        )
        canonical_block_names.append(top_block)

    # Extract standard notes appearing in >= 3 projects (or >= 2 if small sample)
    min_proj_threshold = 3 if len(dxf_files) >= 5 else 2
    standard_notes = [
        note_canonical_text[k]
        for k, cnt in note_project_presence.most_common(40)
        if cnt >= min_proj_threshold
    ]

    standards = BrandStandards(
        brand_id=brand_id,
        brand_name=brand_name,
        brand_overrides=BrandOverrides(
            title_block_brand_text=brand_name.upper(),
            logo_wall_text=brand_name.upper(),
            file_prefix=file_prefix,
        ),
        source_project_count=len(dxf_files),
        layers=layers_map,
        blocks_catalog=blocks_catalog,
        standard_notes=standard_notes,
    )

    # Export master_blocks.dxf
    master_blocks_path = blocks_dir / "master_blocks.dxf"
    exported_blocks = _export_master_blocks(dxf_files, canonical_block_names, master_blocks_path)

    # Save brand_standards.json
    standards_path = brand_dir / "brand_standards.json"
    standards_path.write_text(
        standards.model_dump_json(indent=2), encoding="utf-8"
    )

    # Write 5 Markdown specs + README.md
    _write_brand_specs_markdown(specs_dir, standards, dict(kitchen_mode_counts), exported_blocks)

    return standards, exported_blocks
