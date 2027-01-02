# TÀI LIỆU ĐẶC TẢ YÊU CẦU KỸ THUẬT (SRS) - PHIÊN BẢN 4.4 (BẢN ĐÓNG BĂNG TRIỂN KHAI)

**Tên dự án:** Hệ thống Tra cứu Biểu đồ Supply & Demand / Range Box Đa cặp & Bot Giao dịch Tự động CEX (Universal S&D + Range Scanner & CEX Auto-Trader)

**Phiên bản:** 4.4 (Bản Đóng Băng Cuối Cùng — Vá đủ Toán học Ròng, OTOCO/Fee Dust, Tách Ví Dự Án, SQLite Async & Kiến trúc 1 Chiều)

**Ngày cập nhật:** 19/12/2026

**Thư mục dự án:** `E:\Antigravity\3. Bot trade coin\`

**Trạng thái:** Đóng băng đặc tả — Sẵn sàng triển khai ngay Bước 1 trên Google Antigravity

---

## 0. TỔNG HỢP CÁC CHỐT CHẶN KỸ THUẬT & BẢN VÁ THỰC CHIẾN (v4.4)

Bản đặc tả v4.4 hợp nhất toàn bộ nền tảng v4.0–v4.3 và khóa chặt **12 chốt chặn cuối cùng** để hệ thống chạy ổn định từ Bước 1 (Scanner) đến Bước 3 (Live 24/7):

1. **Spot-First Execution Router:** Mặc định **Long/Mua chạy 100% SPOT** (không mất Funding Rate); **Short chạy FUTURES Isolated (`2x–3x`)** có bộ lọc Funding Rate quy chuẩn `24h` ($\text{Funding}_{24\text{h}} \ge -0.09\%$); Đảo cặp `ADA ↔ NIGHT` chạy 100% SPOT.
2. **Toán học Chỉ báo Chuẩn TradingView (v4.4):** Bắt buộc tính `ATR_14` và `ADX_14` theo **Wilder's RMA** (`ewm(alpha=1/14, adjust=False)`); `EMA_50` và `EMA_200` dùng `ewm(span=N, adjust=False)` (thuần `pandas/numpy`, không dùng `TA-Lib`/`pandas-ta`).
3. **Toán học Khối lượng Ròng, Scale Trần & Chống Thanh lý Sớm (v4.4):**
   * Mẫu số tính `Raw Size` tính phí vào theo `Entry` và phí ra + trượt giá SL theo `SL` (`Effective Risk Dist`).
   * Nhân `Quality Multiplier` (`1.0x / 0.75x / 0.5x`) vào **cả `Risk%` lẫn `Max_Alloc%`** để kèo yếu không ăn vốn ngang kèo Hạng S.
   * Bỏ `* Leverage` khỏi `Max Size` (tính theo **Notional**); khóa $\text{SL\%} \le \frac{0.65}{\text{Leverage}}$ (rộng hơn tự hạ đòn bẩy xuống `2x`/`1x`); OKX Futures bắt buộc chia `market['contractSize']`.
   * Tách rõ công thức giá hòa vốn sau phí cho cả 2 chiều `BE_long` và `BE_short`; chế độ `FIXED_BASE` dùng gốc $\min(\text{initial\_capital},\; \text{project\_equity})$.
4. **Lọc `Net R:R >= 1.8` & `Blended R:R`:** Tính sau phí Maker/Taker và trượt giá SL; hiển thị song song `TP2 R:R` và `Blended R:R` cho `SPLIT_TP`; tự fallback về `SINGLE_TP` nếu chân `40% < 1.2 * minNotional`.
5. **Binance Spot `OTOCO` + Vá Bụi phí (`Fee Dust`) & Lỗi `-2010` (v4.4):**
   * `SINGLE_TP` ưu tiên lệnh nguyên tử **`OTOCO` (`/api/v3/orderList/otoco`)**. Để tránh lỗi `-2010` mất SL khi không dùng BNB trừ phí, bắt buộc bật BNB (kèm cảnh báo số dư BNB thấp) **HOẶC** trừ sẵn phí vào nhánh OCO chờ: $\text{pendingQty} = \text{floor\_step}(\text{workingQty} \times (1 - \text{fee\_maker}))$.
   * `SPLIT_TP` và dời SL hòa vốn dùng `/api/v3/orderList/oco`, lưu `orderListId`, đệm `stopLimitPrice = stopPrice * (1 - 0.005)`, kiểm tra `fee.currency == base_currency` trước khi trừ phí vào coin.
   * Bắt lỗi `-2010` (`trigger immediately`) trên Spot và `-2021` trên Futures để đóng `MARKET` khẩn cấp; tự dựng lại OCO nếu bot crash ở trạng thái `OCO_REPLACING`.
6. **Vá `Partial Fill` khớp nhiều đợt & Ép `Isolated/Leverage` Futures (v4.4):**
   * Lưu `protected_qty` trong bảng `trades`: nếu `filled_qty - protected_qty >= minNotional` thì `Cancel-and-Replace` OCO cho tổng `filled_qty` (hoặc sau 60s khớp 1 phần $\ge \text{minNotional}$, hủy phần Limit dư rồi đặt 1 bộ OCO duy nhất).
   * Trước mọi lệnh Futures Entry, bắt buộc gọi `set_margin_mode('isolated', symbol)` (bỏ qua mã lỗi `-4046`) và `set_leverage(target_lev, symbol)`; khai báo `workingType` (`MARK_PRICE` cho `NIGHT`, `CONTRACT_PRICE` cho `BTC`/`ADA`).
7. **Quỹ Dự án Độc lập — Tách 2 Ngăn Tiền mặt & Phanh Lệch Sổ (v4.4):**
   * Mỗi dự án (`project_id`) mù hoàn toàn với tài khoản tổng; bảng `projects` tách riêng **`spot_usdt_available`** và **`futures_usdt_available`** (Long Spot chỉ kiểm ngăn Spot, Short Futures chỉ kiểm ngăn Futures).
   * Khóa độc quyền cặp coin trên cùng 1 API Key; `clientOrderId` chỉ chữ+số $\le 20$ ký tự (`P01S0042L1`); kéo thêm **Funding History** và quy đổi phí **BNB** vào `ledger_events` trước khi kiểm `Ledger Drift` (`> $1` hoặc `> 0.5%` $\rightarrow$ tự `PAUSED` + báo Topic 2).
   * `Circuit Breaker` chỉ đếm lệnh thua khi **`Net PnL <= -0.3R`**; có thêm **Global Account Cap** khóa rủi ro cộng dồn liên dự án.
8. **Chống Repaint, `Zone Merging` An toàn & Độ phẳng `Range Box`:**
   * `sd_engine.py`: Pivot `L=5, R=5` (`15m/1h`), `L=3, R=3` (`4h/1d/1w`); BOS `6–8 nến`; chỉ gộp vùng khi cả 2 có `touch_count <= 1`, sau đó tính lại `touch_count` và chấm điểm lại.
   * `range_engine.py`: Khóa độ phẳng ngang ($|\text{PH}_{\max} - \text{PH}_{\min}| \le 1.0 \times \text{ATR}_{14}$, $|\text{PL}_{\max} - \text{PL}_{\min}| \le 1.0 \times \text{ATR}_{14}$, chênh $\text{EMA}_{20}$ đầu–cuối $\le 1.5 \times \text{ATR}_{14}$); khóa biên `Freeze Box`; `BOX_DEVIATION` xác nhận trên khung nhỏ hơn 1 bậc; `Cycle Cap` (`4h`: 3 vòng, `1d`: 2 vòng).
   * Cặp tổng hợp `NIGHT/ADA` resample từ nến `15m` cho `4h` (`1h` cho `1d/1w`).
9. **Kiến trúc Phụ thuộc 1 Chiều & SQLite Async Không Khóa DB (v4.4):**
   * Luồng import 1 chiều: `config/` $\rightarrow$ `core/` *(thuần toán học, không I/O)* $\rightarrow$ `database/` & `data/` $\rightarrow$ `execution/`, `visualizer/`, `backtest/` $\rightarrow$ `telegram_ui/` $\rightarrow$ `main.py`.
   * Dùng **`SQLAlchemy 2.0 Async` + `aiosqlite`** (`WAL`, `busy_timeout=5000`, `foreign_keys=ON`). **Tuyệt đối không giữ DB session/transaction mở qua bất kỳ lời gọi mạng (`await`) nào.**
10. **Tương thích Bước 1 (`SCANNER_ONLY`) & Bảo vệ Telegram (v4.4):**
    * Cho phép `signals.project_id = NULL` khi chạy `SCANNER_ONLY` (ẩn nút đặt lệnh, chỉ hiện `[🔍 Xem MTF]`).
    * Mã hóa `callback_data <= 64 bytes` (`arm:42:s`), bắt lỗi vô hại `BadRequest: Message is not modified`, khóa `caption <= 950` ký tự, không dùng Topic `General`, khóa `ALLOWED_USER_IDS`.
11. **Thư viện 2026, WebSocket Watchdog & Tin sốc:**
    * `ccxt` (đã gồm `ccxt.pro`), `google-genai` (`GEMINI_MODEL` từ `.env`, Fail-Open + lịch cứng `macro_calendar.yaml`), `python-telegram-bot[job-queue]`, `pydantic-settings`, `pandas>=2.2,<3.0`, `numpy>=1.26,<2.0`.
    * `watch_tickers(symbols)` gộp 1 luồng/sàn + `ws_watchdog.py` (60s reconnect + REST 3s fallback) + `adjustForTimeDifference: True` (chống `-1021`).
12. **An toàn Vận hành 24/7 (v4.4):**
    * Bắt buộc có `.gitignore` chặn `config/config.env`, `data/*.db*`, `logs/`.
    * API Key CEX **cấm tuyệt đối** bật `Enable Withdrawals` và `Enable Internal Transfer`.
    * Ghi log bằng `RotatingFileHandler` (`10MB x 7 file`). Bước 1–2 chạy PC Windows (NSSM/Task Scheduler); Bước 3 Live khuyến nghị **VPS Linux Singapore IP tĩnh** (gắn IP Whitelist).

---

## 1. TỔNG QUAN & KIẾN TRÚC PHỤ THUỘC

* **Nguyên tắc cốt lõi:** Dùng AI làm kỹ sư, toàn bộ quyết định giao dịch dựa trên toán học định lượng minh bạch.
* **Kiến trúc Dual-Engine (`Regime Switch`) + Chu kỳ Vĩ mô 2 Mùa (`macro_regime.py`):**
  * **Bộ chuyển mạch Chu kỳ 4 năm (`BTC/USDT 1D EMA200`, xác nhận 3 ngày liên tiếp — kiểm định 8 năm `2019–2026`, `CAGR = +49.9%/năm`, `Calmar = 1.26`):**
    * **Mùa `BULL`:** `60%` vốn → Trend Core Spot (`BTC, ETH, BNB, SOL`) + `40%` vốn → Bot S&D.
    * **Mùa `BEAR / SIDEWAY`:** `0%` Trend Core (thoát sạch về USDT) + `80%` vốn → Bot S&D.
    * Hiển thị trạng thái chu kỳ trên đầu Radar (`/plan`, `07:30`/`20:00`), lệnh `/regime`, và tự động đẩy cảnh báo đỏ sang Topic 2 ngay khi chính thức chuyển mùa.
  * **Engine 1 — Supply & Demand (`sd_engine.py`):** Chuyên trị thị trường có xu hướng ($\text{ADX}_{14} \ge 20$), săn kèo `R:R` lớn (`1:3` đến `1:7+`).
  * **Engine 2 — Range Box (`range_engine.py`):** Chuyên trị vùng giá đi ngang sau biến động mạnh ($\text{ADX}_{14} < 20$ hoặc ADX dốc xuống từ $> 30$).
  * **Chống trùng lệnh:** Khóa cứng tối đa **1 vị thế mở / 1 cặp coin** để 2 Engine không bắn lệnh chồng chéo.
* **Luồng phụ thuộc 1 chiều (Chống Circular Import):**
  ```
  config/ ──► core/ (thuần toán học, Dataclass, không I/O)
                ├──► database/ & data/
                │       └──► execution/ · visualizer/ · backtest/
                │               └──► telegram_ui/ ──► main.py
  ```

---

## 2. PHẠM VI TÀI SẢN, RADAR ĐÓN ĐẦU & CẶP TỔNG HỢP

### 2.1. Hai lớp quản lý cặp giao dịch
1. **Core Watchlist (Giám sát ngầm 24/7):** Rổ Top thanh khoản đã qua kiểm định Walk-Forward 10 coin (`BTC/USDT`, `ETH/USDT`, `SOL/USDT`, `BNB/USDT`, `XRP/USDT`, `ADA/USDT`, `AVAX/USDT`, `SUI/USDT`, `DOGE/USDT`), `NIGHT/USDT` (`1w`, `1d`, `4h`, `1h`, `15m`) và `NIGHT/ADA`.
   * **Radar Đón đầu:** Quét song song 2 Engine vào `07:30` / `20:00` giờ VN, tức thì khi đóng nến `4h`/`1d` có vùng mới, hoặc khi gõ `/plan`.
   * **Bộ lọc:** S&D cách `Proximal` trong `1.5%–10%` (`4h/1d`: BTC `6%`, ETH/BNB `8%`, ADA/SOL/XRP/AVAX `10%`, SUI/DOGE `12%`, NIGHT `15%`) hoặc `1%–4%` (`1h`), **Tier 1 Core** hạng **S/A** (`>= 65đ`), **Tier 2 Tactical** (`4h` vùng tươi `touch=0` + `BOS` hạng **B+ `>= 58đ`**, `Quality Multiplier = 0.50x`, `risk_pct = 1.5%` cho nhóm Top coin — đã qua kiểm định 3 năm 290 lệnh, `PF = 1.36`, `MaxDD = 11.29%`, Walk-Forward OOS `133 lệnh, PF = 1.13`), $\text{Net R:R} \ge 2.5$ (`SINGLE_TP`, `sl_buffer = 0.35 ATR`); Radar Topic 1 hiển thị thêm mục **"👀 Vùng tiềm năng sát nút"** (chỉ quan sát, không gửi thẻ Topic 2). Range Box tắt ở chế độ tự động/Radar, giữ vẽ tham khảo khi tra cứu tay.
2. **Universal On-Demand:** Mọi cặp trên **Binance → OKX → Bybit → MEXC**; `symbol_resolver.py` cache `load_markets()` 6 giờ, tự ghép `USDT` và gợi ý mã gần đúng.

### 2.2. Cặp Chéo Tổng hợp (`Synthetic Cross Pair`)
* **Giá:** $R_t = \frac{\text{Price}(\text{BASE/USDT})_t}{\text{Price}(\text{QUOTE/USDT})_t}$ (`inner join` theo `timestamp`). Resample từ nến phụ **`15m` cho `4h`** (`1h` cho `1d/1w`; `5m` cho `1h`) để giữ râu quét thanh khoản thật.
* **Volume:** $\text{QuoteVol}_t = \min\big(\text{Vol}_{\text{BASE},t} \times \text{Close}_{\text{BASE},t},\; \text{Vol}_{\text{QUOTE},t} \times \text{Close}_{\text{QUOTE},t}\big)$ với $\text{SMA}_{20}(\text{QuoteVol}) > 0$.

---

## 3. ENGINE 1: SUPPLY & DEMAND (`sd_engine.py`)

Tính trên **nến đã đóng cửa**, chỉ báo chuẩn Wilder's RMA (`ATR_14`, `ADX_14`) và `EMA` (`50`, `200`).

* **Pivot (Non-Repainting):** `15m/1h` dùng $L=5, R=5$; `4h/1d/1w` dùng $L=3, R=3$. Xác nhận sau khi nến $i+R$ đóng.
* **BOS:** Đóng cửa vượt Last Confirmed Pivot High/Low trong vòng tối đa `6–8 nến` kể từ cụm Base.
* **HTF Trend:** Bullish ($\text{Close} > \text{EMA}_{200}$, $\text{EMA}_{50} > \text{EMA}_{200}$, $\text{ADX}_{14} \ge 20$); Bearish (ngược lại); Sideway (còn lại hoặc $\text{ADX}_{14} < 20$ $\rightarrow$ cho phép đánh 2 chiều tại biên S/A và bật Range Box).
* **Base & Impulse:** Base $1–3$ nến có thân $\le 0.6 \times \text{ATR}_{14}$; Impulse $1–2$ nến có tổng thân $\ge 1.5 \times \text{ATR}_{14}$, râu ngược $< 25\%$, Volume nến đầu $\ge 1.5 \times \text{SMA}_{20}$.
* **Gộp vùng An toàn (`Zone Merging`):** Loại vùng dày $> 2.5 \times \text{ATR}_{14}$ hoặc cũ $> 250$ nến. Chỉ gộp 2 vùng cùng chiều chồng lấn hoặc cách nhau $< 0.5 \times \text{ATR}_{14}$ khi **cả hai đều có `touch_count <= 1`**; sau khi gộp phải **tính lại `touch_count` và chấm điểm lại**.
* **Ma trận 100 điểm:** Độ tươi (`30đ`: 0 chạm = 30đ, 1 chạm = 15đ) + Impulse (`25đ`) + Cấu trúc (`25đ`: BOS +15đ, Flip +10đ) + Hợp lưu MTF (`20đ`: $\text{Overlap Ratio} \ge 0.50$). Phân hạng: **S (`80–100`)**, **A (`65–79`)**, **B (`45–64` — mốc TP1)**, **C (`< 45`)**.

---

## 4. ENGINE 2: RANGE BOX SAU BIẾN ĐỘNG (`range_engine.py`)

Chạy song song trên `4h` và `1d`, tự ưu tiên khi $\text{ADX}_{14} < 20$ hoặc ADX dốc xuống từ $> 30$.

* **Tiền đề (`Pre-Impulse`):** Trong `10–25` nến trước hộp có nhịp đẩy $\ge 4.0 \times \text{ATR}_{14\text{ (đầu sóng)}}$ **HOẶC** $\ge 10\%$ (`4h`) / $\ge 18\%$ (`1d`).
* **Xác nhận, Độ phẳng ngang & `Freeze Box`:** Tối thiểu `6–10` nến đi ngang, $\ge 2$ Pivot High và $\ge 2$ Pivot Low (`L=2, R=2`), $\ge 80\%$ thân nến nằm gọn trong hộp. Khóa độ phẳng: $|\text{PH}_{\max} - \text{PH}_{\min}| \le 1.0 \times \text{ATR}_{14}$, $|\text{PL}_{\max} - \text{PL}_{\min}| \le 1.0 \times \text{ATR}_{14}$, chênh $\text{EMA}_{20}$ đầu–cuối $\le 1.5 \times \text{ATR}_{14}$. Khóa cứng `Range High / Range Low` ngay khi xác nhận.
* **Lọc `%` Lãi khả quan:** `Box Width%` tối thiểu `4h`: `BTC >= 4.5%`, `ADA >= 7.0%`, `NIGHT >= 10.0%`; `1d`: `BTC >= 9.0%`, `ADA >= 14.0%`, `NIGHT >= 20.0%`. Lãi kỳ vọng riêng theo chiều lệnh $\ge 5\%$ (`4h`) / $\ge 10\%$ (`1d`) và $\text{Net R:R} \ge 1.8$.
* **Chế độ vào lệnh & Chống gãy hộp:**
  * `BOX_LIMIT`: `Entry` và `TP` cách biên $12\% \times \text{Box Height}$; `SL` ngoài biên $0.6 \times \text{ATR}_{14}$.
  * `BOX_DEVIATION` *(Khuyên dùng)*: Quét râu ra ngoài biên và **đóng nến quay vào hộp trên khung nhỏ hơn 1 bậc** (`1h` cho Box `4h`, `4h` cho Box `1d`); `SL` ngoài râu $+ 0.2 \times \text{ATR}$, `TP` tại $85\%$ cạnh đối diện.
  * `Cycle Cap`: Tối đa **3 vòng** (`4h`) / **2 vòng** (`1d`). Hủy hộp (`BROKEN`) khi nến đóng cửa vượt biên quá $0.5 \times \text{ATR}_{14}$.

---

## 5. QUẢN LÝ QUỸ THEO DỰ ÁN ĐỘC LẬP (`MULTI-PROJECT ISOLATED VAULT`)

### 5.1. Vòng đời Dự án & Luật Cách ly Vốn Tuyệt đối
Mỗi đợt cấp vốn là 1 dự án độc lập (`project_id`: `ACTIVE` $\rightarrow$ `PAUSED` $\rightarrow$ `CLOSING` $\rightarrow$ `ARCHIVED`), gồm 2 loại: **`USDT_TRADE`** (mặc định `75% SPOT` / `25% FUTURES Isolated 3x`) và **`COIN_ROTATOR`** (`ADA ↔ NIGHT`, 100% SPOT, `30% Core Hold` + 3 bậc `20%–25%–25%`, chờ $\ge 12\text{h}$, biên độ $\ge 6\%$, ADX `1d > 35` duyệt tay; ngủ đông `IDLE` nếu không có dự án `ACTIVE`).

* **Tách 2 ngăn tiền mặt & Cách ly tuyệt đối:** Dự án mù hoàn toàn với số dư tổng trên sàn. Bảng `projects` tách riêng **`spot_usdt_available`** và **`futures_usdt_available`**; hết tiền ở ngăn nào thì từ chối lệnh ở ngăn đó, **tuyệt đối không lấy tiền từ tài khoản chính hay dự án khác**.
* **Chế độ Lãi:** `COMPOUND` ($\text{Sizing Base} = \text{project\_equity}$) hoặc `FIXED_BASE` ($\text{Sizing Base} = \min(\text{initial\_capital},\; \text{project\_equity})$).
* **Khóa bẫy CEX & Hạch toán:** Khóa độc quyền cặp coin trên cùng 1 API Key (Bybit UTA ưu tiên Sub-account riêng); tách lô `project_lots` + `clientOrderId` ($\le 20$ ký tự chữ+số); vòng đối soát 60s kéo thêm **Funding History** & quy đổi phí **BNB** vào `ledger_events` trước khi kiểm `Ledger Drift` (`> $1` hoặc `> 0.5%` $\rightarrow$ tự `PAUSED` + báo đỏ Topic 2).

### 5.2. Công thức Phân bổ Vốn Ròng & Chống Thanh lý (`risk_manager.py`)

1. **Khối lượng Ròng có Scale Trần theo Chất lượng Kèo:**
   $$\text{Effective Risk\%} = \text{Base Risk\%} \times \text{Quality Multiplier}$$
   $$\text{Effective Max\_Alloc\%} = \text{Max\_Alloc\%} \times \text{Quality Multiplier}$$
   $$\text{Effective Risk Dist} = |\text{Entry} - \text{SL}| + \text{Entry} \times \text{fee}_{\text{in}} + \text{SL} \times (\text{fee}_{\text{out}} + \text{slippage}_{\text{SL}})$$
   $$\text{Raw Size} = \frac{\text{Sizing Base} \times \text{Effective Risk\%}}{\text{Effective Risk Dist}}, \qquad \text{Max Size} = \frac{\text{Sizing Base} \times \text{Effective Max\_Alloc\%}}{\text{Entry}}$$
   $$\text{Final Coin Size} = \min(\text{Raw Size},\; \text{Max Size})$$
   * **OKX Futures (`contractSize`):** $\text{Order Qty} = \text{round\_to\_step}\big(\frac{\text{Final Coin Size}}{\text{market['contractSize']}}\big)$.
   * **Tham số mặc định:** `BTC` (`Risk 1.0%`, `Max_Alloc 25%`); `ADA` (`Risk 1.0%`, `Max_Alloc 20%`); `NIGHT` (`Risk 0.5%`, `Max_Alloc 10%`).
   * **`Quality Multiplier`:** Hạng S / Box Deviation Vòng 1–2 (thuận HTF) = `1.0x`; Hạng A / Box Limit = `0.75x`; Box Vòng cuối hoặc ngược HTF = `0.5x`.
2. **Giá Hòa vốn Sau phí (2 chiều):**
   $$\text{BE}_{\text{long}} = \text{Entry} \times \frac{1 + \text{fee}_{\text{in}}}{1 - \text{fee}_{\text{out}}}, \qquad \text{BE}_{\text{short}} = \text{Entry} \times \frac{1 - \text{fee}_{\text{in}}}{1 + \text{fee}_{\text{out}}}$$
3. **Chống Thanh lý Futures & Giới hạn Toàn cục:**
   * Bắt buộc $\text{SL\%} \le \frac{0.65}{\text{Leverage}}$ (rộng hơn tự hạ đòn bẩy `2x`/`1x`); kiểm tra $\frac{\text{Final Coin Size} \times \text{Entry}}{\text{Leverage}} \le \text{futures\_usdt\_available}$.
   * *Cấp Dự án:* `Max Exposure <= 75%`, `Correlation Cap <= 2.0%`, `Circuit Breaker` khóa 24h khi lỗ ngày `3.0%` hoặc dính **3 lệnh liên tiếp có `Net PnL <= -0.3R`**.
   * *Cấp Tài khoản (`Global Account Cap`):* Khóa tổng rủi ro cùng chiều và lỗ ngày cộng dồn liên dự án.

---

## 6. KHỚP LỆNH THỰC CHIẾN, PHỤC HỒI & KIỂM ĐỊNH 2 TẦNG

* **Binance Spot:** `SINGLE_TP` dùng **`OTOCO`** (`/api/v3/orderList/otoco`) kèm BNB hoặc trừ sẵn `fee_maker` vào `pendingQty`; `SPLIT_TP` & dời SL dùng `/api/v3/orderList/oco` + lưu `orderListId` + đệm `stopLimitPrice = stopPrice * (1 - 0.005)`. Bắt lỗi `-2010` (`trigger immediately`) để bán `MARKET` khẩn cấp; tự dựng lại OCO nếu crash ở `OCO_REPLACING`.
* **Binance Futures:** Trước Entry luôn gọi `set_margin_mode('isolated', symbol)` (bỏ qua `-4046`) và `set_leverage(target_lev, symbol)`; khai báo `workingType` (`MARK_PRICE` cho `NIGHT`, `CONTRACT_PRICE` cho `BTC`/`ADA`); bắt `-2021` đóng `MARKET (reduceOnly=True)`.
* **Xử lý `Partial Fill`:** Lưu `protected_qty`; nếu `filled_qty - protected_qty >= minNotional` thì `Cancel-and-Replace` OCO cho tổng `filled_qty` (hoặc sau 60s khớp 1 phần $\ge \text{minNotional}$, hủy phần Limit dư rồi đặt 1 bộ OCO duy nhất).
* **Đồng bộ giờ, Watchdog & Tin sốc:** CCXT `adjustForTimeDifference: True`, `recvWindow: 10000`, gọi `load_time_difference()` mỗi 6h; `watch_tickers(symbols)` + `ws_watchdog.py` (60s reconnect + REST 3s); `news_guard.py` kết hợp lịch cứng `macro_calendar.yaml` và `google-genai` (Fail-Open có cảnh báo).
* **Backtest 2 Tầng (`src/backtest/`):**
  * *Tầng 1 (Single-Pair + Nến phụ LTF):* Tách phí Maker/Taker + Funding Rate; đối chiếu nến phụ `1h/15m` cho `BOX_DEVIATION` và `SPLIT_TP`. Chuẩn: $\ge 150$ lệnh, `PF >= 1.35`, `Max DD < 15%`.
  * *Tầng 2 (Multi-Pair Portfolio Replay):* Chạy đồng bộ thời gian cho cả `BTC / ADA / NIGHT` để kiểm chứng `Correlation Cap (2.0%)`, `Max Exposure (75%)` và `Circuit Breaker`. Tiếp nối bằng Walk-Forward, Monte Carlo 1.000 lần (`95% DD < 20%`) và Paper Trading (30–50 lệnh).

---

## 7. GIAO DIỆN TELEGRAM & SỔ TAY LỆNH NHANH

* **2 Topic riêng biệt (KHÔNG dùng `General`):** **Topic 1** (Tra cứu & Radar, tắt chuông) · **Topic 2** (Lệnh, Dự án & Quản trị, bật chuông).
* **Thẻ kèo:** `caption <= 950` ký tự, `callback_data <= 64 bytes` (`arm:42:s`), bắt `BadRequest: Message is not modified`. Ở chế độ `SCANNER_ONLY` (`signals.project_id = NULL`), ẩn nút đặt lệnh, chỉ hiện `[🔍 Xem MTF]`. Tối đa **1 kèo `ARMED` Long + 1 kèo `ARMED` Short** mỗi cặp, có `asyncio.Lock` và `Auto-Recall`.

| Nhóm | Cú pháp lệnh | Ví dụ | Chú thích chức năng |
| :--- | :--- | :--- | :--- |
| **Tra cứu (Topic 1)** | `?<coin>,<tf>` | `?btc,d1` · `?ada,4h` | Tra cứu `<coin>/USDT`, trả ảnh Dark Mode S&D + Range Box. |
| | `?<base>,<quote>,<tf>[,<sàn>]` | `?night,ada,d1` · `?kas,usdt,d1,mexc` | Tra cứu cặp chéo (tự dựng Synthetic Cross nếu cần) hoặc ép sàn. |
| | `?<coin>,mtf` | `?ada,mtf` · `?night,ada,mtf` | Ảnh ghép đa khung (`1w` + `1d` + `4h`) + Top 3 vùng S/A. |
| **Radar & Armed** | `/plan` · `/armed` · `/watchlist` | `/plan` | Quét tức thì Watchlist, xem/gỡ kèo `ARMED`, xem danh sách theo dõi. |
| **Dự án (Topic 2)** | `/projects` · `/new_project` | `/projects` | Xem tổng hợp dự án (Spot/Futures rảnh, ROI) hoặc tạo dự án mới. |
| | `/report <project_id>` | `/report PRJ_TEST_500` | Báo cáo thống kê riêng của dự án + ảnh **Equity Curve** / vs Buy & Hold. |
| | `/adjust_project <id> <loại> <số>` | `/adjust_project PRJ_Q1 topup 1000` | Ghi nhận nạp (`topup`) hoặc rút (`withdraw`) không làm méo ROI. |
| | `/reconcile` | `/reconcile` | Khớp lại Sổ cái Ảo sau cảnh báo `Ledger Drift`. |
| | `/pause_project <id>` · `/close_project <id>` | `/close_project PRJ_TEST_500` | Tạm dừng (`/resume_project`) hoặc chuyển `CLOSING` chờ chốt sổ `ARCHIVED`. |
| **Hệ thống (Topic 2)** | `/positions` · `/pnl` · `/status` | `/status` | Xem lệnh mở, PnL, sức khỏe Watchdog, đồng bộ giờ, `news_guard`, RAM. |
| | `/pause` · `/stop_all` · `/help` | `/help` | Tạm dừng toàn hệ thống (`/resume`), nút đỏ 2 lần xác nhận, sổ lệnh. |

---

## 8. CẤU TRÚC THƯ MỤC & LỘ TRÌNH 3 BƯỚC

```
E:\Antigravity\3. Bot trade coin\
├── .gitignore                    # Chặn config/config.env, data/*.db*, logs/
├── requirements.txt              # Chuẩn Python 3.11/3.12 (ccxt, pandas<3, numpy<2, aiosqlite, google-genai...)
├── config/
│   ├── settings.py               # pydantic-settings (API keys, OKX_PASSPHRASE, GEMINI_MODEL, ALLOWED_USER_IDS)
│   ├── config.env.example
│   ├── pairs.yaml                # Watchlist, ngưỡng % Box Width, workingType, default_tp_mode
│   ├── projects.yaml             # Mẫu Dự án & Global Account Cap
│   └── macro_calendar.yaml       # Lịch cứng CPI / FOMC / NFP (±60 phút)
├── docs/
│   └── tech-documentv4.4.md      # Đặc tả đóng băng v4.4 (Tệp này)
├── src/
│   ├── core/                     # Thuần toán học, không I/O: indicators, models, sd_engine, range_engine, project_manager, risk_manager, analytics
│   ├── database/                 # db_session (SQLAlchemy Async + aiosqlite), orm_models
│   ├── data/                     # symbol_resolver, cex_feed, ws_watchdog, downloader
│   ├── visualizer/               # chart_renderer (lookup, signal, equity_curve)
│   ├── backtest/                 # sd_backtester (2 tầng + LTF), validator (WF, Sensitivity, Monte Carlo)
│   ├── execution/                # execution_router, armed_manager, paper_cex, live_cex, pair_rotator, news_guard
│   ├── telegram_ui/              # command_parser, bot_handlers, formatters
│   └── main.py                   # Điểm khởi chạy duy nhất (RotatingFileHandler 10MBx7, boot ping Topic 2)
├── data/                         # historical/, sd_bot.db
├── logs/                         # bot.log (tự xoay vòng)
└── tests/                        # Unit test cho indicators, engines, risk_manager, parser
```

* **Bước 1 (Tuần 1 — `SCANNER_ONLY`):** `config/`, `core/` (`indicators`, `models`, `sd_engine`, `range_engine`), `data/` (`symbol_resolver`, `cex_feed`), `visualizer/`, `telegram_ui/`, `main.py`, `tests/`. *Nghiệm thu:* Ảnh `?btc,d1`, `?ada,4h`, `?night,ada,d1`, `?ada,mtf`, `/plan`, `/help` trả trong $\le 3\text{s}$; chạy nền 48h không tràn RAM; tự gửi Radar `07:30`/`20:00` đúng Topic 1.
* **Bước 2 (Tuần 2 — Backtest 2 Tầng):** `downloader.py`, `risk_manager.py`, `sd_backtester.py`, `validator.py`. *Nghiệm thu:* Đạt chuẩn `PF >= 1.35`, `Max DD < 15%`, Walk-Forward dương, Monte Carlo 95% `< 20%`.
* **Bước 3 (Tuần 3–4+ — Paper → Dự án Test `$500` → Live VPS):** `database/`, `project_manager.py`, `analytics.py`, `ws_watchdog.py`, `execution/`. Chạy Nấc 3A (Paper 30–50 lệnh) $\rightarrow$ Nấc 3B (`PRJ_TEST_500` bán tự động qua `Armed Queue`) $\rightarrow$ Nấc 3C (chuyển VPS Linux Singapore IP tĩnh + IP Whitelist, mở dự án chính thức).