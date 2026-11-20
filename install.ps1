# Clipwright installer for Windows.
#   From a clone:   powershell -ExecutionPolicy Bypass -File .\install.ps1
# Installs into %LOCALAPPDATA%\Clipwright\app, adds `clipwright` to your PATH and a Start Menu shortcut.
[CmdletBinding()]
param(
  [string]$Source = $PSScriptRoot,
  [switch]$NoShortcut
)
$ErrorActionPreference = "Stop"

function Find-Python {
  foreach ($cmd in @("py -3.12", "py -3.13", "py -3.11", "py -3", "python")) {
    $parts = $cmd.Split(" ")
    try {
      $v = & $parts[0] $parts[1..($parts.Length - 1)] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
      if ($LASTEXITCODE -eq 0 -and $v) {
        $maj, $min = $v.Trim().Split(".") | ForEach-Object { [int]$_ }
        if ($maj -eq 3 -and $min -ge 10) { return ,$parts }
      }
    } catch {}
  }
  return $null
}

Write-Host "Clipwright installer" -ForegroundColor Magenta
$py = Find-Python
if (-not $py) {
  Write-Host "Python 3.10+ is needed. Installing it with winget..." -ForegroundColor Yellow
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
  $py = Find-Python
  if (-not $py) { throw "Python is still not available. Install it from https://python.org and run this again." }
}

$root = Join-Path $env:LOCALAPPDATA "Clipwright"
$venv = Join-Path $root "app"
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Force -Path $root, $bin | Out-Null

if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
  Write-Host "Creating the app environment..."
  & $py[0] $py[1..($py.Length - 1)] -m venv $venv
}
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --upgrade pip --quiet

if (-not $Source -or -not (Test-Path (Join-Path $Source "pyproject.toml"))) {
  $Source = "git+https://github.com/dhia-eddine-mahdaoui/clipwright.git"
}
Write-Host "Installing Clipwright from $Source (this takes a few minutes the first time)..."
& $vpy -m pip install --upgrade --quiet "$Source"
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

# Launcher on PATH
$launcher = Join-Path $bin "clipwright.cmd"
"@echo off`r`n`"$venv\Scripts\clipwright.exe`" %*" | Set-Content -Encoding ascii $launcher
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($userPath -split ";") -notcontains $bin) {
  [Environment]::SetEnvironmentVariable("Path", "$userPath;$bin", "User")
  Write-Host "Added $bin to your PATH (open a new terminal to use it)."
}

if (-not $NoShortcut) {
  $icon = Join-Path $venv "Lib\site-packages\clipwright\web\clipwright.ico"
  $lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Clipwright.lnk"
  $ws = New-Object -ComObject WScript.Shell
  $sc = $ws.CreateShortcut($lnk)
  $sc.TargetPath = Join-Path $venv "Scripts\clipwright.exe"
  $sc.Arguments = "ui"
  $sc.WorkingDirectory = $root
  $sc.Description = "Clipwright Studio"
  if (Test-Path $icon) { $sc.IconLocation = $icon }
  $sc.Save()
  Write-Host "Start Menu shortcut: Clipwright"
}

& $vpy -m clipwright doctor
Write-Host ""
Write-Host "Done. Start it from the Start Menu, or run:  clipwright" -ForegroundColor Green
