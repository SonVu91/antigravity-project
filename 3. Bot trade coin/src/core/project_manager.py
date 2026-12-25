"""Lõi quản lý quỹ dự án cách ly thuần toán học theo đặc tả v4.4 (không I/O)."""
from __future__ import annotations

from dataclasses import dataclass, replace

VALID_PROJECT_TYPES = ("USDT_TRADE", "COIN_ROTATOR")
VALID_STATUSES = ("ACTIVE", "PAUSED", "CLOSING", "ARCHIVED")
VALID_BUCKETS = ("SPOT", "FUTURES")
VALID_COMPOUND_MODES = ("COMPOUND", "FIXED_BASE")
ACTIVE_TRADE_STATUSES = ("OPEN", "PARTIAL", "OCO_REPLACING")
INITIAL_CAPITAL_NOTE = "INITIAL_CAPITAL"

_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "ACTIVE": {"PAUSED", "CLOSING"},
    "PAUSED": {"ACTIVE", "CLOSING"},
    "CLOSING": {"ARCHIVED"},
    "ARCHIVED": set(),
}


@dataclass
class ProjectState:
    """Trạng thái tài chính cốt lõi của một dự án độc lập (tách 2 ngăn Spot/Futures)."""

    id: str
    name: str
    project_type: str
    status: str
    compound_mode: str
    initial_capital: float
    spot_usdt_available: float
    futures_usdt_available: float
    spot_ratio: float
    futures_ratio: float
    exchange: str = "binance"
    is_paper: bool = True

    @property
    def total_available_usdt(self) -> float:
        return self.spot_usdt_available + self.futures_usdt_available


@dataclass
class LedgerDelta:
    """Biến động sổ cái thuần cần ghi nhận xuống tầng persistence."""

    project_id: str
    event_type: str
    bucket: str
    amount_usdt: float
    note: str = ""


@dataclass
class DriftCheckResult:
    """Kết quả kiểm tra lệch sổ cái (Ledger Drift)."""

    drifted: bool
    diff_usdt: float
    diff_pct: float
    should_pause: bool
    reason: str


def _validate_bucket(state: ProjectState, bucket: str) -> str:
    bucket_norm = bucket.strip().upper()
    if bucket_norm not in VALID_BUCKETS:
        raise ValueError(f"Invalid bucket: {bucket!r}. Expected one of {VALID_BUCKETS}.")
    if state.project_type == "COIN_ROTATOR" and bucket_norm == "FUTURES":
        raise ValueError("COIN_ROTATOR project does not allow FUTURES bucket operations.")
    return bucket_norm


def create_project_state(
    project_id: str,
    name: str,
    initial_capital: float,
    project_type: str = "USDT_TRADE",
    compound_mode: str = "COMPOUND",
    spot_ratio: float = 0.75,
    futures_ratio: float = 0.25,
    exchange: str = "binance",
    is_paper: bool = True,
) -> ProjectState:
    """Khởi tạo trạng thái dự án và phân bổ vốn ban đầu vào 2 ngăn Spot/Futures."""
    if not project_id or not project_id.strip():
        raise ValueError("project_id must be a non-empty string.")
    if not name or not name.strip():
        raise ValueError("name must be a non-empty string.")
    if initial_capital <= 0.0:
        raise ValueError("initial_capital must be strictly positive.")

    ptype = project_type.strip().upper()
    if ptype not in VALID_PROJECT_TYPES:
        raise ValueError(
            f"Invalid project_type: {project_type!r}. Expected one of {VALID_PROJECT_TYPES}."
        )

    cmode = compound_mode.strip().upper()
    if cmode not in VALID_COMPOUND_MODES:
        raise ValueError(
            f"Invalid compound_mode: {compound_mode!r}. Expected one of {VALID_COMPOUND_MODES}."
        )

    if ptype == "COIN_ROTATOR":
        resolved_spot_ratio = 1.0
        resolved_futures_ratio = 0.0
    else:
        if spot_ratio < 0.0 or futures_ratio < 0.0:
            raise ValueError("spot_ratio and futures_ratio must be >= 0.")
        if abs((spot_ratio + futures_ratio) - 1.0) > 1e-6:
            raise ValueError("spot_ratio + futures_ratio must equal 1.0.")
        resolved_spot_ratio = float(spot_ratio)
        resolved_futures_ratio = float(futures_ratio)

    capital = float(initial_capital)
    return ProjectState(
        id=project_id.strip(),
        name=name.strip(),
        project_type=ptype,
        status="ACTIVE",
        compound_mode=cmode,
        initial_capital=capital,
        spot_usdt_available=capital * resolved_spot_ratio,
        futures_usdt_available=capital * resolved_futures_ratio,
        spot_ratio=resolved_spot_ratio,
        futures_ratio=resolved_futures_ratio,
        exchange=exchange.strip().lower() if exchange else "binance",
        is_paper=bool(is_paper),
    )


