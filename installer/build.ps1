$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$version = "0.14.0"
$hash = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
if (-not (Test-Path uv.exe)) {
    Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$version/uv-x86_64-pc-windows-msvc.zip" -OutFile uv.zip -UseBasicParsing
    if ((Get-FileHash uv.zip).Hash -ne $hash) { Remove-Item uv.zip; throw "uv.zip does not match its checksum" }
    Expand-Archive uv.zip uv-files -Force
    Move-Item uv-files\uv.exe uv.exe
    Remove-Item uv.zip, uv-files -Recurse
}
$iscc = @($env:ISCC, "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | ? { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw "Install Inno Setup first: winget install JRSoftware.InnoSetup.7" }
& $iscc /Q pilotdive.iss
if ($LASTEXITCODE) { throw "The installer could not be built" }
Get-Item ..\dist\PilotDive-Setup.exe
