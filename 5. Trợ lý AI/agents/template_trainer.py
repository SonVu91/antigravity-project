"""3-Bot Collaborative Template Trainer (MỘC – MAI – LAN) & Stateful Design Session Manager.

Implements the two-phase architecture:
  Phase A — Golden Template Training & Experience Distillation:
    1. MỘC (Maker) analyzes the reference drawing (Mẫu 1), builds `ShopDrawingSpec`, and renders
       both Mẫu 1 (4-view technical) and Mẫu 2 (color-coded zoning).
    2. MAI (Critic) audits 2 layers: (a) deterministic CNC/ergonomics math & hardware fit, and
       (b) Vision QA comparing MỘC's rendered Mẫu 1 directly against the reference image.
    3. LAN (Supervisor / Gatekeeper & Mentor) inspects BOTH MỘC's output AND MAI's critique.
       If anything is imperfect or missed by MAI, LAN gives direct corrective guidance to both
       MỘC and MAI to redo the round. Only when LAN approves the polished result does LAN
       distill the reusable Golden Experience Package and submit it to Boss for locking.

  Phase B — Stateful Project Design Sessions (v1 → v2 → v3 → Lock):
    1. Start a session from the locked Golden Template + distilled lessons → render Mẫu 2 (v1).
    2. Iteratively revise via natural Vietnamese edits (preserving session state) → Mẫu 2 (v2, v3...).
    3. On Boss approval → auto-render full Mẫu 1 (PNG + Vector PDF), stage SketchUp 3D build
       approval, and capture any new design lessons learned.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from pydantic import BaseModel, Field

from agents.bom_cutlist import export_bom_csv, format_bom_telegram_summary, generate_bom_and_cutlist
from agents.category_specs import CORE_TEMPLATE_CATEGORIES, build_default_spec_for_category
from agents.llm_router import UnifiedLLMRouter
from agents.playbook_distiller import infer_furniture_category
from agents.shop_drawing import (
    CONCEPT_PALETTE,
    ShopDrawingSpec,
    ShopModule,
    audit_shop_drawing_engineering,
    build_default_kitchen_4000_spec,
    compute_prep_zone_mm,
    render_concept_zoning_sheet,
    render_shop_drawing_sheet,
    verify_shop_drawing_math,
)
from config.persona_rules import PERSONA_MAI, PERSONA_MOC, PERSONA_SUPERVISOR
from memory.db import MemoryStore, get_standards_docs_dir

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"

ProgressCallback = Callable[[str], Awaitable[None]]


# ---------------------------------------------------------------------------
# Structured Review & Distilled Knowledge Models
# ---------------------------------------------------------------------------

class MaiVisualReview(BaseModel):
    passed: bool = False
    score: int = Field(0, ge=0, le=100)
    cnc_issues: list[str] = Field(default_factory=list)
    visual_issues: list[str] = Field(default_factory=list)
    fix_instructions: str = ""


class LanGateReview(BaseModel):
    approved: bool = False
    score: int = Field(0, ge=0, le=100)
    missed_by_mai: list[str] = Field(default_factory=list)
    mentor_feedback_for_moc: str = ""
    mentor_feedback_for_mai: str = ""
    summary_for_boss: str = ""


class GoldenLessons(BaseModel):
    category: str = "kitchen_cabinet"
    ergonomics_rules: list[str] = Field(default_factory=list)
    module_sequence_rules: list[str] = Field(default_factory=list)
    hardware_sizing_rules: list[str] = Field(default_factory=list)
    graphics_2d_rules: list[str] = Field(default_factory=list)
    default_open_decisions: list[str] = Field(default_factory=list)


def distill_golden_lessons(spec: ShopDrawingSpec, extra_notes: Optional[list[str]] = None) -> GoldenLessons:
    """Deterministically distill reusable engineering & 2D-drawing lessons from an approved Golden Spec."""
    base_top = int(spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm)
    prep_mm = compute_prep_zone_mm(spec)
    seq = " → ".join(f"{m.label} ({int(m.width_mm)})" for m in spec.modules)

    ergonomics = [
        f"Cao độ mặt đá chuẩn {base_top}mm (chân {int(spec.plinth_height_mm)} thụt {int(spec.plinth_recess_mm)} + thùng {int(spec.lower_body_height_mm)} + đá {int(spec.countertop_thickness_mm)}).",
        f"Khoảng giữa kính bếp {int(spec.backsplash_height_mm)}mm; tủ trên {int(spec.upper_height_mm)}mm (sâu {int(spec.upper_depth_mm)}mm); tủ kho kịch trần {int(spec.loft_height_mm)}mm.",
        f"Thùng dưới sâu {int(spec.carcass_depth_mm)}mm, mặt đá sâu {int(spec.lower_depth_mm)}mm; tủ lạnh sâu phủ bì {int(spec.fridge_depth_mm)}mm.",
        f"Đáy hút mùi cao {int(spec.hood_bottom_mm)}mm (cách mặt bếp {int(spec.hood_bottom_mm - base_top)}mm ≥ 650mm); ngăn nóng dưới bếp từ hở gió ≥ 50mm.",
        f"Ván hồi {int(spec.board_thickness_mm)}mm hai bên mỗi khoang, cánh phủ ngoài, khe cánh {spec.door_gap_mm}mm, cánh tay móc âm vát 45° không tay nắm.",
    ]
    if prep_mm is not None:
        ergonomics.append(f"Đoạn đá sơ chế giữa chậu và bếp giữ tối ưu ~{int(prep_mm)}mm (tối thiểu ≥ 600mm).")

    module_rules = [
        f"Dây chuyền công năng kiểu mẫu: {seq}.",
        "Tổng chiều ngang các khoang BẮT BUỘC cộng dồn chính xác 100% bằng tổng phủ bì (sai số 0mm).",
        "Dao thớt đặt sát chậu rửa; gia vị đặt sát bếp từ; thùng gạo gần khu vực chậu/tủ lạnh.",
    ]

    hw_rules = []
    for m in spec.modules:
        if m.hardware_code or m.hardware_spec:
            hw_rules.append(f"Khoang {m.label} ({int(m.width_mm)}mm): {m.hardware_code} — {m.hardware_spec}")
    if not hw_rules:
        hw_rules.append("Chọn phụ kiện Eurogold / Hafele / Blum khớp lọt lòng (phủ bì - 2×ván 18mm).")

    graphics_rules = [
        "Mẫu 2 (Thảo luận): sơ đồ phân khu màu pastel theo từng khoang đánh số 1..N + cao độ bên trái + kích thước ngang bên dưới + bảng chú thích màu sắc & mục mở chờ chốt.",
        "Mẫu 1 (Chốt bổ kỹ thuật): 4 hình chiếu chuẩn (1. Mặt đứng, 2. Mặt cắt A-A qua chậu, 3. Mặt cắt B-B qua bếp, 4. Mặt bằng gióng thẳng hàng chiếu 1:1 với Mặt đứng) + bảng Chú thích phụ kiện & cộng dồn.",
        "Đủ ký hiệu kỹ thuật: tủ lạnh 2 cánh, cánh lật ↑ + pittong giá bát, hút mùi hình thang + ống hút, chậu 2 hố + vòi + xi phông + lọc nước + thùng rác, bếp từ 4 vùng nấu, nét hatch tường 45°.",
        "TUYỆT ĐỐI không chồng chữ, không tự ý khóa Mục mở (mã tủ lạnh, hướng mở, trần/dầm, máy rửa bát/lò).",
    ]
    if extra_notes:
        graphics_rules.extend([n for n in extra_notes if n and n not in graphics_rules][:4])

    return GoldenLessons(
        category=spec.category,
        ergonomics_rules=ergonomics,
        module_sequence_rules=module_rules,
        hardware_sizing_rules=hw_rules,
        graphics_2d_rules=graphics_rules,
        default_open_decisions=list(spec.open_decisions or ["mã tủ lạnh/hướng mở", "trần/dầm", "máy rửa bát/lò/vi sóng"]),
    )


def format_lessons_markdown(template_id: str, spec: ShopDrawingSpec, lessons: GoldenLessons, lan_score: int, rounds_used: int) -> str:
    """Format the distilled Golden Experience into a readable Vietnamese Markdown playbook."""
    lines = [
        f"# KIỂU MẪU GỐC & KINH NGHIỆM ĐÚC RÚT: {spec.title}",
        "",
        f"- **Mã kiểu mẫu:** `{template_id}` | **Hạng mục:** `{lessons.category}`",
        f"- **Nghiệm thu bởi LAN (Quản lý):** {lan_score}/100 sau {rounds_used} vòng phối hợp MỘC – MAI – LAN",
        f"- **Ngày đúc rút:** {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "## 1. Quy chuẩn công thái học & Kết cấu CNC",
    ]
    lines.extend(f"- {r}" for r in lessons.ergonomics_rules)
    lines.append("\n## 2. Quy tắc chia khoang & Dây chuyền công năng")
    lines.extend(f"- {r}" for r in lessons.module_sequence_rules)
    lines.append("\n## 3. Chuẩn phụ kiện theo độ rộng khoang")
    lines.extend(f"- {r}" for r in lessons.hardware_sizing_rules)
    lines.append("\n## 4. Quy tắc thể hiện bản vẽ Mẫu 1 & Mẫu 2")
    lines.extend(f"- {r}" for r in lessons.graphics_2d_rules)
    lines.append("\n## 5. Mục mở mặc định chờ anh chốt")
    lines.extend(f"- {d}" for d in lessons.default_open_decisions)
    return "\n".join(lines) + "\n"


def format_lessons_for_prompt(tpl: dict[str, Any]) -> str:
    """Compact injection of a locked Golden Template's lessons into LLM system prompts."""
    lessons = tpl.get("lessons") or {}
    parts = [f"KIỂU MẪU GỐC ĐÃ KHÓA ({tpl.get('template_id', '')} — {tpl.get('title', '')}):"]
    for key, heading in (
        ("ergonomics_rules", "Công thái học & CNC"),
        ("module_sequence_rules", "Dây chuyền chia khoang"),
        ("hardware_sizing_rules", "Phụ kiện chuẩn"),
    ):
        vals = lessons.get(key) or []
        if vals:
            parts.append(f"- {heading}: " + " | ".join(vals[:4]))
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Phase A — 3-Bot Collaborative Template Trainer (MỘC → MAI → LAN)
# ---------------------------------------------------------------------------

