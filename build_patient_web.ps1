# Builds the Flutter patient app for the web and copies it to .\patient_web, which wsgi.py serves
# at https://<your-site>/app/ (iPhone users open it in Safari and tap Share -> Add to Home Screen).
#
# Usage (from the project root, in PowerShell):
#   .\build_patient_web.ps1
# then upload/commit the patient_web folder and reload the web app on PythonAnywhere.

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
# The Flutter engine (CanvasKit) is loaded from Google's CDN (gstatic.com) by default, so the
# ~37 MB local copy is never used. Dropping it keeps the upload and PythonAnywhere disk use small.
$canvaskit = Join-Path $out "canvaskit"
if (Test-Path $canvaskit) { Remove-Item -Recurse -Force $canvaskit }
Write-Host ""
Write-Host "Patient web app built into $out" -ForegroundColor Green
Write-Host "Upload it to ~/nhrs/patient_web on PythonAnywhere (or git commit + git pull), then click Reload."