def transition_status(
    state: ProjectState,
    target_status: str,
    open_trades_count: int = 0,
) -> ProjectState:
    """Chuyển trạng thái vòng đời dự án theo luật ACTIVE -> PAUSED -> CLOSING -> ARCHIVED."""
    current = state.status.strip().upper()
    target = target_status.strip().upper()

    if current not in VALID_STATUSES:
        raise ValueError(f"Invalid current status: {state.status!r}.")
    if target not in VALID_STATUSES:
        raise ValueError(f"Invalid target status: {target_status!r}.")
    if open_trades_count < 0:
        raise ValueError("open_trades_count must be >= 0.")

    allowed = _ALLOWED_TRANSITIONS[current]
    if target not in allowed:
        raise ValueError(f"Transition {current} -> {target} is not allowed.")

    if target == "ARCHIVED" and open_trades_count > 0:
        raise ValueError(
            f"Cannot transition to ARCHIVED while {open_trades_count} open trade(s) remain."
        )

    return replace(state, status=target)


def apply_cash_adjustment(
    state: ProjectState,
    action: str,
    bucket: str,
    amount_usdt: float,
    note: str = "",
) -> tuple[ProjectState, LedgerDelta]:
    """Ghi nhận nạp (TOPUP) hoặc rút (WITHDRAW) vào đúng ngăn tiền mặt cách ly."""
    action_norm = action.strip().upper()
    if action_norm not in ("TOPUP", "WITHDRAW"):
        raise ValueError(f"Invalid action: {action!r}. Expected 'TOPUP' or 'WITHDRAW'.")
    if amount_usdt <= 0.0:
        raise ValueError("amount_usdt must be strictly positive.")

    bucket_norm = _validate_bucket(state, bucket)
    amount = float(amount_usdt)

    if bucket_norm == "SPOT":
        available = state.spot_usdt_available
        if action_norm == "WITHDRAW":
            if amount > available + 1e-12:
                raise ValueError(
                    f"Insufficient SPOT balance: requested {amount:.4f}, available {available:.4f}."
                )
            new_balance = max(0.0, available - amount)
            signed_amount = -amount
        else:
            new_balance = available + amount
            signed_amount = amount
        new_state = replace(state, spot_usdt_available=new_balance)
    else:
        available = state.futures_usdt_available
        if action_norm == "WITHDRAW":
            if amount > available + 1e-12:
                raise ValueError(
                    f"Insufficient FUTURES balance: requested {amount:.4f}, available {available:.4f}."
                )
            new_balance = max(0.0, available - amount)
            signed_amount = -amount
        else:
            new_balance = available + amount
            signed_amount = amount
        new_state = replace(state, futures_usdt_available=new_balance)

    delta = LedgerDelta(
        project_id=state.id,
        event_type=action_norm,
        bucket=bucket_norm,
        amount_usdt=signed_amount,
        note=note,
    )
    return new_state, delta


def reserve_bucket_funds(
    state: ProjectState,
    bucket: str,
    amount_usdt: float,
) -> ProjectState:
    """Tạm giữ vốn cho một lệnh mới trong đúng ngăn tiền mặt (chỉ khi dự án ACTIVE)."""
    if state.status != "ACTIVE":
        raise ValueError(f"Cannot reserve funds when project status is {state.status!r}.")
    if amount_usdt <= 0.0:
        raise ValueError("amount_usdt must be strictly positive.")

    bucket_norm = _validate_bucket(state, bucket)
    amount = float(amount_usdt)

    if bucket_norm == "SPOT":
        if amount > state.spot_usdt_available + 1e-12:
            raise ValueError(
                f"Insufficient SPOT balance to reserve: requested {amount:.4f}, "
                f"available {state.spot_usdt_available:.4f}."
            )
        return replace(state, spot_usdt_available=max(0.0, state.spot_usdt_available - amount))

    if amount > state.futures_usdt_available + 1e-12:
        raise ValueError(
            f"Insufficient FUTURES balance to reserve: requested {amount:.4f}, "
            f"available {state.futures_usdt_available:.4f}."
        )
    return replace(state, futures_usdt_available=max(0.0, state.futures_usdt_available - amount))


