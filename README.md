# LifeOS — Vazifalar boshqaruvi va sun'iy intellekt yordamchisi

LifeOS kunlik vazifalarni Telegram bot va terminal orqali boshqaradi. Sun'iy intellekt rejalashtiruvchisi bajarilmagan vazifalardan kunlik reja tuzadi.

## Asosiy imkoniyatlar

- `/tasks`, `/add`, `/done`, `/edit` va `/del` buyruqlari orqali vazifalarni boshqarish.
- Har bir vazifa yonidagi tugmalar orqali holatini almashtirish, tahrirlash va o'chirish.
- Vazifani ro'yxatdagi o'rni bilan emas, o'zgarmas ID raqami bilan boshqarish.
- Vazifaga 1-3 oralig'ida ustuvorlik va tugash muddatini berish.
- Vazifalarni `data/lifeos.db` SQLite bazasida saqlash.
- Barcha SQL amallarini `database.py` modulidan bajarish.
- Bazaning bandligi yoki fayl manzili xatosida tushunarli xabar berish.
- `/plan` orqali muddat, ustuvorlik va bo'sh vaqtga qarab Top-3 reja taklifi olish.
- Rejani tasdiqlash yoki boshqa variant so'rash; tasdiqlanmagan taklif bazaga yozilmaydi.
- `/progress` orqali bazadagi bajarilgan va jami vazifalardan hisoblangan haqiqiy progressni ko'rish.
- `/note` orqali kun yakuni qaydini, to'siqlarni, g'oyalarni va bajarilmagan vazifalar sabablarini saqlash.
- `/review` orqali oxirgi 7 kunni besh savol asosida ko'rib chiqish, AI xulosasini tekshirish va tasdiqlash.
- `/reminder on` va `/reminder off` orqali faqat bot egasiga tonggi eslatmani boshqarish.

## Telegram buyruqlari

`/start` va `/help` amallarni uch guruhga ajratib ko'rsatadi. Telegram oynasidagi `/` menyusi bot ishga tushganda yangilanadi. Menyuni yangilash muvaffaqiyatsiz bo'lsa ham bot ishlashda davom etadi; buyruqlarni matn bilan yuborish mumkin.

1. **Vazifalar:** `/tasks`, `/add`, `/done`, `/edit`, `/del`, `/progress`.
2. **Kunlik reja va eslatma:** `/plan`, `/today`, `/reminder`. `/today` faqat tasdiqlangan bugungi rejani ko'rsatadi.
3. **Kun yakuni va haftalik tahlil:** `/note`, `/review`, `/cancel`. `/note` va `/review` faqat egasining shaxsiy chatida ishlaydi. `/cancel` davom etayotgan savol-javobni yoki haftalik tahlil qoralamasini bekor qiladi.

Bot shaxsiy chatda topik raqamlaridan foydalanmaydi; `message_thread_id` faqat forum guruhlarida kerak bo'ladi. Alohida forum guruhi ochilgandagina vazifa yoki loyihalar bo'yicha topiklar ulanishi mumkin.

`/plan` va `/review` uchun har bir foydalanuvchiga kamida 20 soniyalik kutish bor. Bir vaqtda bitta Gemini so'rovi ishlaydi. Kutish xabarida ko'rsatilgan soniya tugagach buyruqni qayta yuboring. Haftalik javoblar xotirada saqlanadi; AI so'rovi xato bersa, `/review` bilan shu javoblar asosida qayta urinib ko'ring.

## Ishga tushirish sozlamalari

Bot ishga tushganda `.env` faylida `TELEGRAM_BOT_TOKEN` va `LLM_API_KEY` qiymatlari bo'lishi shart. `BOT_ACCESS_MODE=owner` bo'lsa, musbat son ko'rinishidagi `ALLOWED_USER_ID` ham shart. `BOT_ACCESS_MODE=public` bo'lsa bot buyruqlari hamma uchun ochiq; tonggi eslatma baribir egasining `ALLOWED_USER_ID` raqamidan foydalanadi. `daily_reminder.py` Gemini chaqirmagani uchun unga `LLM_API_KEY` kerak emas.

Ishga tushirish xabarida kalit yoki token qiymati ko'rsatilmaydi. Jurnallarga ham maxfiy qiymatlar, foydalanuvchining javoblari yoki kunlik qaydlari yozilmaydi. Sozlamani o'zgartirgandan keyin botni qayta ishga tushiring.

