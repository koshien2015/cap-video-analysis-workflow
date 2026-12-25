# cap-game-analysis を Windows で動かす準備をする。何度実行してもよい。
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1         # NVIDIA GPU
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1 -Cpu    # GPU なし
param([switch]$Cpu)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
        [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Invoke-Checked([string]$Title, [scriptblock]$Command) {
    Write-Host "== $Title"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Title に失敗しました（終了コード $LASTEXITCODE）" }
}

function Install-Tool([string]$Command, [string]$Id) {
    if (Get-Command $Command -ErrorAction SilentlyContinue) { return }
    Invoke-Checked "$Command を入れる" {
        winget install --id $Id --exact --accept-source-agreements --accept-package-agreements
    }
    Update-Path
    if (-not (Get-Command $Command -ErrorAction SilentlyContinue)) {
        throw "$Command を入れましたが、まだ見つかりません。PowerShell を開き直して、もう一度実行してください"
    }
}

Install-Tool 'ffmpeg' 'Gyan.FFmpeg'
Install-Tool 'uv' 'astral-sh.uv'
Install-Tool 'node' 'OpenJS.NodeJS.LTS'
if ([version](node -p 'process.versions.node') -lt [version]'22.12') {
    throw 'アプリには Node 22.12 以上が要ります。winget upgrade OpenJS.NodeJS.LTS で更新してから、もう一度実行してください'
}
if (-not (Get-Command 'yarn.cmd' -ErrorAction SilentlyContinue)) {
    # npm.ps1 は実行ポリシーで止まることがあるので、npm.cmd を呼ぶ
    Invoke-Checked 'yarn を入れる' { npm.cmd install --global yarn@1 }
}
$yarnVersion = & yarn.cmd --version
if ($LASTEXITCODE -ne 0 -or $yarnVersion -notmatch '^1\.') {
    throw "Yarn 1 (Classic) が要ります（今は $yarnVersion）。PATH を確認してから、もう一度実行してください"
}
if (-not (Test-Path "$env:SystemRoot\System32\vcruntime140_1.dll")) {
    Invoke-Checked 'Visual C++ 再頒布可能パッケージを入れる' {
        winget install --id 'Microsoft.VCRedist.2015+.x64' --exact --accept-source-agreements --accept-package-agreements
    }
}
if (-not $Cpu -and -not (Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue)) {
    throw 'NVIDIA のドライバーが見つかりません。ドライバーを入れるか、-Cpu を付けて実行してください'
}

$python = '.\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Invoke-Checked '仮想環境を作る' { uv venv -p 3.12 } }

$extra = if ($Cpu) { '.[cpu,dev]' } else { '.[cuda,dev]' }
$device = if ($Cpu) { 'cpu' } else { 'cuda:0' }
Invoke-Checked 'パッケージを入れる' { uv pip install --python $python -e $extra }

# rtmlib が CPU 版の onnxruntime を必ず連れてくる。GPU 版と同じ場所にファイルを置いて壊し合うので、
# 両方消してから、使う方だけを入れ直す
$runtime = if ($Cpu) { 'onnxruntime>=1.18' } else { 'onnxruntime-gpu>=1.26,<1.27' }
Invoke-Checked 'ONNX Runtime を消す' { uv pip uninstall --python $python onnxruntime onnxruntime-gpu }
Invoke-Checked '使う ONNX Runtime だけを入れる' { uv pip install --python $python --no-deps $runtime }
Invoke-Checked 'アプリの部品を入れる' { yarn.cmd --cwd app install --frozen-lockfile }
Invoke-Checked '動作を確かめる' { & '.\.venv\Scripts\check-env.exe' --device $device }
Write-Host '== キャップ検出モデルを取得する'
& '.\.venv\Scripts\fetch-cap-model.exe'
if ($LASTEXITCODE -ne 0) { Write-Warning 'キャップ検出モデルは後で取得できます: uv run --no-sync fetch-cap-model' }
Write-Host '終わりました。yarn --cwd app start か、start-app.cmd のダブルクリックでアプリを開けます'
