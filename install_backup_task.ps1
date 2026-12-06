$ErrorActionPreference = "Stop"

$loyihaPapka = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonYoli = Join-Path $loyihaPapka ".venv\Scripts\pythonw.exe"
$skriptYoli = Join-Path $loyihaPapka "run_backup_scheduled.py"
$zaxiraPapka = Join-Path $loyihaPapka "data\backups"
$vazifaNomi = "LifeOS Kunlik Zaxira"

if (-not (Test-Path -LiteralPath $pythonYoli -PathType Leaf)) {
    throw "Python virtual muhiti topilmadi. Avval .venv muhitini yarating."
}
if (-not (Test-Path -LiteralPath $skriptYoli -PathType Leaf)) {
    throw "Zaxira skripti topilmadi."
}

New-Item -ItemType Directory -Path $zaxiraPapka -Force | Out-Null
$amal = New-ScheduledTaskAction `
    -Execute $pythonYoli `
    -Argument ('"{0}"' -f $skriptYoli) `
    -WorkingDirectory $loyihaPapka
$jadval = New-ScheduledTaskTrigger -Daily -At "11:00PM"
$foydalanuvchi = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$egasi = New-ScheduledTaskPrincipal -UserId $foydalanuvchi -LogonType Interactive -RunLevel Limited
$sozlamalar = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

Register-ScheduledTask `
    -TaskName $vazifaNomi `
    -Action $amal `
    -Trigger $jadval `
    -Principal $egasi `
    -Settings $sozlamalar `
    -Description "LifeOS SQLite bazasini har kuni zaxiralaydi." `
    -ErrorAction Stop `
    -Force | Out-Null

Write-Output "Kunlik zaxira vazifasi har kuni soat 23:00 da ishlash uchun sozlandi."
Write-Output "Tizimga kirmagan vaqtda o'tkazib yuborilgan ish keyingi kirishda boshlanadi."