## Ommaviy sinov tartibi

Bot `BOT_ACCESS_MODE=public` bo'lsa, barcha Telegram foydalanuvchilari undan foydalana oladi. Vazifalar ro'yxati umumiy: har kim boshqalarning qo'shgan, tahrirlagan yoki o'chirgan vazifalarini ko'rishi mumkin. `/plan` bot egasining Gemini API kvotasidan foydalanadi. Sinov vaqtida maxfiy ma'lumot kiritmang. `/note` faqat bot egasining shaxsiy chatida ishlaydi; qaydlar umumiy sinov foydalanuvchilariga ko'rsatilmaydi.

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

`DAILY_AVAILABLE_MINUTES` odatiy holatda 240 daqiqa. Har bir so'rovda `/plan 180` deb boshqa vaqt berish mumkin. Qiymat 15-1440 daqiqa oralig'ida bo'lishi kerak.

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

`database.py` ulanish menejeri, vazifa amallari va kunlik qaydlarni saqlash hamda o'qish funksiyalarini taqdim etadi. Har bir amal tranzaksiya ichida bajariladi. SQLite so'rovlarida qiymatlar parametrlar orqali uzatiladi.

Eski `data/tasks.json` migratsiya manbasi sifatida saqlanadi. Ilovaning kundalik vazifa amallari JSON faylini o'zgartirmaydi; ular SQLite bazasiga yoziladi.

Telegram bot, terminal boshqaruvi va AI rejalashtiruvchisi bir xil `LIFEOS_DB_PATH` qiymatidan foydalanadi. Sinovdan so'ng bu qiymat `data/lifeos.db` bo'lishi kerak.

## Top-3 kunlik rejalashtirish

Yangi vazifa qo'shganda ustuvorlik va muddatni ham ko'rsatish mumkin:

```text
/add Universitet | Imtihonga tayyorlanish | 1 | 2026-12-15
```

Ustuvorlik 1 eng yuqori, 2 o'rtacha, 3 pastroq. Muddat yo'q bo'lsa oxirgi maydonga `-` yozing. Mavjud vazifaning maydonlarini `/edit 14 Soha | Yangi nom | 1 | 2026-12-15` bilan o'zgartirish mumkin. Faqat nomni almashtirish uchun `/edit 14 Yangi nom`, faqat ustuvorlik uchun `/edit 14 | | 1` ishlaydi. Muddatni olib tashlash uchun `/edit 14 | | | -` yuboring.

`/plan` kunlik bo'sh vaqt sozlamasini ishlatadi. Masalan, `/plan 180` shu taklif uchun 180 daqiqalik byudjet beradi. AI muddat yaqinligini hisobga oladi, bir xil muddat guruhida ustuvorlikni solishtiradi va rejalashtirilgan vaqt yig'indisini byudjetdan oshirmaydi.

AI javobi avval taklif sifatida yuboriladi. `Tasdiqlash` bosilmaguncha `daily_plans` jadvali o'zgarmaydi; `Qayta tuzish` boshqa variant beradi, u saqlanmaydi. Tasdiqlanganda bugungi reja SQLite bazasiga yoziladi; o'sha sanada avvalgi reja bo'lsa yangilanadi. Ommaviy sinovda bu jadvaldagi reja barcha foydalanuvchilar uchun umumiy.

## Haftalik tahlil

Bot egasi shaxsiy Telegram chatida `/review` yuborib, oxirgi 7 kun bo'yicha bajarilgan vazifalar, hozir bajarilmagan vazifalar, tasdiqlangan rejalar va kun yakuni qaydlari sonini ko'radi. So'ng quyidagi besh savolga ketma-ket javob beradi:

1. Bu hafta qaysi 3 ta muhim natijaga erishdingiz?
2. Nimalar bajarilmay qoldi va asosiy sababi nima?
3. Vaqt va e'tiboringiz ko'proq qayerga ketdi, qaysi yo'nalishda o'sdingiz?
4. Nimani davom ettirish, to'xtatish yoki o'zgartirish kerak?
5. Kelasi haftadagi eng muhim 3 ta maqsadingiz nima?

Suhbat paytida `/cancel` bilan javoblarni bekor qilish mumkin.