class TemplateTrainer:
    """Coordinates MỘC (Maker), MAI (2-Layer Critic), and LAN (Supervisor Gatekeeper & Mentor)."""

    def __init__(self, router: UnifiedLLMRouter, memory: MemoryStore) -> None:
        self.router = router
        self.memory = memory

    async def _llm_online(self) -> bool:
        return self.router.has_valid_cloud_key() or await self.router.is_ollama_online()

    async def _moc_produce_spec(
        self,
        category: str,
        reference_image_path: Optional[str],
        prev_spec: Optional[ShopDrawingSpec],
        feedback_from_mai: str,
        feedback_from_lan: str,
        round_num: int,
        user_brief: str = "",
    ) -> ShopDrawingSpec:
        """MỘC builds or refines the ShopDrawingSpec based on reference image & MAI/LAN feedback."""
        spec: Optional[ShopDrawingSpec] = None
        if await self._llm_online():
            try:
                hw_catalog = (BASE_DIR / "config" / "hardware_catalog.json").read_text(encoding="utf-8")[:2200]
                prompt_parts = [
                    f"Vòng luyện kiểu mẫu #{round_num} cho hạng mục `{category}`.",
                ]
                if user_brief:
                    prompt_parts.append(f"Yêu cầu gốc: {user_brief}")
                if prev_spec is not None:
                    prompt_parts.append(
                        f"Bản thông số vòng trước:\n{json.dumps(prev_spec.model_dump(), ensure_ascii=False)[:2200]}"
                    )
                if feedback_from_mai:
                    prompt_parts.append(f"Phản biện từ MAI (Critic):\n{feedback_from_mai}")
                if feedback_from_lan:
                    prompt_parts.append(f"Chỉ đạo sửa trực tiếp từ LAN (Quản lý):\n{feedback_from_lan}")
                prompt_parts.append(
                    "Hãy hoàn thiện `ShopDrawingSpec` chuẩn xác 100% (tổng width các khoang == overall_width_mm, "
                    "tổng chiều cao == overall_height_mm, đúng mã phụ kiện, giữ đủ mục mở chờ anh chốt)."
                )
                imgs = [reference_image_path] if (reference_image_path and Path(reference_image_path).exists()) else None
                spec = await self.router.chat_structured(
                    agent_name="vision_qa" if imgs else "orchestrator",
                    system_prompt=(
                        f"{PERSONA_MOC}\n"
                        "Bạn đang phối hợp với MAI và LAN để xây dựng KIỂU MẪU GỐC chuẩn bản vẽ bổ kỹ thuật CNC.\n"
                        f"Bảng phụ kiện tham chiếu:\n{hw_catalog}"
                    ),
                    user_prompt="\n\n".join(prompt_parts),
                    response_model=ShopDrawingSpec,
                    image_paths=imgs,
                )
            except Exception:
                spec = None

        if spec is None or not spec.modules:
            spec = prev_spec.model_copy(deep=True) if prev_spec else build_default_spec_for_category(category)
            spec.category = category if category in ("kitchen_cabinet", "wardrobe", "tv_console", "wall_panel", "study_desk") else "kitchen_cabinet"

        # Deterministic self-healing on math drift so MỘC corrects rounding issues cleanly
        math_res = verify_shop_drawing_math(spec)
        if not math_res["ok"] and spec.modules:
            drift = round(spec.overall_width_mm - sum(m.width_mm for m in spec.modules), 1)
            if abs(drift) <= 200 and spec.modules[-1].width_mm + drift >= 150:
                spec.modules[-1].width_mm = round(spec.modules[-1].width_mm + drift, 1)
        if spec.category == "kitchen_cabinet":
            base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
            rem_loft = round(spec.overall_height_mm - (base_top + spec.backsplash_height_mm + spec.upper_height_mm), 1)
            if rem_loft >= 0 and abs(rem_loft - spec.loft_height_mm) > 0.5:
                spec.loft_height_mm = rem_loft
        return spec

    async def _mai_audit_two_layer(
        self,
        spec: ShopDrawingSpec,
        mau1_png_path: str,
        reference_image_path: Optional[str],
        lan_mentor_note: str,
        round_num: int,
    ) -> MaiVisualReview:
        """MAI performs Layer 1 (deterministic CNC/ergonomics) + Layer 2 (Vision QA vs reference)."""
        eng = audit_shop_drawing_engineering(spec)
        cnc_issues = list(eng["errors"]) + [f"[Cảnh báo] {w}" for w in eng["warnings"]]
        visual_issues: list[str] = []

        # Deterministic PNG integrity check
        p = Path(mau1_png_path)
        if not p.exists() or p.stat().st_size < 15_000:
            visual_issues.append("Ảnh bản vẽ Mẫu 1 chưa được xuất hoặc bị lỗi kích thước quá nhỏ.")

        # Layer 2: Vision LLM comparison against Reference Image 1 (when cloud/ollama available)
        if await self._llm_online() and p.exists():
            try:
                imgs = [str(p)]
                if reference_image_path and Path(reference_image_path).exists():
                    imgs.append(str(reference_image_path))
                prompt = (
                    f"Vòng chấm #{round_num}. Kiểm tra trực quan ảnh bản vẽ Mẫu 1 (ảnh đầu) so với ảnh mẫu chuẩn (ảnh thứ hai nếu có).\n"
                    f"Kết quả kiểm toán CNC tự động: score={eng['score']}, errors={eng['errors']}, warnings={eng['warnings']}.\n"
                    f"{('Lưu ý nhắc nhở từ LAN: ' + lan_mentor_note) if lan_mentor_note else ''}\n"
                    "Soi kỹ: chồng chữ, mất nét kích thước, thiếu ký hiệu (tủ lạnh, cánh lật giá bát, hút mùi, chậu 2 hố, bếp từ, tường hatch, mặt bằng thẳng hàng). "
                    "Trả về đánh giá khắt khe theo schema `MaiVisualReview`."
                )
                vis = await self.router.chat_structured(
                    agent_name="vision_qa",
                    system_prompt=f"{PERSONA_MAI}\nBạn đang chấm trực quan (Vision QA) + kỹ thuật CNC cho bài vẽ của MỘC.",
                    user_prompt=prompt,
                    response_model=MaiVisualReview,
                    image_paths=imgs,
                )
                cnc_issues = list(dict.fromkeys(cnc_issues + list(vis.cnc_issues)))
                visual_issues = list(dict.fromkeys(visual_issues + list(vis.visual_issues)))
                score = min(int(eng["score"]), int(vis.score))
                passed = eng["ok"] and vis.passed and score >= 95 and not visual_issues
                return MaiVisualReview(
                    passed=passed,
                    score=score,
                    cnc_issues=cnc_issues,
                    visual_issues=visual_issues,
                    fix_instructions=vis.fix_instructions or "; ".join(cnc_issues + visual_issues),
                )
            except Exception:
                pass

        # Deterministic fallback when offline
        score = int(eng["score"]) - (15 if visual_issues else 0)
        passed = eng["ok"] and not visual_issues and score >= 95
        return MaiVisualReview(
            passed=passed,
            score=max(0, score),
            cnc_issues=cnc_issues,
            visual_issues=visual_issues,
            fix_instructions="; ".join(cnc_issues + visual_issues) if (cnc_issues or visual_issues) else "Đạt chuẩn CNC và đồ họa 2D.",
        )

    async def _lan_supervise_and_gate(
        self,
        spec: ShopDrawingSpec,
        mai_review: MaiVisualReview,
        mau1_png_path: str,
        mau2_png_path: str,
        reference_image_path: Optional[str],
        round_num: int,
        min_rounds: int = 2,
    ) -> LanGateReview:
        """LAN (Supervisor) cross-checks BOTH MỘC's drawing AND MAI's critique, mentoring both until truly polished."""
        eng = audit_shop_drawing_engineering(spec)
        missed: list[str] = []

        # LAN's independent hard checks (catching anything MAI might have overlooked)
        if not eng["ok"]:
            for err in eng["errors"]:
                if err not in mai_review.cnc_issues:
                    missed.append(f"MAI bỏ sót lỗi CNC: {err}")
        if not Path(mau2_png_path).exists() or Path(mau2_png_path).stat().st_size < 10_000:
            missed.append("Chưa xuất đạt ảnh Mẫu 2 (sơ đồ phân khu màu sắc).")
        if not spec.open_decisions:
            missed.append("Thiếu danh sách Mục mở chờ anh chốt (không được tự ý khóa).")

        # Enforce at least `min_rounds` quality pass unless already round >= min_rounds (prevents rubber-stamping Round 1)
        if round_num < min_rounds and not missed and mai_review.passed:
            return LanGateReview(
                approved=False,
                score=min(92, mai_review.score),
                missed_by_mai=["Vòng 1 cần rà soát kỹ thêm độ cân đối ký hiệu mặt cắt, khoảng sơ chế và bảng phụ kiện trước khi trình anh."],
                mentor_feedback_for_moc="Rà soát lại nhãn mặt cắt A-A/B-B, xác nhận cộng dồn mm và đảm bảo đầy đủ mục mở chờ anh chốt.",
                mentor_feedback_for_mai="Vòng 2 soi kỹ hơn khoảng cách chữ ở Mặt bằng, Mặt cắt B-B và khớp kích thước lọt lòng phụ kiện.",
                summary_for_boss="",
            )

        if await self._llm_online() and Path(mau1_png_path).exists():
            try:
                imgs = [str(mau1_png_path), str(mau2_png_path)]
                if reference_image_path and Path(reference_image_path).exists():
                    imgs.append(str(reference_image_path))
                prompt = (
                    f"Vòng kiểm duyệt #{round_num} của Quản lý LAN.\n"
                    f"- Báo cáo của MAI: score={mai_review.score}, passed={mai_review.passed}, "
                    f"cnc_issues={mai_review.cnc_issues}, visual_issues={mai_review.visual_issues}.\n"
                    f"- Kiểm toán độc lập của LAN: score={eng['score']}, errors={eng['errors']}, warnings={eng['warnings']}, missed_by_mai={missed}.\n"
                    "Hãy trực tiếp kiểm tra ảnh Mẫu 1 (ảnh 1), Mẫu 2 (ảnh 2) so với ảnh mẫu gốc (ảnh 3 nếu có). "
                    "Nếu còn bất kỳ lỗi nào hoặc MAI bỏ sót lỗi, hãy `approved=False` và viết chỉ đạo sửa cụ thể cho MỘC và MAI. "
                    "Chỉ đặt `approved=True` khi bản vẽ THẬT SỰ hoàn thiện để trình anh."
                )
                lan_rev = await self.router.chat_structured(
                    agent_name="vision_qa",
                    system_prompt=f"{PERSONA_SUPERVISOR}\nBạn là Quản lý kiểm duyệt cuối cùng — không bao giờ trình bài chưa hoàn thiện cho anh.",
                    user_prompt=prompt,
                    response_model=LanGateReview,
                    image_paths=imgs,
                )
                if missed or not eng["ok"]:
                    lan_rev.approved = False
                    lan_rev.missed_by_mai = list(dict.fromkeys(missed + list(lan_rev.missed_by_mai)))
                return lan_rev
            except Exception:
                pass

        # Deterministic gate when offline
        all_ok = eng["ok"] and mai_review.passed and not missed and round_num >= min_rounds
        score = min(int(eng["score"]), int(mai_review.score)) if all_ok else min(88, int(eng["score"]))
        return LanGateReview(
            approved=all_ok,
            score=score,
            missed_by_mai=missed,
            mentor_feedback_for_moc="" if all_ok else f"Sửa triệt để: {'; '.join(eng['errors'] + missed + mai_review.visual_issues)}",
            mentor_feedback_for_mai="" if all_ok else f"Chú ý kiểm tra lại: {'; '.join(missed) or 'soi kỹ lại nét vẽ & cộng dồn'}",
            summary_for_boss=(
                f"Em Lan đã kiểm duyệt trực tiếp cả MỘC và MAI qua {round_num} vòng — đạt {score}/100, "
                "cộng dồn kích thước chính xác 0mm sai số, đủ 4 hình chiếu Mẫu 1 & sơ đồ màu Mẫu 2."
                if all_ok
                else ""
            ),
        )

    async def train_golden_template(
        self,
        category: str = "kitchen_cabinet",
        reference_image_path: Optional[str] = None,
        user_brief: str = "",
        max_rounds: int = 4,
        min_rounds: int = 2,
        on_progress: Optional[ProgressCallback] = None,
    ) -> dict[str, Any]:
        """Run the full 3-bot MỘC → MAI → LAN refinement loop and save a pending Golden Template for Boss approval."""
        uid = uuid.uuid4().hex[:6]
        template_id = f"golden_{category}_{uid}"
        out_dir = get_standards_docs_dir() / "golden_templates" / template_id
        out_dir.mkdir(parents=True, exist_ok=True)

        spec: Optional[ShopDrawingSpec] = None
        mai_feedback = ""
        lan_feedback_moc = ""
        lan_feedback_mai = ""
        training_log: list[dict[str, Any]] = []
        final_lan_review: Optional[LanGateReview] = None
        mau1_files: dict[str, str] = {}
        mau2_files: dict[str, str] = {}

        for rnd in range(1, max_rounds + 1):
            if on_progress:
                await on_progress(f"🔄 Vòng {rnd}/{max_rounds}: MỘC vẽ → MAI soi CNC & Vision QA → LAN kiểm duyệt...")

            # 1. MỘC produces / refines spec and renders Mẫu 1 & Mẫu 2
            spec = await self._moc_produce_spec(
                category=category,
                reference_image_path=reference_image_path,
                prev_spec=spec,
                feedback_from_mai=mai_feedback,
                feedback_from_lan=lan_feedback_moc,
                round_num=rnd,
                user_brief=user_brief,
            )
            spec.template_id = template_id

            m1_png = out_dir / f"round_{rnd}_mau1.png"
            m1_pdf = out_dir / f"round_{rnd}_mau1.pdf"
            m2_png = out_dir / f"round_{rnd}_mau2.png"
            mau1_files = render_shop_drawing_sheet(spec, png_path=m1_png, pdf_path=m1_pdf)
            mau2_files = render_concept_zoning_sheet(spec, png_path=m2_png)

            # 2. MAI performs 2-layer QA
            mai_rev = await self._mai_audit_two_layer(
                spec=spec,
                mau1_png_path=mau1_files["png_path"],
                reference_image_path=reference_image_path,
                lan_mentor_note=lan_feedback_mai,
                round_num=rnd,
            )

            # 3. LAN supervises & cross-checks both MỘC and MAI
            lan_rev = await self._lan_supervise_and_gate(
                spec=spec,
                mai_review=mai_rev,
                mau1_png_path=mau1_files["png_path"],
                mau2_png_path=mau2_files["png_path"],
                reference_image_path=reference_image_path,
                round_num=rnd,
                min_rounds=min_rounds,
            )
            final_lan_review = lan_rev

            training_log.append(
                {
                    "round": rnd,
                    "timestamp": datetime.now().isoformat(),
                    "mau1_png": mau1_files["png_path"],
                    "mau2_png": mau2_files["png_path"],
                    "mai_review": mai_rev.model_dump(),
                    "lan_review": lan_rev.model_dump(),
                }
            )

            if lan_rev.approved:
                break

            mai_feedback = mai_rev.fix_instructions
            lan_feedback_moc = lan_rev.mentor_feedback_for_moc
            lan_feedback_mai = lan_rev.mentor_feedback_for_mai

        assert spec is not None and final_lan_review is not None

        # Copy final polished outputs to canonical filenames
        final_m1_png = out_dir / "golden_mau1.png"
        final_m1_pdf = out_dir / "golden_mau1.pdf"
        final_m2_png = out_dir / "golden_mau2.png"
        final_m1 = render_shop_drawing_sheet(spec, png_path=final_m1_png, pdf_path=final_m1_pdf)
        final_m2 = render_concept_zoning_sheet(spec, png_path=final_m2_png)

        # Distill reusable Golden Lessons + write Markdown Playbook
        extra_notes = [final_lan_review.summary_for_boss] if final_lan_review.summary_for_boss else []
        lessons = distill_golden_lessons(spec, extra_notes=extra_notes)
        md_path = out_dir / f"{template_id}_lessons.md"
        md_path.write_text(
            format_lessons_markdown(
                template_id=template_id,
                spec=spec,
                lessons=lessons,
                lan_score=final_lan_review.score,
                rounds_used=len(training_log),
            ),
            encoding="utf-8",
        )

        rec = self.memory.upsert_golden_template(
            template_id=template_id,
            category=spec.category,
            title=spec.title,
            spec=spec.model_dump(),
            lessons=lessons.model_dump(),
            status="pending_boss_approval",
            reference_image_path=str(reference_image_path or ""),
            mau1_png_path=final_m1["png_path"],
            mau1_pdf_path=final_m1.get("pdf_path", ""),
            mau2_png_path=final_m2["png_path"],
            training_log=training_log,
            lan_score=final_lan_review.score,
            rounds_used=len(training_log),
        )

        return {
            "ok": True,
            "template_id": template_id,
            "category": spec.category,
            "title": spec.title,
            "lan_approved": final_lan_review.approved,
            "lan_score": final_lan_review.score,
            "rounds_used": len(training_log),
            "summary_for_boss": final_lan_review.summary_for_boss,
            "mau1_png_path": final_m1["png_path"],
            "mau1_pdf_path": final_m1.get("pdf_path", ""),
            "mau2_png_path": final_m2["png_path"],
            "lessons_md_path": str(md_path),
            "lessons": lessons.model_dump(),
            "training_log": training_log,
            "record": rec,
        }

    def lock_template_and_sync_playbook(self, template_id: str, boss_note: str = "") -> dict[str, Any]:
        """Called when Boss approves [Duyệt khóa Kiểu mẫu gốc]: locks template & syncs into Playbooks + Rules."""
        locked = self.memory.lock_golden_template(template_id, boss_note=boss_note)
        if not locked:
            return {"ok": False, "error": f"Không tìm thấy kiểu mẫu `{template_id}`."}

        lessons = locked.get("lessons") or {}
        checklist = (
            list(lessons.get("ergonomics_rules", []))[:3]
            + list(lessons.get("module_sequence_rules", []))[:2]
            + list(lessons.get("graphics_2d_rules", []))[:3]
        )
        spec = locked.get("spec") or {}
        default_params = {
            "board_thickness_mm": spec.get("board_thickness_mm", 18.0),
            "door_gap_mm": spec.get("door_gap_mm", 2.5),
            "plinth_height_mm": spec.get("plinth_height_mm", 100.0),
            "lower_depth_mm": spec.get("lower_depth_mm", 600.0),
            "carcass_depth_mm": spec.get("carcass_depth_mm", 580.0),
            "upper_depth_mm": spec.get("upper_depth_mm", 350.0),
            "template_id": template_id,
        }
        pb_id = self.memory.upsert_playbook(
            slug=f"golden_{locked['category']}",
            category=locked["category"],
            title=f"[KIỂU MẪU GỐC] {locked['title']}",
            trigger_keywords=[locked["category"], "tủ bếp", "bổ kỹ thuật", "chia khoang", "phương án", "mẫu 1", "mẫu 2"],
            checklist=checklist,
            default_params=default_params,
            open_decisions=lessons.get("default_open_decisions", []),
        )
        rule_id = self.memory.add_user_rule(
            title=f"Khóa Kiểu mẫu gốc ({locked['category']}): {template_id}",
            content=f"Đã khóa kiểu mẫu gốc `{template_id}` làm chuẩn thảo luận Mẫu 2 & bổ kỹ thuật Mẫu 1. Ghi chú anh: {boss_note or 'Đã duyệt'}.",
            scope=locked["category"],
            source="boss_lock",
        )
        return {
            "ok": True,
            "template_id": template_id,
            "category": locked["category"],
            "playbook_id": pb_id,
            "rule_id": rule_id,
            "record": locked,
        }

    def lock_all_pending_templates(self, boss_note: str = "Anh duyệt khóa tất cả qua Telegram") -> dict[str, Any]:
        """Batch-lock every pending_boss_approval Golden Template in one click."""
        pending = self.memory.list_golden_templates(status="pending_boss_approval", limit=50)
        locked_ids: list[str] = []
        for tpl in pending:
            res = self.lock_template_and_sync_playbook(tpl["template_id"], boss_note=boss_note)
            if res.get("ok"):
                locked_ids.append(tpl["template_id"])
        return {"ok": True, "locked_count": len(locked_ids), "locked_ids": locked_ids}

    def get_missing_core_categories(self) -> list[tuple[str, str]]:
        """Return core categories that do not yet have a locked or pending_boss_approval Golden Template."""
        existing = self.memory.list_golden_templates(limit=100)
        covered = {
            t["category"]
            for t in existing
            if t.get("status") in ("locked", "pending_boss_approval")
        }
        return [(cat, label) for cat, label in CORE_TEMPLATE_CATEGORIES if cat not in covered]


