<#
.SYNOPSIS
    Khởi động nhanh Gemini Web (Brain) qua gemini-hands MCP cho từng dự án con trong E:\Antigravity.
.DESCRIPTION
    - Tự động quét các dự án đánh số (1., 2., ..., N.) trong thư mục gốc Monorepo.
    - Lazy-init AGENTS.md, docs/specs/, docs/reports/ (không ghi đè file đã có).
    - Kiểm tra trạng thái Git của dự án trước khi mở phiên.
    - Khởi động gemini-hands serve --workspace "<dự-án>" ở chế độ an toàn (không bật --yolo).
    - In sẵn URL MCP, trạng thái Tailscale và bộ 3 prompt ngắn để copy dùng ngay.
.PARAMETER Project
    Chọn trực tiếp theo số thứ tự (vd: 6) hoặc một phần tên thư mục dự án.
.PARAMETER ListOnly
    Chỉ liệt kê danh sách các dự án đánh số phát hiện được rồi thoát.
.PARAMETER InitOnly
    Chỉ chạy bước khởi tạo AGENTS.md + docs/specs/ + docs/reports/ cho dự án được chọn, không start server.
#>
param(
    [string]$Project = "",
    [switch]$ListOnly,
    [switch]$InitOnly
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

$repoRoot = $PSScriptRoot
$templatesDir = Join-Path $repoRoot "templates"

function Find-Executable {
    param(
        [string]$Name,
        [string[]]$FallbackPaths
    )
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in $FallbackPaths) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return $null
}

function Get-NumberedProjects {
    param([string]$Root)
    $dirs = Get-ChildItem -LiteralPath $Root -Directory | Where-Object {
        $_.Name -match '^\d+(?:\.\s+|_)'
    } | Sort-Object {
        if ($_.Name -match '^(\d+)(?:\.|_)') { [int]$Matches[1] } else { 9999 }
    }
    return @($dirs)
}

function Ensure-ProjectScaffold {
    param(
        [string]$ProjectPath,
        [string]$TemplatesPath
    )
    $created = @()

    $agentsDest = Join-Path $ProjectPath "AGENTS.md"
    $agentsSrc = Join-Path $TemplatesPath "project_AGENTS.md"
    if (-not (Test-Path -LiteralPath $agentsDest)) {
        if (Test-Path -LiteralPath $agentsSrc) {
            Copy-Item -LiteralPath $agentsSrc -Destination $agentsDest
            $created += "AGENTS.md"
        }
    }

    $specsDir = Join-Path $ProjectPath "docs\specs"
    if (-not (Test-Path -LiteralPath $specsDir)) {
        New-Item -ItemType Directory -Path $specsDir -Force | Out-Null
        $created += "docs/specs/"
    }
    $taskTplDest = Join-Path $specsDir "_template.md"
    $taskTplSrc = Join-Path $TemplatesPath "task_template.md"
    if ((-not (Test-Path -LiteralPath $taskTplDest)) -and (Test-Path -LiteralPath $taskTplSrc)) {
        Copy-Item -LiteralPath $taskTplSrc -Destination $taskTplDest
        $created += "docs/specs/_template.md"
    }

    $reportsDir = Join-Path $ProjectPath "docs\reports"
    if (-not (Test-Path -LiteralPath $reportsDir)) {
        New-Item -ItemType Directory -Path $reportsDir -Force | Out-Null
        $created += "docs/reports/"
    }
    $reportTplDest = Join-Path $reportsDir "_template.md"
    $reportTplSrc = Join-Path $TemplatesPath "report_template.md"
    if ((-not (Test-Path -LiteralPath $reportTplDest)) -and (Test-Path -LiteralPath $reportTplSrc)) {
        Copy-Item -LiteralPath $reportTplSrc -Destination $reportTplDest
        $created += "docs/reports/_template.md"
    }

    return $created
}

