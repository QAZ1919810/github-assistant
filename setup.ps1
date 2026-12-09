<#
    setup.ps1 - github-assistant 一键环境准备脚本

    用法（在项目根目录执行）：
        powershell -ExecutionPolicy Bypass -File setup.ps1

    执行步骤：
        1. 定位 Python 3.12 解释器
        2. 创建 .venv 虚拟环境
        3. 从可用镜像源安装依赖
        4. 若 .env 不存在则由 .env.example 生成
        5. 运行环境自检
#>

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

$Mirror = "https://mirrors.aliyun.com/pypi/simple/"
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"

Write-Host ""
Write-Host "=== GitHub Assistant - Environment Setup ===" -ForegroundColor Cyan
Write-Host "Project root: $Root"
Write-Host ""

# ---------------------------------------------------------------- 1. 定位 Python
Write-Host "[1/5] Locating Python 3.12 ..." -ForegroundColor Yellow

$pythonExe = $null
$pythonArgs = @()

$candidates = @(
    @{ Exe = "E:\dev\python\python3.12.0\python.exe"; Args = @() },
    @{ Exe = "py";  Args = @("-3.12") },
    @{ Exe = "python"; Args = @() }
)

foreach ($c in $candidates) {
    if ($c.Exe -ne "py" -and -not (Test-Path $c.Exe)) {
        if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
    }
    try {
        $probe = & $c.Exe @($c.Args) -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
        if ($probe -eq "3.12") {
            $pythonExe = $c.Exe
            $pythonArgs = $c.Args
            Write-Host "      Found: $($c.Exe) $($c.Args -join ' ') (Python 3.12)" -ForegroundColor Green
            break
        }
    } catch { }
}

if (-not $pythonExe) {
    Write-Host "      ERROR: Python 3.12 not found." -ForegroundColor Red
    Write-Host "      Install Python 3.12 or edit the candidate list at the top of this script." -ForegroundColor Red
    exit 1
}

# ---------------------------------------------------------------- 2. 创建虚拟环境
Write-Host "[2/5] Creating virtual environment ..." -ForegroundColor Yellow

if (Test-Path $VenvPython) {
    Write-Host "      .venv already exists, skipping creation." -ForegroundColor DarkGray
} else {
    & $pythonExe @pythonArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host "      ERROR: failed to create .venv" -ForegroundColor Red
        exit 1
    }
    Write-Host "      .venv created." -ForegroundColor Green
}

# ---------------------------------------------------------------- 3. 安装依赖
Write-Host "[3/5] Installing dependencies (mirror: aliyun) ..." -ForegroundColor Yellow

& $VenvPython -m pip install --upgrade pip --quiet -i $Mirror --trusted-host mirrors.aliyun.com
& $VenvPython -m pip install -r requirements.txt -i $Mirror --trusted-host mirrors.aliyun.com
if ($LASTEXITCODE -ne 0) {
    Write-Host "      ERROR: dependency installation failed. Check network or mirror settings." -ForegroundColor Red
    exit 1
}
Write-Host "      Dependencies installed." -ForegroundColor Green

# ---------------------------------------------------------------- 4. 准备 .env
Write-Host "[4/5] Preparing .env ..." -ForegroundColor Yellow

if (Test-Path ".env") {
    Write-Host "      .env already exists, keeping it untouched." -ForegroundColor DarkGray
} elseif (Test-Path ".env.example") {
    Copy-Item ".env.example" ".env"
    Write-Host "      .env created from .env.example." -ForegroundColor Green
    Write-Host "      Fill in credentials later; the app runs in offline mode without them." -ForegroundColor DarkGray
} else {
    Write-Host "      WARNING: .env.example not found, skipping." -ForegroundColor Yellow
}

# ---------------------------------------------------------------- 5. 环境自检
Write-Host "[5/5] Running self-check ..." -ForegroundColor Yellow
Write-Host ""

if (Test-Path "run.py") {
    & $VenvPython run.py check
} else {
    & $VenvPython -c "import sys; print('Python', sys.version.split()[0]); print('Self-check script (run.py) not present yet.')"
}

Write-Host ""
Write-Host "=== Setup finished ===" -ForegroundColor Cyan
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  .venv\Scripts\python.exe run.py demo     # run full pipeline without credentials"
Write-Host "  .venv\Scripts\python.exe run.py index    # build index (needs credentials)"
Write-Host "  .venv\Scripts\python.exe run.py query    # ask questions"
Write-Host ""