# ---------------------------------------------------------------------------
# Phase B — Stateful Design Session Manager (Mẫu 2 v1→v2→v3 → Chốt → Mẫu 1)
# ---------------------------------------------------------------------------

def _apply_deterministic_vietnamese_edits(spec: ShopDrawingSpec, instruction: str) -> tuple[ShopDrawingSpec, list[str]]:
    """Fast deterministic parser for common Vietnamese cabinet modification requests (works offline too)."""
    updated = spec.model_copy(deep=True)
    changes: list[str] = []
    low = instruction.lower()

    # 1. Change overall length (e.g., 'dài 3m6', 'dài 3600', 'tổng 3800')
    m_len_m = re.search(r"(?:dài|ngang|tổng)\s*(\d)\s*m\s*(\d{1,2})\b", low)
    m_len_mm = re.search(r"(?:dài|ngang|tổng)\s*(\d{4})\b", low)
    new_w: Optional[float] = None
    if m_len_m:
        new_w = int(m_len_m.group(1)) * 1000.0 + int(m_len_m.group(2).ljust(2, "0")) * 10.0
    elif m_len_mm:
        new_w = float(m_len_mm.group(1))
    if new_w and 1500 <= new_w <= 9000 and abs(new_w - updated.overall_width_mm) >= 10:
        updated.overall_width_mm = new_w
        changes.append(f"Đổi tổng chiều dài thành {int(new_w)}mm")

    # 2. Change overall height (e.g., 'cao 2m7', 'cao 2700')
    m_h_m = re.search(r"cao\s*(\d)\s*m\s*(\d{1,2})\b", low)
    m_h_mm = re.search(r"cao\s*(\d{4})\b", low)
    new_h: Optional[float] = None
    if m_h_m:
        new_h = int(m_h_m.group(1)) * 1000.0 + int(m_h_m.group(2).ljust(2, "0")) * 10.0
    elif m_h_mm:
        new_h = float(m_h_mm.group(1))
    if new_h and 2000 <= new_h <= 3600 and abs(new_h - updated.overall_height_mm) >= 10:
        updated.overall_height_mm = new_h
        changes.append(f"Đổi tổng chiều cao thành {int(new_h)}mm")

    # 3. Change upper cabinet height (e.g., 'hạ tủ trên 800', 'tủ trên 850')
    m_up = re.search(r"tủ\s*trên\s*(?:còn|thành|lên|xuống|=)?\s*(\d{3,4})\b", low)
    if m_up:
        uh = float(m_up.group(1))
        if 600 <= uh <= 1200:
            updated.upper_height_mm = uh
            changes.append(f"Chỉnh tủ trên thành {int(uh)}mm")

    # 4. Remove loft ('bỏ tủ kho', 'không làm tủ kho', 'không kịch trần')
    if any(k in low for k in ("bỏ tủ kho", "bỏ kho", "không làm kho", "không kịch trần")):
        updated.loft_height_mm = 0.0
        base_top = updated.plinth_height_mm + updated.lower_body_height_mm + updated.countertop_thickness_mm
        updated.overall_height_mm = base_top + updated.backsplash_height_mm + updated.upper_height_mm
        changes.append("Bỏ tủ kho kịch trần (tủ kho = 0mm)")

    # 5. Remove a module (e.g., 'bỏ thùng gạo', 'bỏ khoang gạo', 'bỏ khoang 2')
    if any(k in low for k in ("bỏ thùng gạo", "bỏ khoang gạo", "bỏ gạo")):
        before_n = len(updated.modules)
        updated.modules = [m for m in updated.modules if m.module_type != "rice"]
        if len(updated.modules) < before_n:
            changes.append("Bỏ khoang thùng gạo")

    # 6. Replace a numbered module with Dishwasher / Oven / etc. (e.g., 'đổi khoang 4 thành máy rửa bát 600')
    m_rep = re.search(r"(?:đổi|chuyển|thay)\s*khoang\s*(\d+)\s*(?:thành|sang)\s*([^,.\n]+)", low)
    if m_rep:
        idx_target = int(m_rep.group(1))
        desc = m_rep.group(2).strip()
        w_match = re.search(r"(\d{3,4})", desc)
        for m in updated.modules:
            if m.index == idx_target:
                if "rửa bát" in desc or "mrb" in desc:
                    m.label = "MÁY RỬA BÁT"
                    m.module_type = "dishwasher"
                    m.lower_detail = "MÁY RỬA BÁT"
                    m.hardware_code = "MRB 600"
                    m.hardware_spec = "máy rửa bát độc lập/bán âm 600 · cấp thoát nước nối khoang chậu"
                    m.width_mm = float(w_match.group(1)) if w_match else 600.0
                    changes.append(f"Đổi khoang {idx_target} thành Máy rửa bát {int(m.width_mm)}mm")
                elif w_match:
                    m.width_mm = float(w_match.group(1))
                    changes.append(f"Chỉnh khoang {idx_target} thành {int(m.width_mm)}mm")
                break
    elif "thêm máy rửa bát" in low or "có máy rửa bát" in low:
        if not any(m.module_type == "dishwasher" for m in updated.modules):
            # Insert 600mm dishwasher next to sink
            sink_i = next((i for i, m in enumerate(updated.modules) if m.module_type == "sink"), 1)
            updated.modules.insert(
                sink_i + 1,
                ShopModule(
                    index=sink_i + 2,
                    label="MÁY RỬA BÁT",
                    width_mm=600.0,
                    zone="base_and_upper",
                    module_type="dishwasher",
                    lower_detail="MÁY RỬA BÁT",
                    hardware_code="MRB 600",
                    hardware_spec="máy rửa bát 600 · cấp thoát nước nối khoang chậu",
                ),
            )
            changes.append("Thêm khoang Máy rửa bát 600mm cạnh chậu")

    # 7. Re-index modules cleanly & refresh distinct pastel colors for Mẫu 2
    for i, m in enumerate(updated.modules, start=1):
        m.index = i
        m.color_hex = CONCEPT_PALETTE[(i - 1) % len(CONCEPT_PALETTE)]

    if updated.category == "kitchen_cabinet":
        base_top = updated.plinth_height_mm + updated.lower_body_height_mm + updated.countertop_thickness_mm
        rem_loft = round(updated.overall_height_mm - (base_top + updated.backsplash_height_mm + updated.upper_height_mm), 1)
        if rem_loft >= 0:
            updated.loft_height_mm = rem_loft
        else:
            updated.loft_height_mm = 0.0
            updated.overall_height_mm = base_top + updated.backsplash_height_mm + updated.upper_height_mm

    # Auto-balance module widths to match overall_width_mm exactly
    # Prefer shrinking/expanding flexible modules first; keep sink >= 800, cooktop >= 700, dishwasher >= 600 when possible
    sum_w = sum(m.width_mm for m in updated.modules)
    drift = round(updated.overall_width_mm - sum_w, 1)
    if abs(drift) > 0.5 and updated.modules:
        flex_order = [
            m for m in updated.modules
            if m.module_type in ("pots_drawers", "prep_knife", "spice", "rice", "generic")
        ]
        # Distribute drift across flexible modules while respecting practical minimum widths
        min_widths = {
            "fridge": 750.0,
            "sink": 750.0,
            "cooktop": 700.0,
            "dishwasher": 600.0,
            "pots_drawers": 600.0,
            "prep_knife": 250.0,
            "spice": 250.0,
            "rice": 250.0,
        }
        rem_drift = drift
        for m in flex_order + [x for x in updated.modules if x not in flex_order]:
            if abs(rem_drift) <= 0.5:
                break
            min_w = min_widths.get(m.module_type, 250.0)
            if rem_drift < 0:
                can_cut = max(0.0, m.width_mm - min_w)
                cut = min(can_cut, abs(rem_drift))
                if cut >= 10.0:
                    m.width_mm = round(m.width_mm - cut, 1)
                    rem_drift = round(rem_drift + cut, 1)
            else:
                m.width_mm = round(m.width_mm + rem_drift, 1)
                rem_drift = 0.0
        if abs(rem_drift) > 0.5:
            scale = updated.overall_width_mm / max(sum(m.width_mm for m in updated.modules), 1.0)
            for m in updated.modules:
                m.width_mm = max(250.0, round(m.width_mm * scale / 10.0) * 10.0)
            rem_final = round(updated.overall_width_mm - sum(m.width_mm for m in updated.modules), 1)
            updated.modules[-1].width_mm = round(updated.modules[-1].width_mm + rem_final, 1)
        changes.append(f"Cân chỉnh các khoang cho khớp tổng dài {int(updated.overall_width_mm)}mm")

    # Auto-sync Eurogold hardware codes to updated module widths so internal clearance always fits
    for m in updated.modules:
        w = m.width_mm
        if m.module_type == "sink":
            if w >= 800:
                m.hardware_code = "EPV9080"
                m.hardware_spec = "giá bát EPV9080 763×265×546 · cánh chia ngang lật ↑, pittong; dưới chậu: lọc nước + thùng rác"
            elif w >= 700:
                m.hardware_code = "EPV9070"
                m.hardware_spec = "giá bát EPV9070 663×265×546 · cánh lật ↑, pittong; dưới chậu: lọc nước + thùng rác"
        elif m.module_type == "pots_drawers":
            if w >= 700:
                m.hardware_code = "EPV6070"
                m.hardware_spec = "EPV6070 W664×490 · ngăn đũa 150 · đo lọt ≥664"
            elif w >= 600:
                m.hardware_code = "EPV6060"
                m.hardware_spec = "EPV6060 W564×490 · ngăn đũa 150 · đo lọt ≥564"
        elif m.module_type == "prep_knife" and w < 350:
            m.hardware_code = "EP30"
            m.hardware_spec = "260×475×455 — sát chậu"

    # Refresh title & subtitle to reflect new dimensions
    base_top = int(updated.plinth_height_mm + updated.lower_body_height_mm + updated.countertop_thickness_mm)
    w_fmt = f"{int(updated.overall_width_mm):,}".replace(",", ".")
    h_fmt = f"{int(updated.overall_height_mm):,}".replace(",", ".")
    updated.title = f"BẢN VẼ BỔ KỸ THUẬT TỦ BẾP DÀI {w_fmt} × CAO {h_fmt}"
    updated.subtitle = (
        f"Mặt đá {base_top} · khoảng giữa {int(updated.backsplash_height_mm)} · "
        f"tủ trên {int(updated.upper_height_mm)} · tủ kho {int(updated.loft_height_mm)} · "
        "cánh tay móc âm, không tay nắm · chưa khóa cắt"
    )
    return updated, changes