AI xulosasida bazadagi faktlar, foydalanuvchi javoblari va kelasi hafta takliflari alohida beriladi. Natija avval qoralama sifatida saqlanadi. `Tahlilni tasdiqlash` tugmasi bosilsa yakuniy holatga o'tadi; `Qayta yozish` qoralamani yangilaydi, `Bekor qilish` qoralamani o'chiradi. Tasdiqlashgacha vazifalar o'zgarmaydi. Tahlil qoralamasi `weekly_reviews` jadvalida saqlanadi.

## Tonggi eslatmalar

`.env` faylida `REMINDER_TIME=08:00` va `TIMEZONE=Asia/Tashkent` sozlamalari ishlatiladi. Windows vaqt mintaqasi ham Toshkentga mos bo'lishi kerak. Bot egasi Telegram'da `/reminder on` bilan eslatmani yoqadi, `/reminder off` bilan o'chiradi; `/reminder` holatni ko'rsatadi. Eslatma ommaviy bot foydalanuvchilariga yuborilmaydi. `.env` qiymatini o'zgartirgandan so'ng botni qayta ishga tushiring va yangi vaqt uchun Windows vazifasini qayta o'rnating.

Har kuni belgilangan vaqtda ishga tushishi uchun `.venv` va `.env` tayyor bo'lgach PowerShell'da bir marta bajaring:

```powershell
.\install_reminder_task.ps1
```

Windows Task Scheduler vazifasi `StartWhenAvailable` bilan sozlanadi. Kompyuter belgilangan paytda o'chiq bo'lsa, Windows qayta ishga tushib, egasi tizimga kirgach, bugungi eslatma vaqti o'tgan bo'lsa vazifa ishga tushadi. Bir kun uchun birinchi yuborish urinishi `reminder_log` jadvaliga xabar yuborishdan oldin yoziladi. Shu sabab vazifa takror ishga tushsa ham qayta xabar yuborilmaydi. Telegram yuborish xatosi yuz bersa, shu kunning urinishi qayta yuborilmaydi; bu noaniq ulanish xatosidan dublikat xabar yuborishning oldini oladi. Vazifa holatlari va xato turlari `data/reminder_scheduler.log` faylida qayd etiladi; maxfiy token yoki foydalanuvchi ID si yozilmaydi.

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


## 5-hafta yo'nalishi

Tanlangan ustuvor yo'nalish: universitet dars jadvali va HEMIS kuzatuvi. Avval darslarni LifeOS ga qo'lda yoki foydalanuvchi taqdim etgan jadval faylidan kiritish, so'ng `/today` va eslatmalar bilan birlashtirish rejalashtiriladi. HEMIS ma'lumotini ulash faqat o'qish uchun va rasmiy ruxsat etilgan usul bo'lsa qo'shiladi; parol yoki sessiya kaliti bazada saqlanmaydi.

HEMIS rasmiy sayti talabalar uchun dars jadvali va tegishli o'quv ma'lumotlarini ko'rsatadi. Talaba kirish portali sifatida [my.hemis.uz](https://my.hemis.uz/) tekshirildi. `my.hemis.com` manzili audit vaqtida ochilmadi.

## Muammolarni bartaraf etish

- `TELEGRAM_BOT_TOKEN` sozlanmagan bo'lsa, `.env` fayliga BotFather bergan tokenni kiriting va botni qayta ishga tushiring. Tokenni suhbatga yoki jurnalga ko'chirmang.
- `LLM_API_KEY` topilmasa, Gemini kalitini `.env` fayliga kiriting. Kalit xatosi haqida xabar qiymatning o'zini ko'rsatmaydi.
- `owner` rejimida `ALLOWED_USER_ID` bo'sh yoki noto'g'ri bo'lsa, egasining musbat Telegram ID raqamini kiriting. `public` rejimida bot buyruqlari ochiq bo'lsa ham `/reminder` faqat ID si sozlangan egaga ishlaydi.
- `/plan` yoki `/review` kutish vaqtini aytsa, xabardagi soniya tugashini kuting. Parallel Gemini so'rovi ishlayotgan bo'lsa, u tugagach qayta urinib ko'ring.
- Telegram `/` menyusi ko'rinmasa, botni qayta ishga tushiring. Menyu yangilanish xatosi botning qolgan buyruqlarini to'xtatmaydi.
- Kunlik eslatma sozlamasi xato bo'lsa, `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_ID`, `REMINDER_TIME` va `TIMEZONE` qiymatlarini tekshiring.
- Xatoni yuborishda `.env` faylini, API kalitini, tokenni yoki shaxsiy qayd matnini ulashmang.
