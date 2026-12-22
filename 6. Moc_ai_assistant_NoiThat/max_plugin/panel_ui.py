"""UI Panel PySide2 Singleton gắn GetQMaxMainWindow() cho 3ds Max 2023.

Thuần Python 3.9 stdlib + nội bộ max_plugin.* + PySide2 / qtmax / pymxs có guard.
Main Thread chỉ chạy pymxs; mọi lời gọi HTTP chạy trên QThread (ApiWorker).
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from max_plugin.api_client import ApiWorker
from max_plugin.appdata_codec import (
    check_sync_drift,
    ensure_unique_cabinet_root,
    load_node_appdata,
)
from max_plugin.elevation_view import ElevationView
from max_plugin.max_builder import build_compiled_cabinet, read_box_input
from max_plugin.smart_resize import measure_nodes_bbox, smart_resize_nodes

try:
    from PySide2 import QtCore, QtWidgets  # type: ignore
except ImportError:
    QtCore = None  # type: ignore
    QtWidgets = None  # type: ignore

try:
    import qtmax  # type: ignore
except ImportError:
    qtmax = None  # type: ignore

try:
    import pymxs  # type: ignore
except ImportError:
    pymxs = None  # type: ignore


DEFAULT_SERVER_URL: str = "http://127.0.0.1:8000"
_PANEL_INSTANCE: Any = None
_ALLOWED_REF_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_EXT_TO_MIME: Dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
_MAX_REF_IMAGE_BYTES: int = 10 * 1024 * 1024


def encode_reference_image(file_path: str) -> Tuple[str, str]:
    """Đọc ảnh mẫu (.jpg/.jpeg/.png/.webp, <= 10MB) và trả về (base64_ascii, mime_type)."""
    path = Path(str(file_path))
    if not path.is_file():
        raise ValueError(f"Không tìm thấy tệp ảnh mẫu: '{file_path}'.")

    ext = path.suffix.lower()
    if ext not in _ALLOWED_REF_IMAGE_EXTS:
        raise ValueError(
            f"Định dạng ảnh '{ext or '(không có)'}' không được hỗ trợ. "
            "Chỉ chấp nhận .jpg, .jpeg, .png, .webp."
        )

    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Tệp ảnh mẫu rỗng (0 byte).")
    if size_bytes > _MAX_REF_IMAGE_BYTES:
        raise ValueError(
            f"Ảnh mẫu quá lớn ({size_bytes / (1024 * 1024):.1f} MB). Giới hạn tối đa là 10 MB."
        )

    raw_bytes = path.read_bytes()
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    mime_type = _EXT_TO_MIME.get(ext, "image/jpeg")
    return encoded, mime_type


def can_build_compiled(
    compiled: Optional[Dict[str, Any]],
    confirmed_codes: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    """Kiểm tra điều kiện dựng 3ds Max theo trạng thái kiểm toán 3 cấp."""
    if compiled is None:
        return False, "Chưa có dữ liệu thiết kế để dựng."

    audit = compiled.get("audit_report") or {}
    status = str(audit.get("status", "OK")).upper()
    if status == "BLOCK":
        return False, "Bị chặn bởi lỗi Đỏ (BLOCK). Hãy sửa thông số trước khi dựng."

    pending = compiled.get("pending_confirmations") or []
    confirmed_set = set(confirmed_codes or [])
    unconfirmed = [code for code in pending if code not in confirmed_set]
    if unconfirmed:
        return False, "Còn mục cảnh báo Cam (CONFIRM_REQUIRED) chưa được xác nhận."

    return True, "Sẵn sàng dựng vào 3ds Max."


def _get_max_runtime() -> Any:
    if pymxs is None:
        raise RuntimeError("pymxs không khả dụng ngoài môi trường 3ds Max 2023.")
    return pymxs.runtime


def _is_qt_widget_alive(widget: Any) -> bool:
    if widget is None:
        return False
    try:
        widget.isVisible()
        return True
    except RuntimeError:
        return False


if QtWidgets is not None and QtCore is not None:

    class MocBuilderPanel(QtWidgets.QDialog):
        """Bảng điều khiển MỘC 3ds Max 2023 & Corona 9 Builder (Singleton)."""

        def __init__(
            self,
            server_url: str = DEFAULT_SERVER_URL,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self.setWindowTitle("MỘC — 3ds Max 2023 & Corona 9 Builder (v5.5.1)")
            self.setMinimumSize(960, 780)

            self._current_spec: Optional[Dict[str, Any]] = None
            self._current_compiled: Optional[Dict[str, Any]] = None
            self._editing_root_node: Any = None
            self._active_workers: List[Any] = []
            self._confirm_checkboxes: Dict[str, Any] = {}
            self._ref_image_base64: Optional[str] = None
            self._ref_image_mime: str = "image/jpeg"
            self._resize_source_nodes: List[Any] = []

            self._build_ui(server_url)

        def _build_ui(self, server_url: str) -> None:
            root_layout = QtWidgets.QVBoxLayout(self)

            self.main_tabs = QtWidgets.QTabWidget(self)
            root_layout.addWidget(self.main_tabs, 1)

            self.status_label = QtWidgets.QLabel("Chưa kiểm tra kết nối")
            root_layout.addWidget(self.status_label)

            # ===== TAB 1: Tủ Áo Tham Số & AI =====
            tab_wardrobe = QtWidgets.QWidget(self)
            tab1_layout = QtWidgets.QVBoxLayout(tab_wardrobe)

            # 1. Thanh kết nối Server
            conn_group = QtWidgets.QGroupBox("Kết nối MỘC API Server")
            conn_layout = QtWidgets.QHBoxLayout(conn_group)

            self.server_url_input = QtWidgets.QLineEdit(server_url)
            self.btn_health = QtWidgets.QPushButton("Kiểm tra Server")
            self.btn_health.clicked.connect(self._on_check_health)

            self.factory_profile_combo = QtWidgets.QComboBox()
            self.factory_profile_combo.addItem("xuong_mac_dinh")

            conn_layout.addWidget(QtWidgets.QLabel("URL:"))
            conn_layout.addWidget(self.server_url_input, 2)
            conn_layout.addWidget(self.btn_health)
            conn_layout.addWidget(QtWidgets.QLabel("Xưởng:"))
            conn_layout.addWidget(self.factory_profile_combo, 1)
            tab1_layout.addWidget(conn_group)

            # 2. Thông số tủ áo & mô tả AI
            param_group = QtWidgets.QGroupBox("Thông số Tủ Áo & Yêu cầu AI")
            param_grid = QtWidgets.QGridLayout(param_group)

            self.door_type_combo = QtWidgets.QComboBox()
            self.door_type_combo.addItems(["HINGED", "SLIDING"])

            self.room_name_input = QtWidgets.QLineEdit("PN_MASTER")

            self.left_filler_spin = QtWidgets.QDoubleSpinBox()
            self.left_filler_spin.setRange(0.0, 500.0)
            self.left_filler_spin.setSuffix(" mm")
            self.left_filler_spin.setValue(0.0)

            self.right_filler_spin = QtWidgets.QDoubleSpinBox()
            self.right_filler_spin.setRange(0.0, 500.0)
            self.right_filler_spin.setSuffix(" mm")
            self.right_filler_spin.setValue(0.0)

            self.prompt_input = QtWidgets.QLineEdit()
            self.prompt_input.setPlaceholderText(
                "Mô tả tiếng Việt cho AI (vd: Tủ áo 3 khoang, 1 khoang cánh kính, 2 ngăn kéo trong)..."
            )

            param_grid.addWidget(QtWidgets.QLabel("Loại cánh:"), 0, 0)
            param_grid.addWidget(self.door_type_combo, 0, 1)
            param_grid.addWidget(QtWidgets.QLabel("Tên phòng:"), 0, 2)
            param_grid.addWidget(self.room_name_input, 0, 3)

            param_grid.addWidget(QtWidgets.QLabel("Nẹp tường trái:"), 1, 0)
            param_grid.addWidget(self.left_filler_spin, 1, 1)
            param_grid.addWidget(QtWidgets.QLabel("Nẹp tường phải:"), 1, 2)
            param_grid.addWidget(self.right_filler_spin, 1, 3)

            param_grid.addWidget(QtWidgets.QLabel("Yêu cầu AI:"), 2, 0)
            param_grid.addWidget(self.prompt_input, 2, 1, 1, 3)

            img_row = QtWidgets.QHBoxLayout()
            self.btn_choose_image = QtWidgets.QPushButton("Chọn ảnh mẫu")
            self.btn_choose_image.setMinimumHeight(28)
            self.btn_choose_image.setStyleSheet("padding: 4px 10px;")
            self.btn_choose_image.clicked.connect(self._on_choose_reference_image)

            self.btn_clear_image = QtWidgets.QPushButton("Xóa ảnh")
            self.btn_clear_image.setMinimumHeight(28)
            self.btn_clear_image.setStyleSheet("padding: 4px 10px;")
            self.btn_clear_image.clicked.connect(self._on_clear_reference_image)

            self.ref_image_label = QtWidgets.QLabel("Chưa đính kèm ảnh mẫu")

            img_row.addWidget(self.btn_choose_image)
            img_row.addWidget(self.btn_clear_image)
            img_row.addWidget(self.ref_image_label, 1)
            param_grid.addWidget(QtWidgets.QLabel("Ảnh mẫu AI:"), 3, 0)
            param_grid.addLayout(img_row, 3, 1, 1, 3)
            tab1_layout.addWidget(param_group)

            # 3. Cụm nút hành động chính
            btn_layout = QtWidgets.QHBoxLayout()
            self.btn_preset = QtWidgets.QPushButton("Tạo Preset")
            self.btn_ai_plan = QtWidgets.QPushButton("AI Thiết Kế")
            self.btn_edit_cabinet = QtWidgets.QPushButton("Sửa Tủ")
            self.btn_update_audit = QtWidgets.QPushButton("Cập Nhật")
            self.btn_build_max = QtWidgets.QPushButton("Dựng 3ds Max")

            for btn in (
                self.btn_preset,
                self.btn_ai_plan,
                self.btn_edit_cabinet,
                self.btn_update_audit,
                self.btn_build_max,
            ):
                btn.setMinimumHeight(34)
                btn.setStyleSheet("padding: 6px 12px;")

            self.btn_preset.clicked.connect(self._on_preset_compile)
            self.btn_ai_plan.clicked.connect(self._on_ai_plan)
            self.btn_edit_cabinet.clicked.connect(self._on_edit_selected_cabinet)
            self.btn_update_audit.clicked.connect(self._on_update_audit)
            self.btn_build_max.clicked.connect(self._on_build_in_max)

            btn_layout.addWidget(self.btn_preset)
            btn_layout.addWidget(self.btn_ai_plan)
            btn_layout.addWidget(self.btn_edit_cabinet)
            btn_layout.addWidget(self.btn_update_audit)
            btn_layout.addWidget(self.btn_build_max)
            tab1_layout.addLayout(btn_layout)

            # 4. Xem trước 2D (2 Tab: Mặt đứng cánh / Mặt cắt trong)
            elev_group = QtWidgets.QGroupBox("Xem trước 2D (Mặt đứng cánh / Mặt cắt trong)")
            elev_layout = QtWidgets.QVBoxLayout(elev_group)
            self.preview_tabs = QtWidgets.QTabWidget(self)
            self.elevation_front_view = ElevationView(self)
            self.elevation_section_view = ElevationView(self)
            self.elevation_view = self.elevation_front_view
            self.preview_tabs.addTab(self.elevation_front_view, "Mặt đứng cánh")
            self.preview_tabs.addTab(self.elevation_section_view, "Mặt cắt trong")
            elev_layout.addWidget(self.preview_tabs)
            tab1_layout.addWidget(elev_group, 2)

            # 5. Kiểm toán 3 cấp & Checkbox xác nhận mục Cam
            audit_group = QtWidgets.QGroupBox("Kiểm toán Thiết kế 3 Cấp (Vàng / Cam / Đỏ)")
            audit_layout = QtWidgets.QVBoxLayout(audit_group)
            self.audit_list = QtWidgets.QListWidget()
            self.audit_list.setMaximumHeight(120)
            audit_layout.addWidget(self.audit_list)

            self.confirm_container = QtWidgets.QWidget()
            self.confirm_layout = QtWidgets.QVBoxLayout(self.confirm_container)
            self.confirm_layout.setContentsMargins(0, 0, 0, 0)
            audit_layout.addWidget(self.confirm_container)
            tab1_layout.addWidget(audit_group, 1)

            self.main_tabs.addTab(tab_wardrobe, "Tủ Áo Tham Số & AI")

            # ===== TAB 2: Smart Resize (Thư viện) =====
            tab_resize = QtWidgets.QWidget(self)
            tab2_layout = QtWidgets.QVBoxLayout(tab_resize)

            src_group = QtWidgets.QGroupBox("1. Chọn mẫu thư viện & Box đích trong 3ds Max")
            src_layout = QtWidgets.QVBoxLayout(src_group)

            src_btn_row = QtWidgets.QHBoxLayout()
            self.btn_resize_read_source = QtWidgets.QPushButton("Đọc mẫu đang chọn")
            self.btn_resize_read_source.setMinimumHeight(34)
            self.btn_resize_read_source.setStyleSheet("padding: 6px 12px;")
            self.btn_resize_read_source.clicked.connect(self._on_resize_read_source)

            self.btn_resize_read_target_box = QtWidgets.QPushButton("Lấy W×D×H từ Box đích")
            self.btn_resize_read_target_box.setMinimumHeight(34)
            self.btn_resize_read_target_box.setStyleSheet("padding: 6px 12px;")
            self.btn_resize_read_target_box.clicked.connect(self._on_resize_read_target_box)

            src_btn_row.addWidget(self.btn_resize_read_source)
            src_btn_row.addWidget(self.btn_resize_read_target_box)
            src_layout.addLayout(src_btn_row)

            self.resize_origin_label = QtWidgets.QLabel(
                "Chưa đọc mẫu gốc. Hãy chọn cụm đối tượng thư viện và bấm 'Đọc mẫu đang chọn'."
            )
            src_layout.addWidget(self.resize_origin_label)
            tab2_layout.addWidget(src_group)

            dim_group = QtWidgets.QGroupBox("2. Kích thước đích & Số lát giãn (9-Slice / Multi-Slice)")
            dim_grid = QtWidgets.QGridLayout(dim_group)

            self.resize_w_spin = QtWidgets.QDoubleSpinBox()
            self.resize_w_spin.setRange(50.0, 20000.0)
            self.resize_w_spin.setSuffix(" mm")
            self.resize_w_spin.setValue(2400.0)

            self.resize_d_spin = QtWidgets.QDoubleSpinBox()
            self.resize_d_spin.setRange(50.0, 20000.0)
            self.resize_d_spin.setSuffix(" mm")
            self.resize_d_spin.setValue(600.0)

            self.resize_h_spin = QtWidgets.QDoubleSpinBox()
            self.resize_h_spin.setRange(50.0, 20000.0)
            self.resize_h_spin.setSuffix(" mm")
            self.resize_h_spin.setValue(2600.0)

            self.resize_slices_x_spin = QtWidgets.QSpinBox()
            self.resize_slices_x_spin.setRange(1, 6)
            self.resize_slices_x_spin.setValue(1)

            self.resize_slices_y_spin = QtWidgets.QSpinBox()
            self.resize_slices_y_spin.setRange(1, 4)
            self.resize_slices_y_spin.setValue(1)

            self.resize_slices_z_spin = QtWidgets.QSpinBox()
            self.resize_slices_z_spin.setRange(1, 4)
            self.resize_slices_z_spin.setValue(1)

            dim_grid.addWidget(QtWidgets.QLabel("Rộng W đích (mm):"), 0, 0)
            dim_grid.addWidget(self.resize_w_spin, 0, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Số lát giãn X:"), 0, 2)
            dim_grid.addWidget(self.resize_slices_x_spin, 0, 3)

            dim_grid.addWidget(QtWidgets.QLabel("Sâu D đích (mm):"), 1, 0)
            dim_grid.addWidget(self.resize_d_spin, 1, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Lát Y:"), 1, 2)
            dim_grid.addWidget(self.resize_slices_y_spin, 1, 3)

            dim_grid.addWidget(QtWidgets.QLabel("Cao H đích (mm):"), 2, 0)
            dim_grid.addWidget(self.resize_h_spin, 2, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Lát Z:"), 2, 2)
            dim_grid.addWidget(self.resize_slices_z_spin, 2, 3)
            tab2_layout.addWidget(dim_group)

            opt_group = QtWidgets.QGroupBox("3. Bảo vệ chi tiết & Vật liệu")
            opt_layout = QtWidgets.QVBoxLayout(opt_group)

            self.resize_protect_rigid_cb = QtWidgets.QCheckBox("Khóa cứng tay nắm / hoa văn nhỏ")
            self.resize_protect_rigid_cb.setChecked(True)

            self.resize_auto_uvw_cb = QtWidgets.QCheckBox("Tự gắn Box UVW Map (1000mm)")
            self.resize_auto_uvw_cb.setChecked(True)

            opt_layout.addWidget(self.resize_protect_rigid_cb)
            opt_layout.addWidget(self.resize_auto_uvw_cb)
            tab2_layout.addWidget(opt_group)

            self.btn_smart_resize_apply = QtWidgets.QPushButton("Biến đổi thông minh (Smart Resize)")
            self.btn_smart_resize_apply.setMinimumHeight(40)
            self.btn_smart_resize_apply.setStyleSheet("padding: 8px 16px; font-weight: bold;")
            self.btn_smart_resize_apply.clicked.connect(self._on_smart_resize_apply)
            tab2_layout.addWidget(self.btn_smart_resize_apply)
            tab2_layout.addStretch(1)

            self.main_tabs.addTab(tab_resize, "Smart Resize (Thư viện)")

        def _base_url(self) -> str:
            return self.server_url_input.text().strip().rstrip("/") or DEFAULT_SERVER_URL

        def _start_worker(
            self,
            method: str,
            url: str,
            payload: Optional[Dict[str, Any]],
            on_ok: Any,
            timeout: float = 30.0,
        ) -> None:
            if ApiWorker is None:
                self._set_status("Lỗi: PySide2/ApiWorker không khả dụng.", is_error=True)
                return
            worker = ApiWorker(method=method, url=url, payload=payload, timeout=timeout, parent=self)
            worker.finished_ok.connect(on_ok)
            worker.failed.connect(self._on_worker_failed)
            worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
            self._active_workers.append(worker)
            self._set_status(f"Đang gọi {method} {url} ...")
            worker.start()

        def _cleanup_worker(self, worker: Any) -> None:
            if worker in self._active_workers:
                self._active_workers.remove(worker)
            worker.deleteLater()

        def _set_status(self, message: str, is_error: bool = False) -> None:
            color = "#b71c1c" if is_error else "#1b5e20"
            self.status_label.setStyleSheet(f"color: {color}; font-weight: bold;")
            self.status_label.setText(message)

        def _on_worker_failed(self, err_msg: str) -> None:
            self._set_status(f"Lỗi: {err_msg}", is_error=True)
            QtWidgets.QMessageBox.warning(self, "MỘC — Lỗi kết nối / API", err_msg)

        def _on_check_health(self) -> None:
            url = f"{self._base_url()}/health"
            self._start_worker("GET", url, None, self._handle_health_ok, timeout=10.0)

        def _handle_health_ok(self, data: Dict[str, Any]) -> None:
            profiles = data.get("factory_profiles") or []
            if isinstance(profiles, list) and profiles:
                current = self.factory_profile_combo.currentText()
                self.factory_profile_combo.clear()
                for prof in profiles:
                    self.factory_profile_combo.addItem(str(prof))
                idx = self.factory_profile_combo.findText(current)
                if idx >= 0:
                    self.factory_profile_combo.setCurrentIndex(idx)
            version = data.get("version", "?")
            self._set_status(f"Kết nối OK — MỘC v{version} ({len(profiles)} hồ sơ xưởng).")

        def _read_selected_box_on_main_thread(self) -> Dict[str, Any]:
            rt = _get_max_runtime()
            selection = list(rt.selection)
            if not selection:
                raise ValueError("Hãy chọn 1 khối Box đầu vào trong 3ds Max trước.")
            return read_box_input(rt, selection[0])

        def _on_preset_compile(self) -> None:
            self._editing_root_node = None
            try:
                box_data = self._read_selected_box_on_main_thread()
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return

            payload: Dict[str, Any] = {
                "cabinet_type": "wardrobe",
                "width": box_data["width"],
                "depth": box_data["depth"],
                "height": box_data["height"],
                "base_z": box_data["base_z"],
                "world_transform": box_data["world_transform"],
                "room_name": self.room_name_input.text().strip() or "PN_MASTER",
                "factory_profile": self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh",
                "door_type": self.door_type_combo.currentText().strip() or "HINGED",
                "left_wall_filler": float(self.left_filler_spin.value()),
                "right_wall_filler": float(self.right_filler_spin.value()),
            }
            url = f"{self._base_url()}/preset/compile"
            self._start_worker("POST", url, payload, self._handle_compile_response, timeout=30.0)

        def _on_choose_reference_image(self) -> None:
            file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self,
                "Chọn ảnh mẫu cho AI Thiết Kế",
                "",
                "Hình ảnh (*.jpg *.jpeg *.png *.webp)",
            )
            if not file_path:
                return
            try:
                encoded, mime_type = encode_reference_image(file_path)
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return
            self._ref_image_base64 = encoded
            self._ref_image_mime = mime_type
            self.ref_image_label.setText(Path(file_path).name)
            self._set_status(f"Đã đính kèm ảnh mẫu: {Path(file_path).name} ({mime_type}).")

        def _on_clear_reference_image(self) -> None:
            self._ref_image_base64 = None
            self._ref_image_mime = "image/jpeg"
            self.ref_image_label.setText("Chưa đính kèm ảnh mẫu")

        def _on_ai_plan(self) -> None:
            self._editing_root_node = None
            prompt_text = self.prompt_input.text().strip()
            if not prompt_text:
                self._on_worker_failed("Vui lòng nhập mô tả yêu cầu tiếng Việt cho AI.")
                return
            try:
                box_data = self._read_selected_box_on_main_thread()
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return

            payload: Dict[str, Any] = {
                "prompt": prompt_text,
                "box": box_data,
                "cabinet_type": "wardrobe",
                "room_name": self.room_name_input.text().strip() or "PN_MASTER",
                "factory_profile": self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh",
            }
            if self._ref_image_base64:
                payload["image_base64"] = self._ref_image_base64
                payload["image_mime_type"] = self._ref_image_mime
            url = f"{self._base_url()}/ai/plan"
            self._start_worker("POST", url, payload, self._handle_compile_response, timeout=60.0)

        def _on_edit_selected_cabinet(self) -> None:
            try:
                rt = _get_max_runtime()
                selection = list(rt.selection)
                if not selection:
                    raise ValueError("Hãy chọn 1 node MOC_ROOT cần sửa trong 3ds Max.")
                root_node = selection[0]

                appdata = load_node_appdata(rt, root_node)
                if not appdata or not isinstance(appdata.get("spec"), dict):
                    node_name = getattr(root_node, "name", "")
                    raise ValueError(
                        f"Node '{node_name}' là khối Box thô đầu vào, không phải tủ MỘC đã dựng. "
                        "Hãy bấm 'Tạo Preset' hoặc 'AI Thiết Kế' để tạo tủ mới, "
                        "hoặc chọn node 'MOC_ROOT_...' để sửa tủ."
                    )

                final_cid, id_changed = ensure_unique_cabinet_root(rt, root_node)
                appdata = load_node_appdata(rt, root_node) or appdata

                spec = appdata["spec"]
                compiled_saved = appdata.get("compiled") or {}
                expected_parts = compiled_saved.get("parts") or []
                drift = check_sync_drift(rt, root_node, expected_parts)

                self._editing_root_node = root_node
                self._current_spec = spec
                self._populate_fields_from_spec(spec)

                notes: List[str] = []
                if id_changed:
                    notes.append(f"Đã cấp ID mới chống trùng: {final_cid}")
                if not drift.get("ok", True):
                    notes.append(
                        f"Cảnh báo Sync Drift: scale_ok={drift.get('scale_ok')}, "
                        f"lệch {len(drift.get('drifted_parts', []))} phần tử."
                    )
                if notes:
                    QtWidgets.QMessageBox.information(self, "MỘC — Kiểm tra Sửa Tủ", "\n".join(notes))

                url = f"{self._base_url()}/audit/compile"
                self._start_worker("POST", url, spec, self._handle_audit_only_response, timeout=30.0)
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_update_audit(self) -> None:
            if not isinstance(self._current_spec, dict):
                self._on_worker_failed("Chưa có thiết kế hiện tại để cập nhật. Hãy chọn tủ hoặc tạo Preset trước.")
                return
            self._current_spec["room_name"] = self.room_name_input.text().strip() or "PN_MASTER"
            self._current_spec["factory_profile"] = (
                self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh"
            )
            overrides = dict(self._current_spec.get("overrides") or {})
            overrides["door_type"] = self.door_type_combo.currentText().strip() or "HINGED"
            overrides["left_wall_filler"] = float(self.left_filler_spin.value())
            overrides["right_wall_filler"] = float(self.right_filler_spin.value())
            self._current_spec["overrides"] = overrides

            url = f"{self._base_url()}/audit/compile"
            self._start_worker("POST", url, self._current_spec, self._handle_audit_only_response, timeout=30.0)

        def _populate_fields_from_spec(self, spec: Dict[str, Any]) -> None:
            room = str(spec.get("room_name", "PN_MASTER"))
            self.room_name_input.setText(room)
            prof = str(spec.get("factory_profile", "xuong_mac_dinh"))
            idx = self.factory_profile_combo.findText(prof)
            if idx >= 0:
                self.factory_profile_combo.setCurrentIndex(idx)
            overrides = spec.get("overrides") or {}
            door_type = str(overrides.get("door_type", "HINGED"))
            d_idx = self.door_type_combo.findText(door_type)
            if d_idx >= 0:
                self.door_type_combo.setCurrentIndex(d_idx)
            self.left_filler_spin.setValue(float(overrides.get("left_wall_filler", 0.0)))
            self.right_filler_spin.setValue(float(overrides.get("right_wall_filler", 0.0)))

        def _handle_compile_response(self, data: Dict[str, Any]) -> None:
            self._current_spec = data.get("spec")
            self._current_compiled = data.get("compiled")
            self._refresh_preview_and_audit()

        def _handle_audit_only_response(self, compiled_data: Dict[str, Any]) -> None:
            self._current_compiled = compiled_data
            self._refresh_preview_and_audit()

        def _refresh_preview_and_audit(self) -> None:
            if not self._current_compiled:
                return
            self.elevation_front_view.render_compiled(self._current_compiled, view_mode="FRONT")
            self.elevation_section_view.render_compiled(self._current_compiled, view_mode="SECTION")
            self._render_audit_report(self._current_compiled)
            ok, msg = can_build_compiled(self._current_compiled, self._get_confirmed_codes())
            self._set_status(msg, is_error=not ok)

        def _clear_confirm_checkboxes(self) -> None:
            self._confirm_checkboxes.clear()
            while self.confirm_layout.count():
                item = self.confirm_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        def _render_audit_report(self, compiled: Dict[str, Any]) -> None:
            self.audit_list.clear()
            self._clear_confirm_checkboxes()

            audit = compiled.get("audit_report") or {}
            items = audit.get("items") or []
            if not items:
                self.audit_list.addItem("[OK] Không có cảnh báo kỹ thuật.")
            else:
                for it in items:
                    level = str(it.get("level", "WARN")).upper()
                    code = str(it.get("code", ""))
                    msg = str(it.get("message", ""))
                    self.audit_list.addItem(f"[{level}] {code}: {msg}")

            pending = compiled.get("pending_confirmations") or []
            for code in pending:
                cb = QtWidgets.QCheckBox(f"Xác nhận mục Cam (CONFIRM_REQUIRED): {code}")
                cb.stateChanged.connect(self._on_confirm_changed)
                self.confirm_layout.addWidget(cb)
                self._confirm_checkboxes[str(code)] = cb

        def _get_confirmed_codes(self) -> List[str]:
            return [code for code, cb in self._confirm_checkboxes.items() if cb.isChecked()]

        def _on_confirm_changed(self) -> None:
            ok, msg = can_build_compiled(self._current_compiled, self._get_confirmed_codes())
            self._set_status(msg, is_error=not ok)

        def _on_build_in_max(self) -> None:
            confirmed = self._get_confirmed_codes()
            ok, msg = can_build_compiled(self._current_compiled, confirmed)
            if not ok:
                self._set_status(msg, is_error=True)
                QtWidgets.QMessageBox.warning(self, "MỘC — Chưa thể dựng", msg)
                return

            try:
                rt = _get_max_runtime()
                spec_to_save = dict(self._current_spec) if isinstance(self._current_spec, dict) else None
                if spec_to_save is not None and confirmed:
                    spec_to_save["confirmed_warnings"] = list(confirmed)
                result = build_compiled_cabinet(
                    rt,
                    self._current_compiled,
                    spec_to_save,
                    replace_root=self._editing_root_node,
                )
                self._editing_root_node = None
                self._set_status(
                    f"Đã dựng xong {result['root_name']} ({result['part_count']} khối)."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_resize_read_source(self) -> None:
            try:
                rt = _get_max_runtime()
                selection = list(rt.selection)
                if not selection:
                    raise ValueError("Hãy chọn cụm đối tượng mẫu cần co giãn trong 3ds Max trước.")
                bbox = measure_nodes_bbox(selection)
                self._resize_source_nodes = selection
                w0 = float(bbox["width"])
                d0 = float(bbox["depth"])
                h0 = float(bbox["height"])
                self.resize_w_spin.setValue(w0)
                self.resize_d_spin.setValue(d0)
                self.resize_h_spin.setValue(h0)
                self.resize_origin_label.setText(
                    f"Mẫu gốc ({len(selection)} node): W={w0:.1f} × D={d0:.1f} × H={h0:.1f} mm"
                )
                self._set_status(
                    f"Đã đọc mẫu gốc ({len(selection)} node): {w0:.1f} × {d0:.1f} × {h0:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_resize_read_target_box(self) -> None:
            try:
                box_data = self._read_selected_box_on_main_thread()
                w_dst = float(box_data["width"])
                d_dst = float(box_data["depth"])
                h_dst = float(box_data["height"])
                self.resize_w_spin.setValue(w_dst)
                self.resize_d_spin.setValue(d_dst)
                self.resize_h_spin.setValue(h_dst)
                self._set_status(
                    f"Đã lấy kích thước đích từ Box: W={w_dst:.1f} × D={d_dst:.1f} × H={h_dst:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_smart_resize_apply(self) -> None:
            try:
                rt = _get_max_runtime()
                nodes = list(self._resize_source_nodes) if self._resize_source_nodes else list(rt.selection)
                if not nodes:
                    raise ValueError(
                        "Chưa có mẫu gốc. Hãy chọn cụm đối tượng và bấm 'Đọc mẫu đang chọn' trước."
                    )
                result = smart_resize_nodes(
                    rt=rt,
                    nodes=nodes,
                    target_w=float(self.resize_w_spin.value()),
                    target_d=float(self.resize_d_spin.value()),
                    target_h=float(self.resize_h_spin.value()),
                    slices_x=int(self.resize_slices_x_spin.value()),
                    slices_y=int(self.resize_slices_y_spin.value()),
                    slices_z=int(self.resize_slices_z_spin.value()),
                    protect_rigid=bool(self.resize_protect_rigid_cb.isChecked()),
                    auto_uvw=bool(self.resize_auto_uvw_cb.isChecked()),
                    uvw_tile_mm=1000.0,
                )
                nw, nd, nh = result["new_size"]
                self.resize_origin_label.setText(
                    f"Mẫu hiện tại ({len(nodes)} node): W={nw:.1f} × D={nd:.1f} × H={nh:.1f} mm"
                )
                self._set_status(
                    f"Smart Resize xong: {result['meshes_processed']} mesh, "
                    f"{result['vertices_moved']} vertex đã dời, "
                    f"{result['rigid_nodes_moved']} phụ kiện khóa cứng → "
                    f"W={nw:.1f} × D={nd:.1f} × H={nh:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def closeEvent(self, event: Any) -> None:
            for worker in list(self._active_workers):
                try:
                    worker.cancel()
                    worker.wait(1000)
                except Exception:
                    pass
            self._active_workers.clear()
            super().closeEvent(event)

else:
    MocBuilderPanel = None  # type: ignore


def show_moc_panel(server_url: str = DEFAULT_SERVER_URL) -> Any:
    """Mở hoặc đưa lên trước cửa sổ Panel MỘC dạng Singleton gắn GetQMaxMainWindow()."""
    global _PANEL_INSTANCE

    if QtWidgets is None or MocBuilderPanel is None:
        raise RuntimeError("PySide2 không khả dụng trong môi trường Python hiện tại.")

    if _is_qt_widget_alive(_PANEL_INSTANCE):
        _PANEL_INSTANCE.show()
        _PANEL_INSTANCE.raise_()
        _PANEL_INSTANCE.activateWindow()
        return _PANEL_INSTANCE

    parent = qtmax.GetQMaxMainWindow() if qtmax is not None else None
    _PANEL_INSTANCE = MocBuilderPanel(server_url=server_url, parent=parent)
    _PANEL_INSTANCE.show()
    return _PANEL_INSTANCE
