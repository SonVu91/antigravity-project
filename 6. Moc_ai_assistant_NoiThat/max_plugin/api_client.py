"""HTTP Client thuần urllib.request và QThread Worker cho Plugin 3ds Max 2023.

TUYỆT ĐỐI KHÔNG import pymxs hay thư viện ngoài (chỉ Python 3.9 stdlib + PySide2 có guard).
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

try:
    from PySide2 import QtCore  # type: ignore
except ImportError:
    QtCore = None  # type: ignore


_JSON_HEADERS: Dict[str, str] = {
    "Content-Type": "application/json; charset=utf-8",
    "Accept": "application/json",
}


def _extract_http_error_detail(exc: urllib.error.HTTPError) -> str:
    """Bóc thông điệp lỗi rõ ràng từ body phản hồi HTTP (ưu tiên khóa JSON 'detail')."""
    raw_body = ""
    try:
        raw_bytes = exc.read()
        if isinstance(raw_bytes, bytes):
            raw_body = raw_bytes.decode("utf-8", errors="replace").strip()
        elif raw_bytes is not None:
            raw_body = str(raw_bytes).strip()
    except Exception:
        raw_body = ""

    if raw_body:
        try:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict) and "detail" in parsed:
                detail = parsed["detail"]
                if isinstance(detail, str):
                    return detail
                return json.dumps(detail, ensure_ascii=False)
        except Exception:
            pass
        return raw_body

    return str(getattr(exc, "reason", "Lỗi HTTP không xác định"))


def _execute_json_request(
    request: urllib.request.Request,
    timeout: float,
) -> Dict[str, Any]:
    """Thực thi HTTP request và giải mã JSON response bằng urllib.request."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            raw = resp.read()
            text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    except urllib.error.HTTPError as exc:
        detail = _extract_http_error_detail(exc)
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise RuntimeError(
            f"Không thể kết nối máy chủ MỘC ({exc}). "
            "Hãy kiểm tra đã chạy start_builder.bat trên cổng :8000 hay chưa."
        ) from exc

    try:
        data = json.loads(text)
    except Exception as exc:
        raise RuntimeError(f"Phản hồi từ máy chủ MỘC không phải JSON hợp lệ: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Phản hồi JSON từ máy chủ MỘC phải là đối tượng (dict).")
    return data


def http_get_json(url: str, timeout: float = 10.0) -> Dict[str, Any]:
    """Gửi HTTP GET nhận JSON bằng urllib.request (Python 3.9 stdlib)."""
    req = urllib.request.Request(
        url=url,
        headers=dict(_JSON_HEADERS),
        method="GET",
    )
    return _execute_json_request(req, timeout=timeout)


def http_post_json(
    url: str,
    payload: Dict[str, Any],
    timeout: float = 30.0,
) -> Dict[str, Any]:
    """Gửi HTTP POST JSON bằng urllib.request (Python 3.9 stdlib)."""
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=body_bytes,
        headers=dict(_JSON_HEADERS),
        method="POST",
    )
    return _execute_json_request(req, timeout=timeout)


if QtCore is not None:

    class ApiWorker(QtCore.QThread):
        """QThread nền gọi HTTP API — tách biệt 100% khỏi pymxs Main Thread."""

        finished_ok = QtCore.Signal(dict)
        failed = QtCore.Signal(str)

        def __init__(
            self,
            method: str,
            url: str,
            payload: Optional[Dict[str, Any]] = None,
            timeout: float = 30.0,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self._method = method.strip().upper()
            self._url = url
            self._payload = payload
            self._timeout = float(timeout)
            self._cancelled = False

        def cancel(self) -> None:
            """Đánh dấu hủy an toàn để không phát Signal khi đóng panel hoặc hủy tác vụ."""
            self._cancelled = True
            self.requestInterruption()

        def _should_emit(self) -> bool:
            return (not self._cancelled) and (not self.isInterruptionRequested())

        def run(self) -> None:
            try:
                if self._method == "GET":
                    data = http_get_json(self._url, timeout=self._timeout)
                elif self._method == "POST":
                    data = http_post_json(
                        self._url,
                        payload=self._payload or {},
                        timeout=self._timeout,
                    )
                else:
                    raise ValueError(f"Phương thức HTTP không được hỗ trợ: {self._method}")
            except Exception as exc:
                if self._should_emit():
                    self.failed.emit(str(exc))
                return

            if self._should_emit():
                self.finished_ok.emit(data)

else:
    ApiWorker = None  # type: ignore
