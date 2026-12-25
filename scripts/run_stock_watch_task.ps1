# Local 2-hour stock & availability watch runner (Windows Task Scheduler).
# Pure script (no LLM session): git pull -> stock_watch.py -> build check -> commit & push.
# Safe against overlap (named Mutex) and concurrent remote pushes (rebase abort on conflict).

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$logDir = Join-Path $repoRoot ".superpowers\stock-watch-logs"
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
$stamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$logFile = Join-Path $logDir ("stock-watch_" + $stamp + ".log")

# Rotate old logs, keep latest 40
Get-ChildItem $logDir -Filter "stock-watch_*.log" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip 40 |
    Remove-Item -Force -ErrorAction SilentlyContinue

function Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $logFile -Value $line -Encoding UTF8
}

$mutex = New-Object System.Threading.Mutex($false, "Local\AIYangmaoStockWatch2hMutex")
$locked = $false
try {
    $locked = $mutex.WaitOne(0)
    if (-not $locked) {
        Log "Another stock watch instance is running; exiting immediately."
        exit 0
    }

    $env:PYTHONIOENCODING = "utf-8"
    $bundledPy = Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
    if (Test-Path $bundledPy) { $py = $bundledPy } else { $py = "python" }
    Log ("Python: " + $py)

    # 1. Ensure clean data working tree and sync with origin/main
    & git diff --quiet -- data/ 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Log "ABORT: uncommitted local changes exist in data/; refuse to mix with automated commit."
        exit 2
    }
    $fetchOut = & git fetch origin main 2>&1 | Out-String
    Log $fetchOut.Trim()
    if ($LASTEXITCODE -ne 0) { Log "ABORT: git fetch failed (network)."; exit 1 }

    $pullOut = & git pull --rebase origin main 2>&1 | Out-String
    Log $pullOut.Trim()
    if ($LASTEXITCODE -ne 0) {
        & git rebase --abort 2>&1 | Out-Null
        Log "ABORT: git pull --rebase failed/conflicted; aborted safely."
        exit 1
    }

    # 2. Run stock watch
    Log "Running scripts/stock_watch.py ..."
    $watchOut = & $py -X utf8 scripts/stock_watch.py 2>&1 | Out-String
    Log $watchOut
    if ($LASTEXITCODE -ne 0) {
        Log ("ABORT: stock_watch exited with code " + $LASTEXITCODE + " (safety gate or error). No commit made.")
        exit $LASTEXITCODE
    }

    # 3. Verify static build works with updated data
    $buildOut = & $py -X utf8 scripts/build.py 2>&1 | Out-String
    Log $buildOut
    if ($LASTEXITCODE -ne 0) { Log "ABORT: build.py failed; no push made."; exit 1 }

    # 4. Commit and push safely
    & git add data/offers.json data/meta.json
    & git diff --cached --quiet -- data/offers.json data/meta.json
    if ($LASTEXITCODE -eq 0) {
        Log "No data changes to commit."
        exit 0
    }
    $commitOut = & git commit -m "chore: 2h local stock and availability watch" 2>&1 | Out-String
    Log $commitOut.Trim()
    if ($LASTEXITCODE -ne 0) { Log "ABORT: git commit failed."; exit 1 }

    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $rebaseOut = & git pull --rebase origin main 2>&1 | Out-String
        Log $rebaseOut.Trim()
        if ($LASTEXITCODE -ne 0) {
            & git rebase --abort 2>&1 | Out-Null
            Log "ABORT: rebase onto origin/main conflicted (concurrent collector); skipped this push, next run will re-check."
            exit 0
        }
        $pushOut = & git push origin main 2>&1 | Out-String
        Log $pushOut.Trim()
        if ($LASTEXITCODE -eq 0) {
            Log "SUCCESS: pushed local stock watch update to origin/main."
            exit 0
        }
        Start-Sleep -Seconds 5
    }
    Log "ABORT: git push failed after 2 attempts."
    exit 1
}
finally {
    if ($locked) { $mutex.ReleaseMutex() | Out-Null }
    $mutex.Dispose()
}
