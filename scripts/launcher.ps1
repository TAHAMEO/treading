# Runs inside MarketMind.bat. Installs MarketMind for this Windows user, then starts it. Needs no admin rights.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$bat = $env:MM_BAT
$home_ = Join-Path $env:LOCALAPPDATA 'MarketMind'
$app = Join-Path $home_ 'app'
$uv = Join-Path $home_ 'uv\uv.exe'
$exe = Join-Path $app '.venv\Scripts\marketmind.exe'
$stamp = Join-Path $home_ 'installed.txt'
$version = '@VERSION@'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $home_ 'python'
$env:UV_CACHE_DIR = Join-Path $home_ 'cache'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_LINK_MODE = 'copy'
# Company and antivirus networks often use their own certificates, which Windows already trusts.
$env:UV_SYSTEM_CERTS = '1'

# Plain .NET calls, because some computers cannot load PowerShell's own Get-FileHash and Expand-Archive.
function Get-Sha256($path) {
    $hash = [Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($path))
    return [BitConverter]::ToString($hash).Replace('-', '')
}
function Expand-Zip($zip, $folder) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach ($entry in $archive.Entries) {
            if (-not $entry.Name) { continue }
            $target = Join-Path $folder $entry.FullName
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
        }
    } finally { $archive.Dispose() }
}
function Step($text) { Write-Host "  $text" }

try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'MarketMind needs 64-bit Windows.' }
    New-Item -ItemType Directory -Force $home_ | Out-Null

    if (-not (Test-Path $uv)) {
        Step 'Step 1 of 3: getting the installer tool (uv, free and open source)'
        $zip = Join-Path $home_ 'uv.zip'
        Invoke-WebRequest -UseBasicParsing 'https://github.com/astral-sh/uv/releases/download/@UV_VERSION@/uv-x86_64-pc-windows-msvc.zip' -OutFile $zip
        if ((Get-Sha256 $zip) -ne '@UV_SHA256@') { Remove-Item $zip; throw 'The downloaded installer tool was damaged or changed. Try again.' }
        Expand-Zip $zip (Join-Path $home_ 'uv')
        Remove-Item $zip
    }

    $current = if (Test-Path $stamp) { (Get-Content -Raw $stamp).Trim() } else { '' }
    if ($current -ne $version -or -not (Test-Path $exe)) {
        Step 'Step 2 of 3: unpacking MarketMind'
        $running = Get-Process -Name marketmind -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }
        if ($running) { throw 'MarketMind is still running. Close its black window first, then start this file again.' }
        $text = [IO.File]::ReadAllText($bat)
        $mark = '::PAYLOAD-' + 'START'
        $data = $text.Substring($text.LastIndexOf($mark) + $mark.Length) -replace '[^A-Za-z0-9+/=]', ''
        $zip = Join-Path $home_ 'app.zip'
        [IO.File]::WriteAllBytes($zip, [Convert]::FromBase64String($data))
        if ((Get-Sha256 $zip) -ne '@PAYLOAD_SHA256@') { Remove-Item $zip; throw 'This file is damaged. Get a fresh copy.' }
        # Only program files are replaced. Your records live in the "data" folder next to it.
        foreach ($old in 'marketmind', 'docs') { $p = Join-Path $app $old; if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
        Expand-Zip $zip $app
        Remove-Item $zip
        Step 'Step 3 of 3: installing Python and the parts MarketMind uses (a few minutes, first time only)'
        & $uv sync --frozen --no-dev --compile-bytecode --no-progress --project $app
        if ($LASTEXITCODE -ne 0) { throw 'The installation did not finish. Check your internet connection and start this file again.' }
        Copy-Item -Force $bat (Join-Path $home_ 'MarketMind.bat')
        try {
            $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'MarketMind.lnk'))
            $link.TargetPath = Join-Path $home_ 'MarketMind.bat'
            $link.WorkingDirectory = $home_
            $link.Save()
            Step 'Done. There is now a MarketMind shortcut on your desktop.'
        } catch { Step 'Done.' }
        [IO.File]::WriteAllText($stamp, $version)
    }
} catch {
    Write-Host ''
    Write-Host "  $($_.Exception.Message)" -ForegroundColor Yellow
    exit 1
}
