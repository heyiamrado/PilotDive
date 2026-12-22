$ErrorActionPreference = "Stop"
$Host.UI.RawUI.WindowTitle = "Setting up PilotDive"
Set-Location $PSScriptRoot\..
$env:UV_PYTHON_INSTALL_DIR = "$PWD\python"
$env:UV_CACHE_DIR = "$PWD\cache"
$env:UV_PYTHON_PREFERENCE = "only-managed"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$gpu = if (Test-Path "$env:SystemRoot\System32\nvcuda.dll") { "--extra", "gpu" } else { @() }

function Step($text, $run) {
    foreach ($try in 1..3) {
        Write-Host "`n$text" -ForegroundColor Cyan
        Add-Content setup.log -Encoding utf8 "$(Get-Date -Format s) $text, try $try"
        $ErrorActionPreference = "Continue"
        if ($env:PILOTDIVE_QUIET) { & $run 2>&1 | Out-File setup.log -Append -Encoding utf8 } else { & $run }
        Add-Content setup.log -Encoding utf8 "exit code $LASTEXITCODE"
        if (-not $LASTEXITCODE) { return }
        Start-Sleep 5
    }
    throw "This step failed. Check your internet connection and run the setup again."
}

try {
    Step "Downloading Python and the libraries PilotDive needs" { & .\installer\uv.exe sync --frozen --no-dev --python 3.12.16 @gpu }
    Step "Downloading the speech models. This can take a while" { & .\.venv\Scripts\python.exe -m pilot --prepare }
    Remove-Item cache -Recurse -Force -ErrorAction SilentlyContinue
} catch {
    Write-Host "`n$_" -ForegroundColor Red
    if (-not $env:PILOTDIVE_QUIET) { Read-Host "Press Enter to close" }
    exit 1
}
