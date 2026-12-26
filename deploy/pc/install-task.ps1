<#
  Создать задачу Windows «monitor-bot-pull»: каждый день с 07:00 забирать копии с сервера.
  Дальше она запускается каждый час до полуночи, пока не заберёт копии со всех серверов, потом до завтра не
  запускается. Поэтому после сбоя сети или сна ПК копия придёт в следующий час. К 07:00 ночные копии на серверах уже готовы.
  На ноутбуке работает и от батареи.
  Задача работает от текущего пользователя и только когда он вошёл в систему (пароль не сохраняется).
  Сервер и папка сохраняются в pull-backups.json, задача берёт их оттуда, поэтому папку потом можно
  менять через set-backup-path.ps1 без пересоздания задачи.

  powershell -ExecutionPolicy Bypass -File install-task.ps1 -Server root@IP [-Dest D:\папка] [-Time 07:00]
  Удалить:  Unregister-ScheduledTask -TaskName monitor-bot-pull
#>
param(
    [Parameter(Mandatory = $true)][string]$Server,   # например root@1.2.3.4
    [string]$Time = "07:00",
    [string]$Dest
)
. (Join-Path $PSScriptRoot "pull-common.ps1")
$cfg = Read-PullConfig
$cfg | Add-Member -NotePropertyName Server -NotePropertyValue $Server -Force
if ($Dest) { $cfg | Add-Member -NotePropertyName Dest -NotePropertyValue ([IO.Path]::GetFullPath($Dest)) -Force }
Save-PullConfig $cfg
$finalDest = Pick $null $cfg.Dest $DefaultDest

$script = Join-Path $PSScriptRoot "pull-backups.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" -OnceAfter $Time"
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# -Daily не умеет повторы, поэтому берём их у триггера -Once
$left = [timespan]::FromHours(24) - ([datetime]$Time).TimeOfDay
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At $Time -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration $left).Repetition
# По умолчанию Windows не запускает задачи от батареи и останавливает их при отключении от сети
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "monitor-bot-pull" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Забирать резервные копии с сервера мониторинга" -Force | Out-Null
Write-Output "Задача monitor-bot-pull создана: каждый день с $Time, каждый час до первой удачной выгрузки, копии в $finalDest"
