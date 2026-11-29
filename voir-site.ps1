# Ouvre le site en local : espace enseignant (activités, programmes, circulaires) et veille Code du travail.
# Usage : .\voir-site.ps1          (Ctrl+C pour arrêter)
# Option : .\voir-site.ps1 -Maj    récupère d'abord les derniers rapports depuis GitHub (git pull)
param([switch]$Maj, [int]$Port = 8000)

Set-Location $PSScriptRoot
if ($Maj) { git pull --quiet }

$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "py" }
Start-Process "http://localhost:$Port/"
Write-Host "Site sur http://localhost:$Port/  (Ctrl+C pour arrêter)"
& $py -m http.server $Port --bind 127.0.0.1 --directory docs
