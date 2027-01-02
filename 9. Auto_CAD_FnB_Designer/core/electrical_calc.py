"""Dynamic Kitchen Electrical Load Calculator (v2.0).

Automatically computes total kitchen electrical load (kW), design current (A),
and selects the appropriate main 3-phase MCCB & feeder cable spec based on the
actual equipment placed in the approved layout (matching T.K.B.V.T.C standards).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class ElectricalLoadItem:
    role: str
    name: str
    qty: int
    unit_kw: float
    total_kw: float
    phase: str  # "3P" or "1P"
    breaker_spec: str


@dataclass
class ElectricalSummary:
    items: List[ElectricalLoadItem] = field(default_factory=list)
    total_installed_kw: float = 0.0
    diversity_factor: float = 0.85
    demand_kw: float = 0.0
    design_current_a: float = 0.0
    mccb_rating_a: int = 63
    feeder_cable_spec: str = "4x16 + E10"
    panel_label: str = "TỦ ĐIỆN TỔNG KHU BẾP\nMCCB 3P 63A - CÁP 4x16 + E10"


# Standard equipment power ratings (kW) & individual breaker/cable specs per T.K.B.V.T.C PDF
EQUIPMENT_POWER_TABLE: Dict[str, Tuple[str, float, str, str]] = {
    # role: (display_name, kw_per_unit, phase, breaker_cable_spec)
    "NOI_CHAN": ("Nồi Chan phở điện", 9.0, "3P", "AT 3P 32A DÂY 4x6"),
    "NOI_CHAN_NOI": ("Nồi Chần phở điện", 6.0, "3P", "AT 3P 32A DÂY 4x6"),
    "BONE_POT": ("Nồi Xương hầm điện", 12.0, "3P", "AT 3P 40A DÂY 4x10"),
    "RICE_COOKER": ("Tủ cơm công nghiệp", 18.0, "3P", "AT 3P 50A DÂY 4x10"),
    "DISHWASHER_POSEIDON": ("Máy rửa bát POSEIDON", 6.5, "1P", "AT 2P 40A DÂY 3x6"),
    "DISHWASHER_ULTRA18": ("Máy rửa bát siêu âm 1m8", 4.5, "1P", "AT 2P 32A DÂY 3x4"),
    "DRYER_CABINET": ("Tủ sấy bát Newsun 1m2", 3.0, "1P", "AT 2P 20A DÂY 3x2.5"),
    "EXHAUST_FAN": ("Quạt hút mùi ly tâm 1100W", 1.1, "1P", "AT 2P 16A - DÂY Cu 3x2.5 mm2 - CÓ TIẾP ĐỊA"),
    "FREEZER": ("Tủ đông bếp", 0.6, "1P", "OC H400 (AT 1P 16A)"),
    "FRIDGE_KITCHEN": ("Tủ mát bếp", 0.4, "1P", "OC H400 (AT 1P 16A)"),
    "DRINK_FRIDGE": ("Tủ mát bán nước", 0.4, "1P", "OC H400 (AT 1P 16A)"),
    "KITCHEN_AUX": ("Chiếu sáng, quạt & ổ cắm phụ khu bếp", 1.5, "1P", "AT 1P 16A - DÂY 2x2.5"),
}

# Standard 3-phase MCCB ladder -> feeder cable specification
MCCB_LADDER: List[Tuple[int, str]] = [
    (63, "4x16 + E10"),
    (80, "4x25 + E16"),
    (100, "4x25 + E16"),
    (125, "3x35+1x25 (HOẶC 4x35) + E16"),
    (160, "3x50+1x35 + E25"),
    (200, "3x70+1x50 + E35"),
    (250, "3x95+1x50 + E50"),
]


def calculate_kitchen_electrical_load(
    equipment_counts: Dict[str, int],
    diversity_factor: float = 0.85,
    power_factor: float = 0.92,
    safety_margin: float = 1.25,
) -> ElectricalSummary:
    """Compute kitchen electrical load & select main 3P MCCB + feeder cable."""
    load_items: List[ElectricalLoadItem] = []
    total_3p_kw = 0.0
    total_1p_kw = 0.0

    for role, qty in equipment_counts.items():
        if qty <= 0 or role not in EQUIPMENT_POWER_TABLE:
            continue
        name, unit_kw, phase, spec = EQUIPMENT_POWER_TABLE[role]
        sub_kw = round(unit_kw * qty, 2)
        load_items.append(
            ElectricalLoadItem(
                role=role,
                name=name,
                qty=qty,
                unit_kw=unit_kw,
                total_kw=sub_kw,
                phase=phase,
                breaker_spec=spec,
            )
        )
        if phase == "3P":
            total_3p_kw += sub_kw
        else:
            total_1p_kw += sub_kw

    # Always include kitchen lighting/fan/aux if any cooking/washing equipment exists
    if load_items and "KITCHEN_AUX" not in equipment_counts:
        name, unit_kw, phase, spec = EQUIPMENT_POWER_TABLE["KITCHEN_AUX"]
        load_items.append(
            ElectricalLoadItem(
                role="KITCHEN_AUX",
                name=name,
                qty=1,
                unit_kw=unit_kw,
                total_kw=unit_kw,
                phase=phase,
                breaker_spec=spec,
            )
        )
        total_1p_kw += unit_kw

    total_installed = round(total_3p_kw + total_1p_kw, 2)
    demand_kw = round(total_installed * diversity_factor, 2)

    # Account for slight 1-phase imbalance (+10% on 1P loads) when sizing 3P main breaker
    effective_3p_kw = (total_3p_kw + total_1p_kw * 1.15) * diversity_factor
    design_current_a = round(
        (effective_3p_kw * 1000.0) / (math.sqrt(3.0) * 380.0 * power_factor), 1
    )
    required_breaker_a = design_current_a * safety_margin

    selected_mccb = MCCB_LADDER[-1][0]
    selected_cable = MCCB_LADDER[-1][1]
    for rating, cable in MCCB_LADDER:
        if rating >= required_breaker_a:
            selected_mccb = rating
            selected_cable = cable
            break

    panel_label = (
        f"TỦ ĐIỆN TỔNG KHU BẾP\\P"
        f"MCCB 3P {selected_mccb}A - CÁP {selected_cable}\\P"
        f"(Pđặt={total_installed:.1f}kW | Ptt={demand_kw:.1f}kW | Itt={design_current_a:.1f}A)"
    )

    return ElectricalSummary(
        items=load_items,
        total_installed_kw=total_installed,
        diversity_factor=diversity_factor,
        demand_kw=demand_kw,
        design_current_a=design_current_a,
        mccb_rating_a=selected_mccb,
        feeder_cable_spec=selected_cable,
        panel_label=panel_label,
    )