class DesignSessionManager:
    """Manages stateful v1 → v2 → v3 discussion (Mẫu 2) → Approval (Mẫu 1 + 3D SketchUp staging)."""

    def __init__(self, router: UnifiedLLMRouter, memory: MemoryStore) -> None:
        self.router = router
        self.memory = memory

    async def _llm_online(self) -> bool:
        return self.router.has_valid_cloud_key() or await self.router.is_ollama_online()

    def _load_golden_base(self, category: str, layout_shape: str = "I") -> tuple[ShopDrawingSpec, str, str]:
        """Return (base_spec, template_id, lessons_prompt) from locked Golden Template or category default."""
        if layout_shape == "I":
            locked = self.memory.get_locked_golden_template(category)
            if locked and locked.get("spec"):
                try:
                    spec = ShopDrawingSpec.model_validate(locked["spec"])
                    return spec, locked["template_id"], format_lessons_for_prompt(locked)
                except Exception:
                    pass
        default_spec = build_default_spec_for_category(category, layout_shape=layout_shape)
        locked_any = self.memory.get_locked_golden_template(category)
        tpl_id = locked_any["template_id"] if locked_any else ""
        lessons_p = format_lessons_for_prompt(locked_any) if locked_any else ""
        return default_spec, tpl_id, lessons_p

    async def start_session(
        self,
        prompt: str,
        chat_id: str = "default",
        image_paths: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Start a new stateful design discussion using the locked Golden Template → renders Mẫu 2 (v1)."""
        cat = infer_furniture_category(prompt)
        if cat == "general":
            cat = "kitchen_cabinet"
        low_p = prompt.lower()
        layout_shape = "I"
        if cat == "kitchen_cabinet":
            if any(k in low_p for k in ("chữ u", "chu u", "bếp u")):
                layout_shape = "U"
            elif any(k in low_p for k in ("đảo bếp", "dao bep", "bàn đảo", "ban dao")):
                layout_shape = "L_island"
            elif any(k in low_p for k in ("chữ l", "chu l", "bếp l", "góc l")):
                layout_shape = "L"
        base_spec, tpl_id, lessons_prompt = self._load_golden_base(cat, layout_shape=layout_shape)

        spec: Optional[ShopDrawingSpec] = None
        if await self._llm_online():
            try:
                hw_catalog = (BASE_DIR / "config" / "hardware_catalog.json").read_text(encoding="utf-8")[:2000]
                spec = await self.router.chat_structured(
                    agent_name="vision_qa" if image_paths else "orchestrator",
                    system_prompt=(
                        f"{PERSONA_MOC}\n"
                        "Lập phương án chia khoang sơ bộ (`ShopDrawingSpec`, đơn vị mm) dựa trên Kiểu mẫu gốc đã khóa để trình bày dạng Mẫu 2 (sơ đồ màu sắc) thảo luận cùng anh.\n"
                        f"{lessons_prompt}\n"
                        f"Phụ kiện tham chiếu:\n{hw_catalog}"
                    ),
                    user_prompt=f"Yêu cầu dự án mới: {prompt}\nKiểu mẫu nền:\n{json.dumps(base_spec.model_dump(), ensure_ascii=False)[:1800]}",
                    response_model=ShopDrawingSpec,
                    image_paths=image_paths,
                )
            except Exception:
                spec = None

        if spec is None or not spec.modules:
            spec, _ = _apply_deterministic_vietnamese_edits(base_spec, prompt)

        spec.version = 1
        spec.template_id = tpl_id
        # Ensure exact math
        math_res = verify_shop_drawing_math(spec)
        if not math_res["ok"] and spec.modules:
            spec, _ = _apply_deterministic_vietnamese_edits(spec, "")

        audit = audit_shop_drawing_engineering(spec)
        sid = f"ds_{uuid.uuid4().hex[:6]}"
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        m2_png = TMP_DIR / f"{sid}_v1_mau2.png"
        m2_files = render_concept_zoning_sheet(spec, png_path=m2_png)

        rec = self.memory.create_design_session(
            session_id=sid,
            chat_id=chat_id,
            category=spec.category,
            title=spec.title,
            spec=spec.model_dump(),
            template_id=tpl_id,
            mau2_png_path=m2_files["png_path"],
            initial_instruction=prompt,
        )
        return {
            "ok": True,
            "session_id": sid,
            "version": 1,
            "template_id": tpl_id,
            "mau2_png_path": m2_files["png_path"],
            "audit": audit,
            "spec": spec.model_dump(),
            "record": rec,
        }

    async def revise_session(
        self,
        session_id: str,
        user_instruction: str,
    ) -> dict[str, Any]:
        """Apply Boss's natural-language edits to an active session → renders Mẫu 2 (vN+1)."""
        cur = self.memory.get_design_session(session_id)
        if not cur:
            return {"ok": False, "error": f"Không tìm thấy phiên thảo luận `{session_id}`."}

        cur_spec = ShopDrawingSpec.model_validate(cur["spec"])
        new_ver = int(cur["version"]) + 1
        _, _, lessons_prompt = self._load_golden_base(cur["category"])

        revised_spec: Optional[ShopDrawingSpec] = None
        changes: list[str] = []

        if await self._llm_online():
            try:
                revised_spec = await self.router.chat_structured(
                    agent_name="orchestrator",
                    system_prompt=(
                        f"{PERSONA_MOC}\n"
                        "Chỉnh sửa `ShopDrawingSpec` hiện tại theo đúng yêu cầu mới của anh, giữ nguyên các khoang không bị yêu cầu đổi và đảm bảo tổng cộng dồn ngang/dọc chính xác 0mm sai số.\n"
                        f"{lessons_prompt}"
                    ),
                    user_prompt=(
                        f"Phương án hiện tại (v{cur['version']}):\n{json.dumps(cur_spec.model_dump(), ensure_ascii=False)}\n\n"
                        f"Yêu cầu chỉnh sửa của anh: {user_instruction}"
                    ),
                    response_model=ShopDrawingSpec,
                )
                changes = [f"Cập nhật theo yêu cầu: {user_instruction}"]
            except Exception:
                revised_spec = None

        if revised_spec is None or not revised_spec.modules:
            revised_spec, changes = _apply_deterministic_vietnamese_edits(cur_spec, user_instruction)

        revised_spec.version = new_ver
        math_res = verify_shop_drawing_math(revised_spec)
        if not math_res["ok"] and revised_spec.modules:
            revised_spec, bal_changes = _apply_deterministic_vietnamese_edits(revised_spec, "")
            changes.extend(bal_changes)

        audit = audit_shop_drawing_engineering(revised_spec)
        m2_png = TMP_DIR / f"{session_id}_v{new_ver}_mau2.png"
        m2_files = render_concept_zoning_sheet(revised_spec, png_path=m2_png)

        rec = self.memory.update_design_session(
            session_id=session_id,
            spec=revised_spec.model_dump(),
            version=new_ver,
            mau2_png_path=m2_files["png_path"],
            append_history={
                "version": new_ver,
                "instruction": user_instruction,
                "changes": changes,
                "mau2_png_path": m2_files["png_path"],
                "timestamp": datetime.now().isoformat(),
            },
        )
        return {
            "ok": True,
            "session_id": session_id,
            "version": new_ver,
            "changes": changes,
            "mau2_png_path": m2_files["png_path"],
            "audit": audit,
            "spec": revised_spec.model_dump(),
            "record": rec,
        }

    def approve_and_finalize_session(self, session_id: str) -> dict[str, Any]:
        """Lock an active design session → auto-render full Mẫu 1 (PNG + Vector PDF) + stage SketchUp 3D approval."""
        cur = self.memory.get_design_session(session_id)
        if not cur:
            return {"ok": False, "error": f"Không tìm thấy phiên thảo luận `{session_id}`."}

        spec = ShopDrawingSpec.model_validate(cur["spec"])
        spec.subtitle = spec.subtitle.replace("chưa khóa cắt", "ĐÃ CHỐT PHƯƠNG ÁN")
        math_res = verify_shop_drawing_math(spec)
        audit = audit_shop_drawing_engineering(spec)

        docs_dir = get_standards_docs_dir()
        m1_png = TMP_DIR / f"{session_id}_final_mau1.png"
        m1_pdf = docs_dir / f"{session_id}_final_mau1.pdf"
        m1_files = render_shop_drawing_sheet(spec, png_path=m1_png, pdf_path=m1_pdf)

        # Auto-generate CNC BOM / Cutlist CSV & preliminary cost estimate
        bom = generate_bom_and_cutlist(spec)
        bom_csv = export_bom_csv(bom, docs_dir / f"{session_id}_bom_cutlist.csv")
        bom_summary = format_bom_telegram_summary(bom)

        approval_id = f"shop_{session_id}"
        self.memory.save_approval(
            approval_id=approval_id,
            approval_type="build_shop_drawing",
            payload={"spec": spec.model_dump(), "math": math_res, "session_id": session_id, "bom_csv_path": bom_csv},
        )

        # Record any special user edits from v2+ as candidate lessons in notes
        learned_edits = [
            h.get("instruction", "")
            for h in cur.get("history", [])
            if int(h.get("version", 1)) > 1 and h.get("instruction")
        ]
        if learned_edits:
            self.memory.add_note(
                content=f"[Kinh nghiệm từ phiên chốt {session_id}] Anh đã tinh chỉnh: " + " ; ".join(learned_edits),
                source="design_session",
            )

        rec = self.memory.update_design_session(
            session_id=session_id,
            spec=spec.model_dump(),
            status="approved",
            mau1_png_path=m1_files["png_path"],
            mau1_pdf_path=m1_files.get("pdf_path", ""),
            approval_id=approval_id,
        )
        return {
            "ok": True,
            "session_id": session_id,
            "approval_id": approval_id,
            "mau1_png_path": m1_files["png_path"],
            "mau1_pdf_path": m1_files.get("pdf_path", ""),
            "bom": bom,
            "bom_csv_path": bom_csv,
            "bom_summary": bom_summary,
            "math": math_res,
            "audit": audit,
            "learned_edits": learned_edits,
            "spec": spec.model_dump(),
            "record": rec,
        }
