Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$appDir = Join-Path $repoRoot "iphone-web"

if (-not (Test-Path $appDir)) {
    throw "iphone-web 目录不存在：$appDir"
}

Push-Location $appDir
try {
    bun install
    if ($LASTEXITCODE -ne 0) {
        throw "bun install 失败，退出码：$LASTEXITCODE"
    }
    bun run build
    if ($LASTEXITCODE -ne 0) {
        throw "bun run build 失败，退出码：$LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
