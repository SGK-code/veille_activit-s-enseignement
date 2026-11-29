# Met à jour le site : nouvelles activités d'enseignants, nouveaux sites découverts, statut des circulaires
# et des programmes (en vigueur / bientôt obsolètes / à venir).
# Lancé automatiquement chaque lundi par le Planificateur de tâches Windows (voir installer-tache.ps1).
# Tu peux aussi le lancer à la main : .\mettre-a-jour.ps1
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "py" }
$env:PYTHONIOENCODING = "utf-8"
$log = Join-Path $PSScriptRoot "data\mise-a-jour.log"
# cmd /c pour récupérer proprement la sortie et les erreurs de Python dans le journal
cmd /c "`"$py`" -m ecole.decouverte >> `"$log`" 2>&1"
Get-Content $log -Tail 5
