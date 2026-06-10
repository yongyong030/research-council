# qdrant_serve.ps1 — start the Qdrant server (idempotent).
# RAG (MCP search + ingest + council) needs the server up; embedded mode single-locks and breaks under concurrency.
# Run once per boot:  powershell -ExecutionPolicy Bypass -File scripts\qdrant_serve.ps1

$ErrorActionPreference = "Stop"
# Point these at your install via env, or edit the defaults.
$exe = if ($env:RC_QDRANT_EXE)    { $env:RC_QDRANT_EXE }    else { (Get-Command qdrant.exe -ErrorAction SilentlyContinue).Source }
$cfg = if ($env:RC_QDRANT_CONFIG) { $env:RC_QDRANT_CONFIG } else { Join-Path $PSScriptRoot "qdrant-server.yaml" }
if (-not $exe) { Write-Host "qdrant.exe not found — set RC_QDRANT_EXE"; exit 1 }

# already up?
try {
    Invoke-RestMethod -Uri "http://127.0.0.1:6333/collections" -TimeoutSec 3 | Out-Null
    Write-Host "qdrant already running on :6333"
    exit 0
} catch { }

Start-Process -FilePath $exe -ArgumentList @('--config-path', $cfg) `
    -WorkingDirectory (Split-Path $exe) `
    -RedirectStandardOutput "C:\Users\USER\qdrant_server.log" `
    -RedirectStandardError  "C:\Users\USER\qdrant_server.err.log" `
    -WindowStyle Hidden

Start-Sleep -Seconds 6
try {
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:6333/collections" -TimeoutSec 5
    $names = ($r.result.collections | ForEach-Object { $_.name }) -join ', '
    Write-Host "qdrant started on :6333 — collections: $names"
} catch {
    Write-Host "FAILED to start. See C:\Users\USER\qdrant_server.err.log"
    Get-Content "C:\Users\USER\qdrant_server.err.log" -Tail 10 -ErrorAction SilentlyContinue
    exit 1
}
