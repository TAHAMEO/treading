# Uses MarketMind.bat the way an owner would, on a computer that has never seen it. Used by the GitHub check.
$env:MM_NO_PAUSE = '1'
$bat = Join-Path $PSScriptRoot '..\MarketMind.bat' | Resolve-Path
$url = 'http://127.0.0.1:8750'

function Try-Start($name, $limit, $flags) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process cmd -ArgumentList "/c `"`"$bat`" $flags > `"$name.txt`" 2>&1`"" -PassThru -WindowStyle Hidden
    while ($clock.Elapsed.TotalSeconds -lt $limit) {
        try {
            $o = Invoke-RestMethod "$url/api/overview" -TimeoutSec 3
            $page = Invoke-WebRequest -UseBasicParsing $url
            if ($page.Content -notmatch 'MarketMind') { throw 'no page' }
            $live = ($o.instruments | Where-Object symbol -eq 'DEMO-GOLD').bid
            if ($live) { "::notice::$name start worked in $([int]$clock.Elapsed.TotalSeconds)s, version $($o.version), practice price $live, problems: $($o.system_errors.Count)"; return $true | Out-Null }
        } catch { }
        if ($p.HasExited) { break }
        Start-Sleep 1
    }
    Get-Content "$name.txt" | Select-Object -Last 9 | ForEach-Object { "::error::$name $_" }
    exit 1
}
function Stop-App { Get-Process marketmind -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 2 }

Try-Start 'first' 600 '--no-window --offline'
Stop-App
Try-Start 'second' 60 '--no-window --offline'
$links = Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'MarketMind.lnk')
$data = Test-Path (Join-Path $env:LOCALAPPDATA 'MarketMind\data')
"::notice::shortcut: $links, records folder: $data"
$mcp = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' | & "$env:LOCALAPPDATA\MarketMind\app\.venv\Scripts\python.exe" -m marketmind mcp 2>$null
if ("$mcp" -match 'serverInfo') { '::notice::Claude connection answers' } else { "::error::Claude connection did not answer: $mcp"; exit 1 }
Stop-App
# The app is closed now. Saying "connect" to Claude must bring it back.
$said = & "$env:LOCALAPPDATA\MarketMind\app\.venv\Scripts\python.exe" (Join-Path $PSScriptRoot 'connect_check.py') "LOCALAPPDATA=$env:LOCALAPPDATA" 2>&1 | Select-Object -Last 1
if ("$said" -match 'app started by it: True') { "::notice::$said" } else { "::error::connect did not work: $said"; exit 1 }
Stop-App
exit 0
