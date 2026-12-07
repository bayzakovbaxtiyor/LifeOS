$ErrorActionPreference = "Stop"

$loyihaPapka = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonYoli = Join-Path $loyihaPapka ".venv\Scripts\pythonw.exe"
$skriptYoli = Join-Path $loyihaPapka "run_reminder_scheduled.py"
$envYoli = Join-Path $loyihaPapka ".env"
$vazifaNomi = "LifeOS Tonggi Eslatma"

if (-not (Test-Path -LiteralPath $pythonYoli -PathType Leaf)) {
    throw "Python virtual muhiti topilmadi. Avval .venv muhitini yarating."
}
if (-not (Test-Path -LiteralPath $skriptYoli -PathType Leaf)) {
    throw "Tonggi eslatma ishga tushirgichi topilmadi."
}
if (-not (Test-Path -LiteralPath $envYoli -PathType Leaf)) {
    throw ".env fayli topilmadi. Avval maxfiy sozlamalarni kiriting."
}

$sozlamalar = @{}
foreach ($qator in Get-Content -LiteralPath $envYoli) {
    if ($qator -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
        $sozlamalar[$matches[1]] = $matches[2]
    }
}
$eslatmaVaqti = $sozlamalar["REMINDER_TIME"]
$vaqtMintaqasi = $sozlamalar["TIMEZONE"]
if ([string]::IsNullOrWhiteSpace($sozlamalar["TELEGRAM_BOT_TOKEN"])) {
    throw ".env faylida Telegram bot tokeni sozlanmagan."
}
if ($sozlamalar["ALLOWED_USER_ID"] -notmatch '^[1-9][0-9]*$') {
    throw ".env faylida egasining Telegram ID raqami sozlanmagan."
}
if ($eslatmaVaqti -notmatch '^(?:[01][0-9]|2[0-3]):[0-5][0-9]$') {
    throw ".env faylidagi REMINDER_TIME HH:MM shaklida bo'lishi kerak."
}
if ($vaqtMintaqasi -ne "Asia/Tashkent") {
    throw ".env faylida TIMEZONE=Asia/Tashkent bo'lishi kerak."
}
if ((Get-TimeZone).Id -ne "West Asia Standard Time") {
    throw "Windows vaqt mintaqasini Toshkentga mos qilib sozlang va qayta urinib ko'ring."
}

$jurnalPapka = Join-Path $loyihaPapka "data"
New-Item -ItemType Directory -Path $jurnalPapka -Force | Out-Null
$amal = New-ScheduledTaskAction `
    -Execute $pythonYoli `
    -Argument ('"{0}"' -f $skriptYoli) `
    -WorkingDirectory $loyihaPapka
$jadval = New-ScheduledTaskTrigger -Daily -At $eslatmaVaqti
$foydalanuvchi = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$egasi = New-ScheduledTaskPrincipal -UserId $foydalanuvchi -LogonType Interactive -RunLevel Limited
$sozlamalarJadvali = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
    -TaskName $vazifaNomi `
    -Action $amal `
    -Trigger $jadval `
    -Principal $egasi `
    -Settings $sozlamalarJadvali `
    -Description "LifeOS eslatmasini har kuni faqat egasiga yuboradi." `
    -ErrorAction Stop `
    -Force | Out-Null

Write-Output "Tonggi eslatma vazifasi har kuni soat $eslatmaVaqti da sozlandi."
Write-Output "Kompyuter o'chiq bo'lsa, o'tkazilgan ish Windows ochilgach va egasi tizimga kirgach bajariladi."
Write-Output "Takroriy yuborish SQLite bazasidagi kunlik qayd bilan cheklanadi."