function Show-Prompts {
    Write-Host ""
    Write-Host "================ 3 PROMPT SIÊU NGẮN (COPY DÙNG NGAY) ================" -ForegroundColor Cyan
    Write-Host "[1. Mở phiên / Viết SPEC -> dán vào Gemini Web]" -ForegroundColor Yellow
    Write-Host 'Gọi workspace_context trước để nạp luật dự án. Dùng code_outline trước khi read_file. Yêu cầu: <mô tả ngắn>. Kiểm tra code liên quan, ghi docs/specs/task_XX.md (tối đa 5 file được sửa, bước logic rõ, lệnh test cụ thể), rồi đề xuất model Antigravity phù hợp và 1 đoạn prompt giao việc ngắn gọn.' -ForegroundColor White
    Write-Host ""
    Write-Host "[2. Giao việc -> dán vào Antigravity]" -ForegroundColor Yellow
    Write-Host 'Đọc docs/specs/task_XX.md và thực thi đúng phạm vi file cho phép. Tối đa 2 lần thử sửa test; nếu lỗi ngoài phạm vi hoặc vẫn fail thì dừng ngay. Ghi kết quả (file đã sửa, tóm tắt log PASS hoặc 30 dòng cuối nếu FAIL, commit hash nếu PASS) vào docs/reports/report_XX.md.' -ForegroundColor White
    Write-Host ""
    Write-Host "[3. Nghiệm thu -> dán vào Gemini Web]" -ForegroundColor Yellow
    Write-Host 'Đọc docs/reports/report_XX.md và chạy git diff để nghiệm thu task_XX. Không chạy lại test trừ khi log bất thường. Nếu đạt thì báo đóng mốc (kèm mục cần surgical edit vào đặc tả chuẩn nếu là cuối giai đoạn); nếu chưa đạt thì viết docs/specs/task_XX_fix.md ngắn gọn.' -ForegroundColor White
    Write-Host "=====================================================================" -ForegroundColor Cyan
    Write-Host ""
}

$projects = Get-NumberedProjects -Root $repoRoot
if ($projects.Count -eq 0) {
    Write-Host "[X] Không tìm thấy thư mục dự án đánh số (1., 2., ...) trong $repoRoot" -ForegroundColor Red
    exit 1
}

if ($ListOnly) {
    Write-Host "Danh sách dự án trong $repoRoot`:" -ForegroundColor Cyan
    foreach ($p in $projects) {
        Write-Host "  - $($p.Name)"
    }
    exit 0
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   GEMINI HANDS - BẬT BỘ NÃO GEMINI WEB THEO TỪNG DỰ ÁN  " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

$selected = $null
if (-not [string]::IsNullOrWhiteSpace($Project)) {
    foreach ($p in $projects) {
        if ($p.Name -match "^$([regex]::Escape($Project))(?:\.\s+|_)" -or $p.Name -like "*$Project*") {
            $selected = $p
            break
        }
    }
    if (-not $selected) {
        Write-Host "[X] Không tìm thấy dự án khớp với '$Project'." -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "Chọn dự án muốn gắn làm workspace cho Gemini Web:" -ForegroundColor Yellow
    foreach ($p in $projects) {
        Write-Host "  $($p.Name)" -ForegroundColor White
    }
    Write-Host ""
    $choice = Read-Host "Nhập số thứ tự dự án (ví dụ: 6) hoặc bấm Enter để hủy"
    if ([string]::IsNullOrWhiteSpace($choice)) {
        Write-Host "Đã hủy." -ForegroundColor DarkGray
        exit 0
    }
    foreach ($p in $projects) {
        if ($p.Name -match "^$([regex]::Escape($choice.Trim()))(?:\.\s+|_)") {
            $selected = $p
            break
        }
    }
    if (-not $selected) {
        Write-Host "[X] Không có dự án số '$choice'." -ForegroundColor Red
        exit 1
    }
}

$projectPath = $selected.FullName
Write-Host "[v] Đã chọn dự án: $($selected.Name)" -ForegroundColor Green

# 1. Lazy-init AGENTS.md + docs/specs/ + docs/reports/
$createdItems = Ensure-ProjectScaffold -ProjectPath $projectPath -TemplatesPath $templatesDir
if ($createdItems.Count -gt 0) {
    Write-Host "[+] Đã tự khởi tạo: $($createdItems -join ', ')" -ForegroundColor Cyan
} else {
    Write-Host "[v] Khung AGENTS.md & docs/specs|reports đã sẵn sàng." -ForegroundColor DarkGray
}

# 2. Kiểm tra Git status trong phạm vi dự án
$gitExe = Find-Executable -Name "git" -FallbackPaths @(
    "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe",
    "C:\Program Files\Git\cmd\git.exe"
)
if ($gitExe -and (Test-Path -LiteralPath (Join-Path $repoRoot ".git"))) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $dirty = & $gitExe -C $repoRoot status -s -- $selected.Name 2>$null
    $ErrorActionPreference = $prevEap
    if ($dirty) {
        Write-Host ""
        Write-Host "[!] CẢNH BÁO GIT CHECKPOINT: Dự án '$($selected.Name)' đang có thay đổi chưa commit:" -ForegroundColor Yellow
        $dirty | Select-Object -First 8 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkYellow }
        Write-Host "    Khuyến nghị commit mốc an toàn trước khi giao task mới cho Antigravity." -ForegroundColor Yellow
    } else {
        Write-Host "[v] Git checkpoint sạch cho dự án này." -ForegroundColor Green
    }
}