def settle_bucket_funds(
    state: ProjectState,
    bucket: str,
    released_principal: float,
    realized_pnl: float,
    fees_usdt: float = 0.0,
    funding_usdt: float = 0.0,
) -> ProjectState:
    """Hoàn vốn gốc + PnL ròng sau phí và funding về đúng ngăn tiền mặt, chặn sàn >= 0."""
    if released_principal < 0.0:
        raise ValueError("released_principal must be >= 0.")
    if fees_usdt < 0.0:
        raise ValueError("fees_usdt must be >= 0.")

    bucket_norm = _validate_bucket(state, bucket)
    net_delta = float(released_principal) + float(realized_pnl) - float(fees_usdt) - float(funding_usdt)

    if bucket_norm == "SPOT":
        return replace(state, spot_usdt_available=max(0.0, state.spot_usdt_available + net_delta))
    return replace(state, futures_usdt_available=max(0.0, state.futures_usdt_available + net_delta))


def compute_updated_lot(
    current_qty: float,
    current_avg_cost: float,
    side: str,
    fill_qty: float,
    fill_price: float,
) -> tuple[float, float]:
    """Cập nhật số lượng và giá vốn bình quân gia quyền cho lô tài sản tách biệt."""
    if current_qty < 0.0:
        raise ValueError("current_qty must be >= 0.")
    if current_avg_cost < 0.0:
        raise ValueError("current_avg_cost must be >= 0.")
    if fill_qty <= 0.0:
        raise ValueError("fill_qty must be strictly positive.")
    if fill_price < 0.0:
        raise ValueError("fill_price must be >= 0.")

    side_norm = side.strip().lower()
    if side_norm == "buy":
        new_qty = float(current_qty) + float(fill_qty)
        total_cost = float(current_qty) * float(current_avg_cost) + float(fill_qty) * float(fill_price)
        new_avg_cost = total_cost / new_qty if new_qty > 0.0 else 0.0
        return new_qty, new_avg_cost

    if side_norm == "sell":
        if fill_qty > current_qty + 1e-12:
            raise ValueError(
                f"Cannot sell {fill_qty} when current lot quantity is {current_qty}."
            )
        new_qty = float(current_qty) - float(fill_qty)
        if new_qty <= 1e-12:
            return 0.0, 0.0
        return new_qty, float(current_avg_cost)

    raise ValueError(f"Invalid side: {side!r}. Expected 'buy' or 'sell'.")


def check_ledger_drift(
    expected_usdt: float,
    actual_usdt: float,
    abs_threshold: float = 1.0,
    rel_threshold: float = 0.005,
) -> DriftCheckResult:
    """Kiểm tra lệch sổ cái ảo so với số dư thực tế (ngưỡng > $1 hoặc > 0.5% -> PAUSED)."""
    diff_usdt = float(actual_usdt) - float(expected_usdt)
    abs_diff = abs(diff_usdt)
    diff_pct = abs_diff / max(abs(float(expected_usdt)), 1e-9)

    abs_exceeded = abs_diff > abs_threshold
    rel_exceeded = diff_pct > rel_threshold
    drifted = abs_exceeded or rel_exceeded

    if drifted:
        reasons: list[str] = []
        if abs_exceeded:
            reasons.append(f"abs_diff=${abs_diff:.4f} > ${abs_threshold:.4f}")
        if rel_exceeded:
            reasons.append(f"diff_pct={diff_pct * 100.0:.3f}% > {rel_threshold * 100.0:.3f}%")
        reason = "Ledger drift detected: " + "; ".join(reasons)
    else:
        reason = "OK"

    return DriftCheckResult(
        drifted=drifted,
        diff_usdt=diff_usdt,
        diff_pct=diff_pct,
        should_pause=drifted,
        reason=reason,
    )
