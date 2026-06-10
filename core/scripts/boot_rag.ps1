# boot_rag.ps1 — run at logon: clean orphaned MCP processes, then start Qdrant server.
# Safe at logon because no Claude session is active yet, so killing stray RAG MCP
# instances cannot disrupt a live session. Sessions started afterwards spawn their own
# MCP which attach to the running Qdrant server (:6333).

$ErrorActionPreference = "Continue"
$log = Join-Path $env:USERPROFILE "boot_rag.log"
"=== boot_rag $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File $log -Append -Encoding utf8

# 1) kill orphaned RAG MCP python processes (this project's MCP only — not other tools/bots)
$killed = 0
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'rag_mcp_server\.py' } |
    ForEach-Object {
        try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; $killed++ } catch { }
    }
"cleaned $killed orphaned MCP processes" | Out-File $log -Append -Encoding utf8

# 2) start Qdrant server (idempotent)
& "$PSScriptRoot\qdrant_serve.ps1" *>> $log
