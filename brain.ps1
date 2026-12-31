<#
.SYNOPSIS
    Khởi động nhanh Gemini Web (Brain) qua gemini-hands MCP cho từng dự án con trong E:\Antigravity (hỗ trợ tối đa 2 Slot song song).
.DESCRIPTION
    - Hỗ trợ 2 Slot cách ly cứng trên cùng 1 máy tính:
        * Slot 1 (mặc định): cổng cục bộ 7676 <-> Tailscale Funnel :443  (https://<host>/mcp)
        * Slot 2 (song song): cổng cục bộ 7677 <-> Tailscale Funnel :8443 (https://<host>:8443/mcp)
    - Tự động chặn nếu 2 Slot đang mở trùng cùng 1 dự án (tránh ghi đè docs/specs/).
    - Chỉ dừng tiến trình đang giữ đúng cổng của Slot được chọn (KHÔNG tắt Slot kia).
    - Tự động quét các dự án đánh số (1., 2., ..., N.) trong thư mục gốc Monorepo.
    - Lazy-init AGENTS.md, docs/specs/, docs/reports/ (không ghi đè file đã có).
    - Kiểm tra trạng thái Git của dự án trước khi mở phiên.
    - Khởi động gemini-hands serve --workspace "<dự-án>" --port <port> ở chế độ an toàn (không bật --yolo).
.PARAMETER Project
    Chọn trực tiếp theo số thứ tự (vd: 6) hoặc một phần tên thư mục dự án.
.PARAMETER Slot
    Chọn Slot chạy song song: 1 (cổng 7676, mặc định) hoặc 2 (cổng 7677).
.PARAMETER ListOnly
    Chỉ liệt kê danh sách các dự án đánh số và trạng thái các Slot đang chạy rồi thoát.
.PARAMETER InitOnly
    Chỉ chạy bước khởi tạo AGENTS.md + docs/specs/ + docs/reports/ cho dự án được chọn, không start server.
#>
param(
    [string]$Project = "",
    [ValidateSet(0, 1, 2)]
    [int]$Slot = 0,
    [switch]$ListOnly,
    [switch]$InitOnly
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

$repoRoot = $PSScriptRoot
$templatesDir = Join-Path $repoRoot "templates"
$ghStateDir = Join-Path $env:USERPROFILE ".gemini-hands"
$slotsStateFile = Join-Path $ghStateDir "slots.json"

$slotConfig = @{
    1 = @{ LocalPort = 7676; HttpsPort = 443;  HomeDir = $ghStateDir;                  AuditFile = "audit_slot1.jsonl"; Suffix = "" }
    2 = @{ LocalPort = 7677; HttpsPort = 8443; HomeDir = "$ghStateDir-slot2";          AuditFile = "audit_slot2.jsonl"; Suffix = "-slot2" }
}

function Ensure-SlotConfig {
    param(
        [int]$SlotNumber,
        [string]$SlotHomeDir,
        [int]$LocalPort,
        [int]$HttpsPort,
        [string]$TailscaleHost
    )
    if ($SlotNumber -eq 1) { return }
    if (-not (Test-Path -LiteralPath $SlotHomeDir)) {
        New-Item -ItemType Directory -Path $SlotHomeDir -Force | Out-Null
    }
    $customUrlFile = Join-Path $SlotHomeDir "public_url.txt"
    $customPublicUrl = ""
    if (Test-Path -LiteralPath $customUrlFile) {
        $customPublicUrl = (Get-Content -LiteralPath $customUrlFile -Raw -Encoding UTF8).Trim().TrimEnd('/')
    }

    $srcCfgPath = Join-Path $ghStateDir "config.json"
    $dstCfgPath = Join-Path $SlotHomeDir "config.json"
    if (Test-Path -LiteralPath $srcCfgPath) {
        try {
            $cfg = Get-Content -LiteralPath $srcCfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $cfg.listenPort = $LocalPort
            # Dùng connect="public" cho Slot 2 để gemini-hands giữ nguyên publicBaseUrl (Vercel proxy hoặc :8443)
            $cfg.connect = "public"
            if (-not [string]::IsNullOrWhiteSpace($customPublicUrl)) {
                $cfg.publicBaseUrl = $customPublicUrl
            } elseif ($TailscaleHost) {
                $cfg.publicBaseUrl = "https://$TailscaleHost`:$HttpsPort"
            } elseif ($cfg.publicBaseUrl) {
                $base = ([string]$cfg.publicBaseUrl).TrimEnd('/') -replace ':\d+$', ''
                $cfg.publicBaseUrl = "$base`:$HttpsPort"
            }
            $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
            [System.IO.File]::WriteAllText($dstCfgPath, ($cfg | ConvertTo-Json -Depth 10), $utf8NoBom)
        } catch {}
    }
    $srcAuth = Join-Path $ghStateDir "auth.json"
    $dstAuth = Join-Path $SlotHomeDir "auth.json"
    if ((Test-Path -LiteralPath $srcAuth) -and (-not (Test-Path -LiteralPath $dstAuth))) {
        Copy-Item -LiteralPath $srcAuth -Destination $dstAuth
    }
}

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

function Get-PortListeningPids {
    param([int]$Port)
    try {
        $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        if ($conns) {
            return @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 })
        }
    } catch {}
    return @()
}

function Load-SlotsState {
    $state = @{}
    if (Test-Path -LiteralPath $slotsStateFile) {
        try {
            $raw = Get-Content -LiteralPath $slotsStateFile -Raw -Encoding UTF8
            if (-not [string]::IsNullOrWhiteSpace($raw)) {
                $obj = $raw | ConvertFrom-Json
                foreach ($prop in $obj.PSObject.Properties) {
                    $state[$prop.Name] = @{
                        project_name = [string]$prop.Value.project_name
                        project_path = [string]$prop.Value.project_path
                        port         = [int]$prop.Value.port
                        updated_at   = [string]$prop.Value.updated_at
                    }
                }
            }
        } catch {}
    }

    # Tự dọn các slot đã tắt (cổng không còn tiến trình lắng nghe)
    $liveState = @{}
    foreach ($slotKey in @("1", "2")) {
        $port = $slotConfig[[int]$slotKey].LocalPort
        $pids = Get-PortListeningPids -Port $port
        if ($pids.Count -gt 0) {
            if ($state.ContainsKey($slotKey)) {
                $liveState[$slotKey] = $state[$slotKey]
            } else {
                $liveState[$slotKey] = @{
                    project_name = "(đang chạy bên ngoài brain.ps1)"
                    project_path = ""
                    port         = $port
                    updated_at   = ""
                }
            }
        }
    }
    return $liveState
}

function Save-SlotsState {
    param([hashtable]$State)
    if (-not (Test-Path -LiteralPath $ghStateDir)) {
        New-Item -ItemType Directory -Path $ghStateDir -Force | Out-Null
    }
    $json = $State | ConvertTo-Json -Depth 4
    if ([string]::IsNullOrWhiteSpace($json)) { $json = "{}" }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($slotsStateFile, $json, $utf8NoBom)
}

function Stop-ProcessOnPort {
    param([int]$Port)
    $pids = Get-PortListeningPids -Port $Port
    foreach ($procId in $pids) {
        try {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        } catch {}
    }
    if ($pids.Count -gt 0) {
        Start-Sleep -Milliseconds 400
    }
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
    param(
        [int]$ActiveSlot,
        [string]$ProjectName
    )
    Write-Host ""
    Write-Host "================ 3 PROMPT SIÊU NGẮN (SLOT $ActiveSlot — $ProjectName) ================" -ForegroundColor Cyan
    Write-Host "[!] Lưu ý khi chạy song song 2 dự án:" -ForegroundColor Magenta
    Write-Host "    - Trên Gemini Web: mỗi tab CHỈ bật đúng 1 Connector của Slot $ActiveSlot (tắt Connector Slot kia)." -ForegroundColor DarkGray
    Write-Host "    - Trên Antigravity: CHỈ git add trong thư mục '$ProjectName/', KHÔNG chạy sync_push.bat khi Slot kia đang dở việc." -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "[1. Mở phiên / Viết SPEC -> dán vào Gemini Web]" -ForegroundColor Yellow
    Write-Host 'Gọi workspace_context trước để nạp luật dự án. Dùng code_outline trước khi read_file. Yêu cầu: <mô tả ngắn>. Kiểm tra code liên quan, ghi docs/specs/task_XX.md (tối đa 5 file được sửa, bước logic rõ, lệnh test cụ thể), rồi đề xuất model Antigravity phù hợp và 1 đoạn prompt giao việc ngắn gọn.' -ForegroundColor White
    Write-Host ""
    Write-Host "[2. Giao việc -> dán vào Antigravity]" -ForegroundColor Yellow
    Write-Host 'Đọc docs/specs/task_XX.md và thực thi đúng phạm vi file cho phép. Tối đa 2 lần thử sửa test; nếu lỗi ngoài phạm vi hoặc vẫn fail thì dừng ngay. Ghi kết quả (file đã sửa, tóm tắt log PASS hoặc 30 dòng cuối nếu FAIL, commit hash nếu PASS) vào docs/reports/report_XX.md.' -ForegroundColor White
    Write-Host ""
    Write-Host "[3. Nghiệm thu -> dán vào Gemini Web]" -ForegroundColor Yellow
    Write-Host 'Đọc docs/reports/report_XX.md và chạy git diff để nghiệm thu task_XX. Không chạy lại test trừ khi log bất thường. Nếu đạt thì báo đóng mốc (kèm mục cần surgical edit vào đặc tả chuẩn nếu là cuối giai đoạn); nếu chưa đạt thì viết docs/specs/task_XX_fix.md ngắn gọn.' -ForegroundColor White
    Write-Host "==================================================================================" -ForegroundColor Cyan
    Write-Host ""
}

$projects = Get-NumberedProjects -Root $repoRoot
if ($projects.Count -eq 0) {
    Write-Host "[X] Không tìm thấy thư mục dự án đánh số (1., 2., ...) trong $repoRoot" -ForegroundColor Red
    exit 1
}

$liveSlots = Load-SlotsState

if ($ListOnly) {
    Write-Host "Danh sách dự án trong $repoRoot`:" -ForegroundColor Cyan
    foreach ($p in $projects) {
        Write-Host "  - $($p.Name)"
    }
    Write-Host ""
    Write-Host "Trạng thái các Slot hiện tại:" -ForegroundColor Cyan
    foreach ($k in @("1", "2")) {
        $pNum = $slotConfig[[int]$k].LocalPort
        if ($liveSlots.ContainsKey($k)) {
            Write-Host "  - Slot $k (cổng $pNum): ĐANG CHẠY -> $($liveSlots[$k].project_name)" -ForegroundColor Green
        } else {
            Write-Host "  - Slot $k (cổng $pNum): Trống" -ForegroundColor DarkGray
        }
    }
    exit 0
}

Write-Host ""
Write-Host "==================================================================" -ForegroundColor Cyan
Write-Host "  GEMINI HANDS - BẬT BỘ NÃO GEMINI WEB (HỖ TRỢ 2 SLOT SONG SONG) " -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor Cyan
Write-Host ""

foreach ($k in @("1", "2")) {
    $pNum = $slotConfig[[int]$k].LocalPort
    $hPort = $slotConfig[[int]$k].HttpsPort
    if ($liveSlots.ContainsKey($k)) {
        Write-Host "  [Slot $k | :$pNum <-> HTTPS :$hPort] ĐANG CHẠY -> $($liveSlots[$k].project_name)" -ForegroundColor Green
    } else {
        Write-Host "  [Slot $k | :$pNum <-> HTTPS :$hPort] Trống" -ForegroundColor DarkGray
    }
}
Write-Host ""

# Chọn Slot (mặc định 1 nếu truyền -Project mà không truyền -Slot)
if ($Slot -eq 0) {
    if (-not [string]::IsNullOrWhiteSpace($Project)) {
        $Slot = 1
    } else {
        $slotInput = Read-Host "Chọn Slot chạy (1 = cổng 7676 [mặc định], 2 = cổng 7677 song song)"
        if ([string]::IsNullOrWhiteSpace($slotInput)) {
            $Slot = 1
        } elseif ($slotInput.Trim() -eq "1" -or $slotInput.Trim() -eq "2") {
            $Slot = [int]$slotInput.Trim()
        } else {
            Write-Host "[X] Slot không hợp lệ: '$slotInput'. Chỉ hỗ trợ 1 hoặc 2." -ForegroundColor Red
            exit 1
        }
    }
}

$activeCfg = $slotConfig[$Slot]
$localPort = $activeCfg.LocalPort
$httpsPort = $activeCfg.HttpsPort
$auditLogPath = Join-Path $ghStateDir $activeCfg.AuditFile
$otherSlot = if ($Slot -eq 1) { 2 } else { 1 }

# Chọn Dự án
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
    Write-Host "Chọn dự án muốn gắn vào Slot $Slot (cổng $localPort):" -ForegroundColor Yellow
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

# Chặn mở trùng 1 dự án trên cả 2 Slot (tránh ghi đè docs/specs/)
$otherKey = [string]$otherSlot
if (-not $InitOnly -and $liveSlots.ContainsKey($otherKey)) {
    $otherPath = [string]$liveSlots[$otherKey].project_path
    if (-not [string]::IsNullOrWhiteSpace($otherPath) -and ($otherPath.TrimEnd('\') -ieq $projectPath.TrimEnd('\'))) {
        Write-Host ""
        Write-Host "[X] XUNG ĐỘT SLOT: Dự án '$($selected.Name)' đang chạy ở Slot $otherSlot (cổng $($slotConfig[$otherSlot].LocalPort))!" -ForegroundColor Red
        Write-Host "    Không cho phép mở cùng 1 dự án trên 2 Slot để tránh ghi đè docs/specs/ và xung đột Git." -ForegroundColor Yellow
        exit 1
    }
}

Write-Host "[v] Đã chọn Slot $Slot (cổng $localPort) -> Dự án: $($selected.Name)" -ForegroundColor Green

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
    Show-Prompts -ActiveSlot $Slot -ProjectName $selected.Name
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

$tsHost = ""
$tsExe = Find-Executable -Name "tailscale" -FallbackPaths @(
    "C:\Program Files\Tailscale\tailscale.exe"
)
if (-not $tsExe) {
    Write-Host "[!] Lưu ý: Chưa phát hiện Tailscale trên máy này." -ForegroundColor Yellow
} else {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $tsStatus = & $tsExe status 2>&1
    $tsExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap

    if ($tsExit -ne 0) {
        Write-Host "[!] Tailscale đã cài nhưng chưa kết nối (Connected). Hãy mở app Tailscale ở khay hệ thống và đăng nhập." -ForegroundColor Yellow
    } else {
        $tsHost = ""
        try {
            $tsJson = & $tsExe status --json 2>$null | ConvertFrom-Json
            if ($tsJson.Self.DNSName) {
                $tsHost = $tsJson.Self.DNSName.TrimEnd('.')
            }
        } catch {}
        $customUrlFile = Join-Path $activeCfg.HomeDir "public_url.txt"
        if (Test-Path -LiteralPath $customUrlFile) {
            $customUrl = (Get-Content -LiteralPath $customUrlFile -Raw -Encoding UTF8).Trim().TrimEnd('/')
            if (-not [string]::IsNullOrWhiteSpace($customUrl)) {
                Write-Host "[v] Slot $Slot MCP URL (riêng biệt): $customUrl/mcp" -ForegroundColor Green
            }
        } elseif ($tsHost) {
            $mcpUrl = if ($httpsPort -eq 443) { "https://$tsHost/mcp" } else { "https://$tsHost`:$httpsPort/mcp" }
            Write-Host "[v] Tailscale Slot $Slot URL: $mcpUrl" -ForegroundColor Green
        }
        $funnelOut = (& $tsExe funnel status 2>$null | Out-String)
        $expectedFunnelPort = if ($Slot -eq 2 -and (Test-Path -LiteralPath (Join-Path $activeCfg.HomeDir "host_relay.py")) -and (Test-Path -LiteralPath (Join-Path $activeCfg.HomeDir "public_url.txt"))) { 7678 } else { $localPort }
        if ($funnelOut -notmatch ":$expectedFunnelPort\b") {
            Write-Host "[!] Tailscale Funnel chưa trỏ vào cổng $expectedFunnelPort cho Slot $Slot." -ForegroundColor Yellow
            if ($httpsPort -eq 443) {
                Write-Host "    Chạy 1 lần: tailscale funnel --bg --yes $expectedFunnelPort" -ForegroundColor DarkYellow
            } else {
                Write-Host "    Chạy 1 lần: tailscale funnel --bg --https=$httpsPort --yes $expectedFunnelPort" -ForegroundColor DarkYellow
            }
        }
    }
}

Show-Prompts -ActiveSlot $Slot -ProjectName $selected.Name

# 4. Chuẩn bị config cô lập cho Slot (để OAuth / publicBaseUrl / http.json không đè lên nhau)
$slotHomeDir = $activeCfg.HomeDir
Ensure-SlotConfig -SlotNumber $Slot -SlotHomeDir $slotHomeDir -LocalPort $localPort -HttpsPort $httpsPort -TailscaleHost $tsHost

# Chỉ dừng tiến trình đang chiếm ĐÚNG cổng của Slot này (KHÔNG chạm Slot kia)
Write-Host "[*] Kiểm tra & giải phóng cổng $localPort (Slot $Slot — giữ nguyên Slot $otherSlot)..." -ForegroundColor DarkGray
Stop-ProcessOnPort -Port $localPort

# Cập nhật trạng thái Slot & đặt tiêu đề cửa sổ phân biệt rõ 2 Slot
$liveSlots = Load-SlotsState
$liveSlots[[string]$Slot] = @{
    project_name = $selected.Name
    project_path = $projectPath
    port         = $localPort
    updated_at   = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
}
Save-SlotsState -State $liveSlots

try {
    $Host.UI.RawUI.WindowTitle = "Gemini Brain [Slot $Slot | :$localPort] - $($selected.Name)"
} catch {}

Write-Host "[*] Khởi chạy gemini-hands serve [Slot $Slot | port $localPort] cho workspace: $projectPath" -ForegroundColor Green
Write-Host "    GEMINI_HANDS_HOME = $slotHomeDir" -ForegroundColor DarkGray
Write-Host "    (Nhấn Ctrl+C để dừng Slot $Slot khi xong việc)" -ForegroundColor DarkGray
Write-Host ""

$prevGhHome = $env:GEMINI_HANDS_HOME
$relayProc = $null
try {
    # Nếu Slot 2 dùng Vercel proxy (public_url.txt + host_relay.py), tự bật Host relay cổng 7678 -> 7677
    $relayScript = Join-Path $slotHomeDir "host_relay.py"
    $customUrlFile = Join-Path $slotHomeDir "public_url.txt"
    if ($Slot -eq 2 -and (Test-Path -LiteralPath $relayScript) -and (Test-Path -LiteralPath $customUrlFile)) {
        $relayHost = ((Get-Content -LiteralPath $customUrlFile -Raw -Encoding UTF8).Trim() -replace '^https?://', '').TrimEnd('/')
        # Tránh WindowsApps\python.exe (stub Microsoft Store) — ưu tiên Python thật
        $pyCandidates = @(
            (Join-Path $repoRoot "6. Moc_ai_assistant_NoiThat\.venv\Scripts\python.exe"),
            (Join-Path $repoRoot "5. Trợ lý AI\.venv\Scripts\python.exe"),
            (Join-Path $repoRoot "3. Bot trade coin\.venv\Scripts\python.exe"),
            "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
            "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
            "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe",
            "C:\Python312\python.exe",
            "C:\Python311\python.exe"
        )
        $pyExe = $null
        foreach ($cand in $pyCandidates) {
            if ($cand -and (Test-Path -LiteralPath $cand)) { $pyExe = $cand; break }
        }
        if (-not $pyExe) {
            $cmdPy = Get-Command python -ErrorAction SilentlyContinue
            if ($cmdPy -and ($cmdPy.Source -notlike "*\WindowsApps\*")) { $pyExe = $cmdPy.Source }
        }
        if ($pyExe -and $relayHost) {
            Stop-ProcessOnPort -Port 7678
            $relayProc = Start-Process -FilePath $pyExe -ArgumentList "`"$relayScript`"","7678","$localPort","$relayHost" -PassThru -WindowStyle Hidden
            $relayReady = $false
            for ($i = 0; $i -lt 10; $i++) {
                Start-Sleep -Milliseconds 200
                if ((Get-PortListeningPids -Port 7678).Count -gt 0) { $relayReady = $true; break }
            }
            if ($relayReady) {
                Write-Host "[v] Đã bật Host relay cục bộ :7678 -> :$localPort (Host: $relayHost)" -ForegroundColor Green
            } else {
                Write-Host "[!] CẢNH BÁO: Host relay :7678 không khởi động được ($pyExe)!" -ForegroundColor Red
            }
        } else {
            Write-Host "[!] CẢNH BÁO: Không tìm thấy python.exe thật để chạy Host relay :7678!" -ForegroundColor Red
        }
    }

    $env:GEMINI_HANDS_HOME = $slotHomeDir
    & $ghExe serve --workspace $projectPath --port $localPort --audit-log $auditLogPath
} finally {
    if ($relayProc -and -not $relayProc.HasExited) {
        Stop-Process -Id $relayProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($null -eq $prevGhHome) {
        Remove-Item Env:GEMINI_HANDS_HOME -ErrorAction SilentlyContinue
    } else {
        $env:GEMINI_HANDS_HOME = $prevGhHome
    }
    $afterSlots = Load-SlotsState
    if ($afterSlots.ContainsKey([string]$Slot)) {
        $afterSlots.Remove([string]$Slot)
    }
    Save-SlotsState -State $afterSlots
}
