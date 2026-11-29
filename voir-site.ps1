# Ouvre le site Classe clé en main en local (activités, programmes, circulaires).
# Usage : .\voir-site.ps1          (Ctrl+C pour arrêter)
# Option : .\voir-site.ps1 -Maj    lance d'abord la mise à jour (nouvelles activités, statuts des textes)
param([switch]$Maj, [int]$Port = 8000)

Set-Location $PSScriptRoot
if ($Maj) { & (Join-Path $PSScriptRoot "mettre-a-jour.ps1") }

$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "py" }
Start-Process "http://localhost:$Port/"
Write-Host "Site sur http://localhost:$Port/  (Ctrl+C pour arrêter)"
& $py -m http.server $Port --bind 127.0.0.1 --directory docs
