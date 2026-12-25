"""Bộ test kiểm thử toàn diện cho Task 18 — Bộ Công Cụ Quét & Rút Tiêu Chuẩn Xưởng ABF."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from agents.abf_profile_extractor import (
    extract_abf_standards,
    render_abf_summary_markdown,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_board(
    name: str,
    thickness: float,
    width: float,
    length: float,
    material: str,
    layer: str,
    parent_path: list[str] | None = None,
    world_bbox_mm: list[float] | None = None,
    instance_attrs: dict | None = None,
    definition_attrs: dict | None = None,
    face_attrs_summary: dict | None = None,
) -> dict:
    return {
        "entity_type": "Group",
        "name": name,
        "definition_name": name,
        "parent_path": parent_path or ["TU_AO_1"],
        "layer_tag": layer,
        "material_name": material,
        "back_material_name": None,
        "local_dims_mm": [thickness, width, length],
        "sorted_dims_mm": sorted([thickness, width, length]),
        "world_bbox_mm": world_bbox_mm or [0.0, 0.0, 0.0, width, length, thickness],
        "has_abf_attrs": bool(instance_attrs or definition_attrs or face_attrs_summary),
        "is_board_shape": True,
        "instance_attrs": instance_attrs or {},
        "definition_attrs": definition_attrs or {},
        "face_attrs_summary": face_attrs_summary or {},
    }


def test_extract_abf_standards_thickness_and_materials() -> None:
    boards = []
    for i in range(6):
        boards.append(
            _make_board(
                f"HOI_{i}",
                17.5,
                550.0,
                2200.0,
                "17_THUNG_TRANG",
                "ABF_THUNG",
            )
        )
    for i in range(4):
        boards.append(
            _make_board(
                f"CANH_{i}",
                17.4,
                450.0,
                2100.0,
                "17_CANH_GO",
                "ABF_CANH",
            )
        )
    for i in range(3):
        boards.append(
            _make_board(
                f"HAU_{i}",
                9.0,
                800.0,
                2150.0,
                "9_HAU",
                "ABF_HAU",
            )
        )

    dump_data = {
        "mode": "abf_only",
        "board_fallback": False,
        "model_info": {"title": "mau_tu_ao", "model_attrs": {}},
        "boards": boards,
    }

    standards = extract_abf_standards(dump_data)
    assert standards["board_count"] == 13
    assert standards["primary_board_thickness_mm"] == 17.5
    assert standards["back_board_thickness_mm"] == 9.0
    assert standards["thickness_histogram"]["17.5"] == 10
    assert standards["thickness_histogram"]["9.0"] == 3
    assert standards["material_counts"] == {
        "17_THUNG_TRANG": 6,
        "17_CANH_GO": 4,
        "9_HAU": 3,
    }
    assert standards["layer_counts"] == {
        "ABF_THUNG": 6,
        "ABF_CANH": 4,
        "ABF_HAU": 3,
    }


def test_extract_abf_dictionaries_model_entity_face() -> None:
    dump_data = {
        "mode": "abf_only",
        "model_info": {
            "title": "xuong_abf_full",
            "model_attrs": {
                "ABF_GlobalSettings": {
                    "edge_band_default": "1.0mm",
                    "saw_kerf_mm": 4.2,
                },
                "GeoReference": {"GeoReferenceUsesGeoLocation": False},
            },
        },
        "boards": [
            _make_board(
                "HOI_TRAI",
                17.5,
                550.0,
                2200.0,
                "17_THUNG_TRANG",
                "ABF_THUNG",
                instance_attrs={
                    "ABF_Part": {
                        "grain_direction": "vertical",
                        "cam_lock": "minifix_15",
                    }
                },
                definition_attrs={
                    "ABF_DefMeta": {
                        "part_code": "T1-H01",
                    }
                },
                face_attrs_summary={
                    "ABF_EdgeBanding": {
                        "face_count": 4,
                        "keys": {
                            "edge_top": ["PVC_1mm"],
                            "edge_front": ["PVC_1mm", "PVC_2mm"],
                        },
                    }
                },
            )
        ],
    }

    standards = extract_abf_standards(dump_data)
    dicts = standards["abf_dictionaries"]

    assert "ABF_GlobalSettings" in dicts["model"]["abf"]
    assert dicts["model"]["abf"]["ABF_GlobalSettings"]["keys"] == [
        "edge_band_default",
        "saw_kerf_mm",
    ]
    assert dicts["model"]["abf"]["ABF_GlobalSettings"]["sample_values"]["saw_kerf_mm"] == [4.2]
    assert "GeoReference" in dicts["model"]["other"]

    assert "ABF_Part" in dicts["entity"]["abf"]
    assert "ABF_DefMeta" in dicts["entity"]["abf"]
    assert dicts["entity"]["abf"]["ABF_Part"]["sample_values"]["cam_lock"] == ["minifix_15"]
    assert dicts["entity"]["abf"]["ABF_Part"]["sample_values"]["grain_direction"] == ["vertical"]

    assert "ABF_EdgeBanding" in dicts["face"]["abf"]
    assert dicts["face"]["abf"]["ABF_EdgeBanding"]["keys"] == ["edge_front", "edge_top"]
    assert dicts["face"]["abf"]["ABF_EdgeBanding"]["sample_values"]["edge_front"] == [
        "PVC_1mm",
        "PVC_2mm",
    ]


def test_diff_against_gd1_flags_thickness_difference() -> None:
    dump_data = {
        "mode": "abf_only",
        "model_info": {"title": "tu_xuong_17_5"},
        "boards": [
            _make_board("HOI_1", 17.5, 550.0, 2200.0, "17_THUNG", "ABF_THUNG"),
            _make_board("HOI_2", 17.5, 550.0, 2200.0, "17_THUNG", "ABF_THUNG"),
            _make_board("HAU_1", 9.0, 800.0, 2200.0, "9_HAU", "ABF_HAU"),
        ],
    }

    standards = extract_abf_standards(dump_data)
    diff = standards["diff_against_gd1"]
    assert diff["overall_status"] == "DIFF_NEED_APPROVAL"
    assert diff["primary_board_thickness_mm"]["status"] == "DIFF_NEED_APPROVAL"
    assert diff["primary_board_thickness_mm"]["gd1_value_mm"] == 17.0
    assert diff["primary_board_thickness_mm"]["detected_value_mm"] == 17.5
    assert diff["back_board_thickness_mm"]["status"] == "MATCH"

    md = render_abf_summary_markdown(standards, source_name="tu_xuong_17_5.skp")
    assert "DIFF_NEED_APPROVAL" in md
    assert "Điểm khác biệt cần anh duyệt so với GĐ 1" in md
    assert "17.5" in md
    assert "17.0" in md


def test_group_multi_room_cabinets_from_parent_path() -> None:
    dump_data = {
        "mode": "abf_only",
        "model_info": {"title": "can_ho_full"},
        "boards": [
            _make_board(
                "HOI_TRAI",
                17.5,
                600.0,
                2400.0,
                "17_THUNG",
                "ABF_THUNG",
                parent_path=["TU_AO_MASTER", "KHOANG_1"],
                world_bbox_mm=[0.0, 0.0, 0.0, 17.5, 600.0, 2400.0],
            ),
            _make_board(
                "HOI_PHAI",
                17.5,
                600.0,
                2400.0,
                "17_THUNG",
                "ABF_THUNG",
                parent_path=["TU_AO_MASTER", "KHOANG_2"],
                world_bbox_mm=[1782.5, 0.0, 0.0, 1800.0, 600.0, 2400.0],
            ),
            _make_board(
                "DAY_BEP",
                17.5,
                580.0,
                3000.0,
                "17_THUNG_CHONG_AM",
                "ABF_BEP",
                parent_path=["TU_BEP_DUOI", "MODULE_CHAU"],
                world_bbox_mm=[5000.0, 1000.0, 100.0, 8000.0, 1580.0, 810.0],
            ),
        ],
    }

    standards = extract_abf_standards(dump_data)
    groups = {g["name"]: g for g in standards["top_level_groups"]}
    assert set(groups.keys()) == {"TU_AO_MASTER", "TU_BEP_DUOI"}

    assert groups["TU_AO_MASTER"]["board_count"] == 2
    assert groups["TU_AO_MASTER"]["overall_dims_mm"] == {
        "width_mm": 1800.0,
        "depth_mm": 600.0,
        "height_mm": 2400.0,
    }

    assert groups["TU_BEP_DUOI"]["board_count"] == 1
    assert groups["TU_BEP_DUOI"]["overall_dims_mm"] == {
        "width_mm": 3000.0,
        "depth_mm": 580.0,
        "height_mm": 710.0,
    }


def _load_cli_module():
    cli_path = PROJECT_ROOT / "scripts" / "run_skp_abf_inspect.py"
    assert cli_path.exists(), "scripts/run_skp_abf_inspect.py phải tồn tại"
    spec = importlib.util.spec_from_file_location("run_skp_abf_inspect", cli_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ruby_script_and_cli_templates_valid() -> None:
    rb_path = PROJECT_ROOT / "scripts" / "inspect_skp_abf.rb"
    assert rb_path.exists(), "scripts/inspect_skp_abf.rb phải tồn tại"
    rb_text = rb_path.read_text(encoding="utf-8")
    assert "module MocAbfInspector" in rb_text
    assert "def run(mode: :abf_only, out_path: nil)" in rb_text
    assert "MocAbfInspector.run(" in rb_text
    assert "def inspect_definition_silently(" in rb_text
    assert "STARTED.log" in rb_text
    assert "definitions.load" in rb_text
    assert "manifest.json" in rb_text
    assert "batch_result.json" in rb_text
    assert "purge_unused" in rb_text
    assert ":abf_only" in rb_text
    assert ":selection" in rb_text
    assert "SUCCESS.flag.tmp" in rb_text
    assert "__JOB_DIR__" in rb_text
    assert "__INSPECT_MODE__" in rb_text

    mod = _load_cli_module()
    assert "Temp01a - Simple.skp" in mod.DEFAULT_TEMPLATE_SKP

    parser = mod.build_arg_parser()
    args = parser.parse_args(
        [
            r"D:\Thu muc mau\Tủ áo nhà anh Tuấn.skp",
            "--mode",
            "all",
            "--timeout",
            "120",
        ]
    )
    assert args.skp_file == r"D:\Thu muc mau\Tủ áo nhà anh Tuấn.skp"
    assert args.mode == "all"
    assert args.timeout == 120.0
    assert Path(args.out_dir).name == "production_samples"


def test_prepare_inspection_job_single_file_and_directory(tmp_path: Path) -> None:
    mod = _load_cli_module()

    fake_template = tmp_path / "Temp01a - Simple.skp"
    fake_template.write_bytes(b"FAKE_SKP_TEMPLATE_SEED")

    raw_dir = tmp_path / "raw_skp"
    nested_dir = raw_dir / "tang_2"
    nested_dir.mkdir(parents=True)

    file_a = raw_dir / "01_Tủ áo Master.skp"
    file_b = nested_dir / "02_Tủ bếp dưới.skp"
    file_a.write_bytes(b"SKP_CONTENT_A")
    file_b.write_bytes(b"SKP_CONTENT_B")

    job_root = tmp_path / "jobs"

    # 1) Kiểm tra đầu vào là 1 file .skp đơn lẻ
    single_job = mod.prepare_inspection_job(
        skp_target=file_a,
        mode="abf_only",
        job_root=job_root,
        template_skp=fake_template,
    )
    assert single_job["seed_skp"].exists()
    assert single_job["seed_skp"].name == "seed.skp"
    assert single_job["seed_skp"].read_bytes() == b"FAKE_SKP_TEMPLATE_SEED"
    assert single_job["manifest_path"].exists()
    assert single_job["job_rb_path"].exists()

    single_manifest = json.loads(single_job["manifest_path"].read_text(encoding="utf-8"))
    assert len(single_manifest) == 1
    assert single_manifest[0]["source_name"] == "01_Tủ áo Master.skp"
    assert single_manifest[0]["input_skp"].endswith("/inputs/item_001.skp")
    assert Path(single_manifest[0]["input_skp"]).read_bytes() == b"SKP_CONTENT_A"

    # 2) Kiểm tra đầu vào là 1 thư mục chứa nhiều file .skp (kể cả thư mục con)
    dir_job = mod.prepare_inspection_job(
        skp_target=raw_dir,
        mode="all",
        job_root=job_root,
        template_skp=fake_template,
    )
    assert dir_job["seed_skp"].exists()
    dir_manifest = json.loads(dir_job["manifest_path"].read_text(encoding="utf-8"))
    assert len(dir_manifest) == 2
    assert [m["source_name"] for m in dir_manifest] == [
        "01_Tủ áo Master.skp",
        "02_Tủ bếp dưới.skp",
    ]
    assert dir_manifest[0]["input_skp"].endswith("/inputs/item_001.skp")
    assert dir_manifest[1]["input_skp"].endswith("/inputs/item_002.skp")
    assert Path(dir_manifest[0]["input_skp"]).read_bytes() == b"SKP_CONTENT_A"
    assert Path(dir_manifest[1]["input_skp"]).read_bytes() == b"SKP_CONTENT_B"

    rendered_rb = dir_job["job_rb_path"].read_text(encoding="utf-8")
    assert f'JOB_DIR = "{dir_job["job_dir"].as_posix()}"' in rendered_rb
    assert 'INSPECT_MODE = "all"' in rendered_rb
    # Đảm bảo điều kiện guard headless KHÔNG bị thay nhầm thành so sánh với chính job_dir
    assert f'MocAbfInspector::JOB_DIR != "{dir_job["job_dir"].as_posix()}"' not in rendered_rb
    assert 'INSPECT_MODE == "all"' not in rendered_rb