if ($InitOnly) {
    Show-Prompts
    Write-Host "[v] Hoàn tất chế độ -InitOnly (không khởi chạy gemini-hands serve)." -ForegroundColor Green
    exit 0
}

# 3. Kiểm tra gemini-hands & Tailscale
$ghExe = Find-Executable -Name "gemini-hands" -FallbackPaths @(
    "$env:LOCALAPPDATA\gemini-hands\gemini-hands.exe",
    "$env:USERPROFILE\.gemini-hands\bin\gemini-hands.exe"
)
if (-not $ghExe) {
    Write-Host "[X] Chưa tìm thấy gemini-hands.exe trên máy!" -ForegroundColor Red
    Write-Host "    Hãy cài đặt tại %LOCALAPPDATA%\gemini-hands\gemini-hands.exe rồi chạy lại." -ForegroundColor Yellow
    exit 1
}

$tsExe = Find-Executable -Name "tailscale" -FallbackPaths @(
    "C:\Program Files\Tailscale\tailscale.exe"
)
if (-not $tsExe) {
    Write-Host "[!] Lưu ý: Chưa phát hiện Tailscale trên máy này." -ForegroundColor Yellow
    Write-Host "    Nếu chạy chế độ tailscale, hãy cài Tailscale (winget install Tailscale.Tailscale) và đăng nhập trước." -ForegroundColor DarkYellow
} else {
    $tsStatus = & $tsExe status 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[!] Tailscale đã cài nhưng chưa kết nối (Connected). Hãy mở app Tailscale ở khay hệ thống và đăng nhập." -ForegroundColor Yellow
    } else {
        $tsHost = ""
        try {
            $tsJson = & $tsExe status --json 2>$null | ConvertFrom-Json
            if ($tsJson.Self.DNSName) {
                $tsHost = $tsJson.Self.DNSName.TrimEnd('.')
            }
        } catch {}
        if ($tsHost) {
            Write-Host "[v] Tailscale đang kết nối: https://$tsHost/mcp" -ForegroundColor Green
        } else {
            Write-Host "[v] Tailscale đang kết nối." -ForegroundColor Green
        }
    }
}

Show-Prompts

# 4. Dừng phiên cũ (nếu có) và chạy phiên mới (KHÔNG bật --yolo)
Write-Host "[*] Đang dừng phiên gemini-hands cũ (nếu đang chạy)..." -ForegroundColor DarkGray
& $ghExe stop 2>$null | Out-Null

Write-Host "[*] Khởi chạy gemini-hands serve cho workspace: $projectPath" -ForegroundColor Green
Write-Host "    (Nhấn Ctrl+C để dừng máy chủ khi xong việc)" -ForegroundColor DarkGray
Write-Host ""
& $ghExe serve --workspace $projectPath
