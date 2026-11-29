# Installe (ou réinstalle) la mise à jour automatique du site chaque lundi à 8 h, sans GitHub.
# Si l'ordinateur est éteint à ce moment-là, la mise à jour se fait dès qu'il est rallumé.
# Usage : .\installer-tache.ps1            Pour la retirer : .\installer-tache.ps1 -Retirer
param([switch]$Retirer)

$nom = "Classe cle en main - mise a jour du lundi"
if ($Retirer) {
    Unregister-ScheduledTask -TaskName $nom -Confirm:$false
    Write-Host "Tâche « $nom » retirée."
    return
}

$script = Join-Path $PSScriptRoot "mettre-a-jour.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" `
    -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 8am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName $nom -Action $action -Trigger $trigger -Settings $settings `
    -Description "Cherche les nouvelles activités d'enseignants et met à jour le site Classe clé en main." -Force | Out-Null
Write-Host "Tâche « $nom » installée : chaque lundi à 8 h (ou au prochain démarrage si l'ordinateur était éteint)."
