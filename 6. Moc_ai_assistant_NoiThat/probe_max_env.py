"""Khảo sát môi trường 3ds Max 2023 & Corona 9 (chạy được trên cả 3dsmaxbatch.exe và 3dsmax.exe GUI).

Tuân thủ tuyệt đối luật Python 3.9.7 thuần (0 thư viện ngoài).
"""

import json
import os
import sys


REPORT_PATH = os.environ.get("MOC_MAX_PROBE_OUT", r"C:\Temp\moc_max_probe.json")


def probe_environment():
    report = {
        "python_version": sys.version.split()[0],
        "python_full": sys.version,
        "executable": sys.executable,
        "pymxs_available": False,
        "pyside2_available": False,
        "qtmax_available": False,
        "main_window_available": False,
        "units_system_type": None,
        "units_system_scale": None,
        "units_mm_ok": False,
        "corona_available": False,
        "corona_classes": [],
        "errors": [],
    }

    # 1. Kiểm tra PySide2
    try:
        import PySide2  # noqa: F401
        from PySide2 import QtWidgets  # noqa: F401

        report["pyside2_available"] = True
    except Exception as exc:
        report["errors"].append("PySide2: %s" % exc)

    # 2. Kiểm tra qtmax & GetQMaxMainWindow (an toàn trong cả batch lẫn GUI)
    try:
        import qtmax

        report["qtmax_available"] = True
        try:
            win = qtmax.GetQMaxMainWindow()
            report["main_window_available"] = win is not None
        except Exception as exc:
            report["main_window_available"] = False
            report["errors"].append("GetQMaxMainWindow (expected in batch): %s" % exc)
    except Exception as exc:
        report["errors"].append("qtmax: %s" % exc)

    # 3. Kiểm tra pymxs, đơn vị mm và Corona 9
    try:
        import pymxs

        rt = pymxs.runtime
        report["pymxs_available"] = True

        sys_type = str(rt.units.SystemType)
        sys_scale = float(rt.units.SystemScale)
        report["units_system_type"] = sys_type
        report["units_system_scale"] = sys_scale
        report["units_mm_ok"] = (
            sys_type.lower() == "millimeters" and abs(sys_scale - 1.0) < 1e-6
        )

        corona_found = []
        try:
            for cls in rt.RendererClass.classes:
                name = str(cls)
                if "corona" in name.lower():
                    corona_found.append(name)
        except Exception as exc:
            report["errors"].append("RendererClass scan: %s" % exc)

        report["corona_classes"] = corona_found
        report["corona_available"] = len(corona_found) > 0
    except Exception as exc:
        report["errors"].append("pymxs: %s" % exc)

    return report


def main():
    report = probe_environment()
    out_dir = os.path.dirname(REPORT_PATH)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("MOC_MAX_PROBE_REPORT_START")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("MOC_MAX_PROBE_REPORT_END")


if __name__ == "__main__":
    main()
