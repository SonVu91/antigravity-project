"""Export BOQ (Bill of Quantities) & QA Benchmark Audit report to styled Excel (.xlsx)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from core.reference_auditor import BenchmarkScorecard


def export_boq_xlsx(
    boq_items: List[Dict[str, Any]],
    brand_title: str,
    project_name: str,
    output_xlsx: Path,
    warnings: Optional[List[str]] = None,
    scorecard: Optional[BenchmarkScorecard] = None,
) -> Path:
    """Write structured BOQ and QA audit sheets to an Excel workbook."""
    output_xlsx = Path(output_xlsx).resolve()
    output_xlsx.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "THONG_KE_KHOI_LUONG"

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Arial", size=14, bold=True, color="1F4E78")
    body_font = Font(name="Arial", size=10)
    thin = Side(border_style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.merge_cells("A1:G1")
    ws["A1"] = f"BẢNG THỐNG KÊ KHỐI LƯỢNG (BOQ) — {brand_title}"
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    ws.merge_cells("A2:G2")
    ws["A2"] = f"Công trình: {project_name}"
    ws["A2"].font = Font(name="Arial", size=10, italic=True)

    cols = ["STT", "Hạng mục", "Tên thiết bị / Vật tư", "Mã Block / Quy cách", "Đơn vị", "Số lượng", "Ghi chú"]
    ws.append([])  # row 3 blank
    ws.append(cols)  # row 4 header
    for col_idx in range(1, len(cols) + 1):
        cell = ws.cell(row=4, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for idx, item in enumerate(boq_items, start=1):
        row = [
            idx,
            item.get("category", ""),
            item.get("name", ""),
            item.get("spec", ""),
            item.get("unit", "Cái"),
            item.get("qty", 0),
            item.get("note", ""),
        ]
        ws.append(row)
        r_idx = 4 + idx
        for c_idx in range(1, len(cols) + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = body_font
            cell.border = border
            if c_idx in (1, 5, 6):
                cell.alignment = Alignment(horizontal="center", vertical="center")

    col_widths = [6, 18, 30, 28, 10, 12, 36]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    # Sheet 2: Warnings & Phase 3 Reference Benchmark Scorecard
    ws_qa = wb.create_sheet(title="DOI_CHIEU_VA_CANH_BAO")
    ws_qa["A1"] = f"BÁO CÁO ĐỐI CHIẾU MẪU & CẢNH BÁO — {brand_title}"
    ws_qa["A1"].font = title_font

    row_ptr = 3
    if scorecard is not None:
        ws_qa[f"A{row_ptr}"] = f"Điểm đối chiếu chuẩn: {scorecard.score}/100 ({scorecard.overall_flag})"
        ws_qa[f"A{row_ptr}"].font = Font(name="Arial", size=11, bold=True)
        row_ptr += 1

        ref_names = ", ".join(r.project_file for r in scorecard.nearest_references)
        ws_qa[f"A{row_ptr}"] = f"Top 3 công trình mẫu đối chiếu: {ref_names or 'N/A'}"
        row_ptr += 2

        qa_cols = ["Tiêu chí", "Thực tế bản vẽ", "Ngưỡng mẫu", "Cờ", "Nhận xét"]
        for c_idx, title in enumerate(qa_cols, start=1):
            c = ws_qa.cell(row=row_ptr, column=c_idx, value=title)
            c.fill = header_fill
            c.font = header_font
            c.border = border
        row_ptr += 1

        for chk in scorecard.checks:
            vals = [chk.metric, chk.actual, chk.reference_range, chk.flag, chk.message]
            for c_idx, val in enumerate(vals, start=1):
                c = ws_qa.cell(row=row_ptr, column=c_idx, value=val)
                c.font = body_font
                c.border = border
            row_ptr += 1

        if scorecard.auto_patch_suggestions:
            row_ptr += 1
            ws_qa[f"A{row_ptr}"] = "Các hạng mục đã tự động bổ sung (Auto-Patch):"
            ws_qa[f"A{row_ptr}"].font = Font(name="Arial", size=10, bold=True, color="1F4E78")
            row_ptr += 1
            for patch in scorecard.auto_patch_suggestions:
                ws_qa.merge_cells(start_row=row_ptr, start_column=1, end_row=row_ptr, end_column=5)
                c_patch = ws_qa.cell(row=row_ptr, column=1, value=f"- {patch}")
                c_patch.font = body_font
                c_patch.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                row_ptr += 1

    if warnings:
        row_ptr += 1
        ws_qa[f"A{row_ptr}"] = "Cảnh báo đối tượng chưa nhận diện trong layout_chot.dxf:"
        ws_qa[f"A{row_ptr}"].font = Font(name="Arial", size=10, bold=True, color="B00020")
        row_ptr += 1
        for w in warnings:
            ws_qa[f"A{row_ptr}"] = f"- {w}"
            row_ptr += 1

    for i, w in enumerate([28, 26, 24, 10, 46], start=1):
        ws_qa.column_dimensions[chr(64 + i)].width = w

    wb.save(str(output_xlsx))
    return output_xlsx
