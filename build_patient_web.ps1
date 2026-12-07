$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = Join-Path $root "patient_app"
$out = Join-Path $root "patient_web"

Push-Location $app
try {
    flutter pub get
    if ($LASTEXITCODE -ne 0) { throw "flutter pub get failed" }
    flutter build web --release --base-href /app/
    if ($LASTEXITCODE -ne 0) { throw "flutter build web failed" }
}
finally {
    Pop-Location
}

if (Test-Path $out) { Remove-Item -Recurse -Force $out }
Copy-Item -Recurse (Join-Path $app "build\web") $out
$canvaskit = Join-Path $out "canvaskit"
if (Test-Path $canvaskit) { Remove-Item -Recurse -Force $canvaskit }
Write-Host ""
Write-Host "Patient web app built into $out" -ForegroundColor Green
Write-Host "Upload it to ~/nhrs/patient_web on PythonAnywhere (or git commit + git pull), then click Reload."
