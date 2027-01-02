;;; ============================================================================
;;; fnb_studio.lsp — Cau noi 1-Click Round-Trip AutoCAD 2022 <-> FnB Designer
;;; Lenh ho tro:
;;;   FNB_PLAN   : Xuat ban ve hien trang ra %TEMP% (R2018) -> Sinh PA & mo PA #1
;;;   FNB_DEPLOY : Xuat mat bang da chinh tay ra %TEMP% -> Sinh 10 to KT-01..KT-10 + PDF + BOQ
;;; ============================================================================

(vl-load-com)

;; Cho phep tuy chinh thu muc goc du an truoc khi nap file .lsp
(if (not (boundp '*FNB_PROJECT_ROOT*))
  (setq *FNB_PROJECT_ROOT* "E:\\Antigravity\\9. Auto_CAD_FnB_Designer")
)
(if (not (boundp '*FNB_SERVER_URL*))
  (setq *FNB_SERVER_URL* "http://127.0.0.1:8190")
)
(if (not (boundp '*FNB_BRAND_ID*))
  (setq *FNB_BRAND_ID* "pho_ly_quoc_su")
)

(defun fnb--export-temp-dxf (filename / tempDir outPath oldFiledia oldCmdecho)
  (setq tempDir (getenv "TEMP"))
  (if (not tempDir) (setq tempDir "C:\\Windows\\Temp"))
  (setq outPath (strcat tempDir "\\" filename))
  (if (findfile outPath)
    (vl-file-delete outPath)
  )
  (setq oldFiledia (getvar "FILEDIA"))
  (setq oldCmdecho (getvar "CMDECHO"))
  (setvar "FILEDIA" 0)
  (setvar "CMDECHO" 0)
  ;; Xuat DXF R2018 ra thu muc tam, TUYET DOI KHONG ghi de file DWG goc
  (command "_.DXFOUT" outPath "_V" "2018" "16")
  (setvar "FILEDIA" oldFiledia)
  (setvar "CMDECHO" oldCmdecho)
  outPath
)

(defun fnb--run-cli (subcmd dxfPath / pyExe cliScript dwgTitle cmdArgs)
  (setq pyExe (strcat *FNB_PROJECT_ROOT* "\\.venv\\Scripts\\python.exe"))
  (setq cliScript (strcat *FNB_PROJECT_ROOT* "\\cad_bridge\\fnb_cli.py"))
  (setq dwgTitle (vl-filename-base (getvar "DWGNAME")))
  (if (or (not dwgTitle) (= dwgTitle "")) (setq dwgTitle "du_an_cad"))
  (setq cmdArgs
    (strcat
      "\"" cliScript "\" " subcmd " \"" dxfPath "\""
      " --server \"" *FNB_SERVER_URL* "\""
      " --brand \"" *FNB_BRAND_ID* "\""
      " --project \"" dwgTitle "\""
      " --open-cad"
    )
  )
  (if (not (findfile pyExe))
    (princ (strcat "\n[FnB Studio] Khong tim thay Python .venv tai: " pyExe))
    (progn
      (princ (strcat "\n[FnB Studio] Dang goi " subcmd " toi " *FNB_SERVER_URL* "..."))
      (startapp pyExe cmdArgs)
    )
  )
)

(defun C:FNB_PLAN (/ tmpDxf)
  (princ "\n[FnB Studio] Dang xuat hien trang R2018 sang %TEMP%\\fnb_site_from_cad.dxf...")
  (setq tmpDxf (fnb--export-temp-dxf "fnb_site_from_cad.dxf"))
  (if (findfile tmpDxf)
    (fnb--run-cli "plan" tmpDxf)
    (princ "\n[FnB Studio] Loi: Khong xuat duoc file tam DXF.")
  )
  (princ)
)

(defun C:FNB_DEPLOY (/ tmpDxf)
  (princ "\n[FnB Studio] Dang xuat mat bang da chot R2018 sang %TEMP%\\fnb_layout_from_cad.dxf...")
  (setq tmpDxf (fnb--export-temp-dxf "fnb_layout_from_cad.dxf"))
  (if (findfile tmpDxf)
    (fnb--run-cli "deploy" tmpDxf)
    (princ "\n[FnB Studio] Loi: Khong xuat duoc file tam DXF.")
  )
  (princ)
)

(princ "\n[FnB Studio] Da nap thanh cong! Go FNB_PLAN (sinh phuong an) hoac FNB_DEPLOY (xuat 10 to KT-01..KT-10 + PDF + BOQ).")
(princ)
