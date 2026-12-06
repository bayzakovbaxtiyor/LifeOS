# LifeOS — Vazifalar boshqaruvi va sun'iy intellekt yordamchisi

LifeOS kunlik vazifalarni Telegram bot va terminal orqali boshqaradi. Sun'iy intellekt rejalashtiruvchisi bajarilmagan vazifalardan kunlik reja tuzadi.

## Asosiy imkoniyatlar

- `/tasks`, `/add`, `/done`, `/edit` va `/del` buyruqlari orqali vazifalarni boshqarish.
- Har bir vazifa yonidagi tugmalar orqali holatini almashtirish, tahrirlash va o'chirish.
- Vazifani ro'yxatdagi o'rni bilan emas, o'zgarmas ID raqami bilan boshqarish.
- Vazifalarni `data/lifeos.db` SQLite bazasida saqlash.
- Barcha SQL amallarini `database.py` modulidan bajarish.
- Bazaning bandligi yoki fayl manzili xatosida tushunarli xabar berish.
- `/plan` orqali Gemini yordamida kunlik reja tuzish.

## Ommaviy sinov tartibi

Bot `BOT_ACCESS_MODE=public` bo'lsa, barcha Telegram foydalanuvchilari undan foydalana oladi. Vazifalar ro'yxati umumiy: har kim boshqalarning qo'shgan, tahrirlagan yoki o'chirgan vazifalarini ko'rishi mumkin. `/plan` bot egasining Gemini API kvotasidan foydalanadi. Sinov vaqtida maxfiy ma'lumot kiritmang.

## O'rnatish va ishga tushirish

Windows PowerShell oynasida loyiha papkasiga kirib, quyidagilarni bajaring:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env` fayliga Telegram bot tokeni, Gemini API kaliti va kerakli sozlamalarni kiriting. Token yoki API kalitini suhbatga, manba kodiga yoki Git tarixiga joylamang.

`LIFEOS_DB_PATH` odatiy holatda `data/lifeos.db` bo'ladi. Alohida sinov uchun PowerShell oynasida `$env:LIFEOS_DB_PATH = "data/lifeos_test.db"` deb vaqtincha belgilang. Sinov tugagach `Remove-Item Env:LIFEOS_DB_PATH` buyrug'i bilan sozlamani olib tashlang; keyingi ishga tushirish asosiy bazaga qaytadi.

Botni ishga tushirish:

```powershell
python telegram_bot.py
```

Terminal boshqaruvini ishga tushirish:

```powershell
python task_manager.py
```

## Ma'lumotlar bazasi

`database.py` ulanish menejeri va vazifa qo'shish, o'qish, bajarildi deb belgilash, tahrirlash hamda o'chirish amallarini taqdim etadi. Har bir amal tranzaksiya ichida bajariladi. SQLite so'rovlarida qiymatlar parametrlar orqali uzatiladi.

Eski `data/tasks.json` migratsiya manbasi sifatida saqlanadi. Ilovaning kundalik vazifa amallari JSON faylini o'zgartirmaydi; ular SQLite bazasiga yoziladi.

Telegram bot, terminal boshqaruvi va AI rejalashtiruvchisi bir xil `LIFEOS_DB_PATH` qiymatidan foydalanadi. Sinovdan so'ng bu qiymat `data/lifeos.db` bo'lishi kerak.

## Zaxiralash va tiklash

`backup_database.py` SQLite ning barqaror nusxa olish amalidan foydalanib, har ishga tushganda `data/backups/lifeos_YYYY-MM-DD.db` faylini yaratadi. Eski zaxira nusxalaridan faqat oxirgi 14 kalendar kun ichidagilari saqlanadi. Baza fayllari va `data/backups/` GitHub ga yuklanmaydi.

Har kuni soat 23:00 da avtomatik zaxira qilish uchun `.venv` yaratilgach, PowerShell oynasida loyiha papkasidan quyidagini bir marta bajaring:

```powershell
.\install_backup_task.ps1
```

Vazifa foydalanuvchi tizimga kirganida ishga tushadi. Belgilangan vaqtda tizimga kirmagan bo'lsangiz, o'tkazib yuborilgan ish keyingi kirishda boshlanadi. Yashirin ishga tushirgich natijalarni `data/backups/backup.log` fayliga yozadi.

Zaxirani alohida sinov fayliga tiklash:

```powershell
python backup_database.py --restore data/backups/lifeos_YYYY-MM-DD.db --to data/lifeos_restore_test.db
```

Tiklash buyrug'i asosiy `data/lifeos.db` faylini bevosita almashtirishga ruxsat bermaydi. Tiklangan nusxani tekshirib bo'lgach, sinov faylini qo'lda olib tashlash mumkin. Asosiy bazani tiklash zarur bo'lsa, avval xizmatni to'xtatib, sinov nusxasini tekshiring va keyin alohida qo'lda ko'chiring.
