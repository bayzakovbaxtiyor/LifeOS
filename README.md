# LifeOS — Vazifalar boshqaruvi va sun'iy intellekt yordamchisi

LifeOS kunlik vazifalarni Telegram bot va terminal orqali boshqaradi. Sun'iy intellekt rejalashtiruvchisi bajarilmagan vazifalardan kunlik reja tuzadi.

## Asosiy imkoniyatlar

- Universitet jadvali, akademik muddatlar va imtihon tayyorgarligini egasining shaxsiy chatida yuritish.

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

Akademik amallar faqat egasining shaxsiy chatida ishlaydi. Ular umumiy buyruqlar menyusiga qo'shilmaydi; egasiga alohida Telegram menyusi ko'rsatiladi.

Akademik buyruqlar: /schedule, /deadlines, /hemis_sync, /addclass, /editclass, /delclass, /adddeadline, /editdeadline, /donedeadline, /deldeadline, /exam, /exams, /addexam, /editexam, /doneexam, /delexam, /aitogaragi, /plan, /today, /busy, /addbusy, /delbusy.

Amaliy ish hisoboti buyruqlari: /labreport va /labset. Ular ham faqat egasining shaxsiy chatida ishlaydi.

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

`requirements.txt` ichida `python-docx` kutubxonasi bor. Hisobot yaratishda rasmiy OTM Word shabloni berilmasa Times New Roman, 14 nuqta va 1,5 qator oralig'i ishlatiladi. Shablon ixtiyoriy: faylni `data/templates/` ichiga joylab, `.env` dagi `LIFEOS_LAB_REPORT_TEMPLATE` qiymatiga uning manzilini yozing.

`.env` fayliga Telegram bot tokeni, Gemini API kaliti va kerakli sozlamalarni kiriting. Token yoki API kalitini suhbatga, manba kodiga yoki Git tarixiga joylamang.

Sozlamalar uchun `.env.example` faylini namuna sifatida oling. `TELEGRAM_BOT_TOKEN` va `LLM_API_KEY` qiymatlarini o'zingiznikiga almashtiring, `ALLOWED_USER_ID` ga Telegram raqamingizni yozing. Ommaviy sinovda `BOT_ACCESS_MODE=public` qolishi mumkin; akademik buyruqlar baribir egasining shaxsiy chatiga cheklangan.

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

Akademik ma'lumotlar class_schedule, academic_deadlines va exam_prep_items jadvallarida saqlanadi. To'rtinchi migratsiya imtihon sanasi va 0–100 foizli o'zlashtirish bahosini, hamda faqat tasdiqlangan AI to'garagi konspektlari uchun ai_club_notes jadvalini qo'shadi. Birinchi ishga tushishda schema_migrations jadvali yangi sxema versiyasini qayd etadi. Migratsiya eski tasks jadvalini qayta yaratmaydi; mavjud vazifa ID raqamlari o'zgarishsiz qoladi. Akademik buyruqlarda source manbasi sukut bo'yicha manual deb belgilanadi. HEMIS bilan jonli ulanish kiritilmagan.

## Universitet jadvali va muddatlar

Hafta kuni 1 dan boshlanadi: 1 dushanba, 2 seshanba va 7 yakshanba. /schedule bugungi jadvalni, /schedule hafta esa bugundan boshlab kelasi 7 kun ichidagi darslarni ko'rsatadi. Darslar boshlanish vaqti bo'yicha tartiblanadi. Tugash vaqti boshlanishdan keyin bo'lishi shart; amal qilish sanalari YYYY-MM-DD shaklida beriladi.

Buyruq namunalari:

    /addclass 1 | 09:00-10:20 | Matematika | Ma'ruza | 204
    /addclass 3 | 13:00-14:20 | Fizika | Amaliyot | 12 | 2027-03-01 | 2027-06-30 | Universitet jadvali
    /editclass 12 | 1 | 10:30-11:50 | Matematika | Ma'ruza | 204
    /delclass 12
    /deadlines
    /adddeadline Matematika | 1-amaliy ish | 2027-03-15 18:00
    /editdeadline 5 | Matematika | 1-amaliy ish | 2027-03-16 18:00 | Fan dasturi
    /donedeadline 5
    /deldeadline 5
    /exam
    /addexam Matematika | 2027-03-10 | Hosila | 65
    /editexam 3 | Matematika | 2027-03-12 | Integral | 75
    /exams
    /doneexam 3
    /delexam 3

Darsda xona bo'lmasa '-' yozing. Amal qilish boshlanish sanasi berilmasa, joriy Toshkent sanasi olinadi; tugash sanasi bo'lmasa, dars muddatsiz takrorlanadi. Akademik muddatda sana majburiy, soat ixtiyoriy. Yangi imtihon yozuvi formati `/addexam Fan | YYYY-MM-DD | Mavzu | 0-100` ko'rinishida. `/exams` eng yaqin imtihonni va 70 foizdan past o'zlashtirilgan mavzularni ko'rsatadi. `101` kabi qiymat rad etiladi; mavzu qayta ochilganda saqlangan foiz o'zgarmaydi. Eski imtihon yozuvlarini ko'rish uchun eski buyruq shakllari ham saqlangan.

/schedule va /deadlines faqat egasining shaxsiy chatida ma'lumot qaytaradi. BOT_ACCESS_MODE public holatida qolgan buyruqlar ommaviy sinovdagidek ishlaydi; akademik ma'lumotlar boshqa Telegram foydalanuvchilariga ochilmaydi.

/hemis_sync buyrug'idan keyin egasining shaxsiy chatiga LifeOS HEMIS JSON faylini yuboring. Import qo'shilgan, yangilangan va o'zgarmagan dars hamda topshiriqlar sonini ko'rsatadi. /schedule oxirgi muvaffaqiyatli import vaqtini va jonli ulanish tekshirilgan yoki o'tkazilmaganini alohida ko'rsatadi. Fayl formati, namuna va HEMIS manba tekshiruvi docs/hemis_import.md hujjatida berilgan. OTMning mahalliy eksport ustunlari hozircha tasdiqlanmagan; namunaviy JSON rasmiy HEMIS eksport formati emas.

HEMIS portali yoki tarmoq uzilsa, `/schedule`, `/deadlines` va `/plan` LifeOS SQLite bazasidagi so'nggi mahalliy ma'lumotdan foydalanadi. Jadval va muddat javoblarida oxirgi muvaffaqiyatli fayl importining Toshkent vaqtidagi sanasi hamda jonli tekshiruv holati ko'rsatiladi; `/plan` ham ishlatgan jadval manbasini qaytaradi. Bu usul HEMIS bilan jonli sinxronlash degani emas. Sinovda ulanish uzilgan deb belgilanganda ham oldin import qilingan dars va muddatlar mahalliy bazada saqlanib, reja vaqt bloklariga to'siq bo'lib qoladi.

## AI to'garagi

`/tasks AI_Togaragi` yoki `/aitogaragi` AI to'garagi sohasidagi ochiq vazifalarni ajratib ko'rsatadi. Yangi konspekt qoralamasi uchun `/aitogaragi Neyron tarmoqlarining asoslari` kabi mavzu yuboring. AI matni qoralama sifatida ko'rsatiladi; faqat `Tasdiqlab saqlash` tugmasi bosilgandan keyin `ai_club_notes` jadvaliga yoziladi. `Bekor qilish` yoki `/cancel` qoralamani saqlamaydi. Bu buyruq faqat egasining shaxsiy chatida ishlaydi.

## Amaliy ish hisoboti

Eganing shaxsiy Telegram chatida `/labreport Fizika | Mayatnik davrini o'lchash` yuborib, hisobot qoralamasini boshlang. Qoralamada maqsad, bajarilgan ish, natija, kod va xulosa bo'limlarini to'ldirish uchun quyidagidan foydalaning:

```text
/labset maqsad | Mayatnik tebranish davrini o'lchash
/labset bajarilgan_ish | 10 ta tebranish vaqti o'lchanib, o'rtacha qiymat olindi.
/labset natija | O'lchangan davr: o'zingiz o'lchagan qiymat
/labset kod | print('Hisoblash kodi shu yerga kiritiladi')
/labset xulosa | O'lchovlar bo'yicha davr aniqlandi.
```

Suratlarni alohida Telegram rasm xabari sifatida yuboring. Har bir bo'lim va suratlar soni qoralamada ko'rsatiladi; kiritilmagan ma'lumot `Talaba to'ldiradi` deb qoladi. Har bir tahrirdan so'ng yangilangan qoralamani tekshiring. Faqat `Tasdiqlab Word faylini olish` tugmasini bosgandan keyin yangi `.docx` yaratiladi va shu shaxsiy chatga yuboriladi. `/cancel` qoralamani bekor qiladi. Hisobotlar `data/exports/` ichiga noyob nom bilan yoziladi va GitHub ga yuklanmaydi.

## Dasturchi sinovlari

Ishlab chiqish uchun pytest kutubxonasini o'rnating va sinovlarni ishga tushiring:

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Akademik sinovlar vaqtinchalik SQLite fayllaridan foydalanadi. Ular data/lifeos.db fayliga, Telegram xizmatiga yoki Gemini xizmatiga ulanmaydi. Sana sinovlarida hafta kuni va sana aniq beriladi.

## Top-3 kunlik rejalashtirish

Yangi vazifa qo'shganda ustuvorlik va muddatni ham ko'rsatish mumkin:

```text
/add Universitet | Imtihonga tayyorlanish | 1 | 2026-12-15
```

Ustuvorlik 1 eng yuqori, 2 o'rtacha, 3 pastroq. Muddat yo'q bo'lsa oxirgi maydonga `-` yozing. Mavjud vazifaning maydonlarini `/edit 14 Soha | Yangi nom | 1 | 2026-12-15` bilan o'zgartirish mumkin. Faqat nomni almashtirish uchun `/edit 14 Yangi nom`, faqat ustuvorlik uchun `/edit 14 | | 1` ishlaydi. Muddatni olib tashlash uchun `/edit 14 | | | -` yuboring.

`/plan HH:MM-HH:MM` o'qish mumkin bo'lgan vaqt oralig'ini oladi. Masalan, `/plan 08:00-18:00` yoki 240 daqiqagacha bo'lgan qo'shimcha cheklov bilan `/plan 08:00-18:00 180`. Eski `/plan 180` shakli ham ishlaydi va 08:00-22:00 oralig'ini qabul qiladi. Bu buyruq universitet jadvali va shaxsiy band vaqtlarni o'qigani uchun faqat egasining shaxsiy chatida ishlaydi.

Rejalashtiruvchi Asia/Tashkent mahalliy sanasi uchun darslar, qo'lda kiritilgan band vaqtlar va avvalgi tasdiqlangan vazifa bloklarini so'ralgan oraliqdan ayiradi. AI faqat vazifa ID si va davomiyligini taklif qiladi; Python vazifalarni sig'adigan bo'sh oraliqlarga joylashtiradi. Masalan, 10:20-10:40 va 14:00-15:00 bo'sh bo'lsa, 30 daqiqalik vazifa 14:00 ga qo'yiladi, chunki birinchi oraliq qisqa.

`/busy` bugungi darslar, qo'lda band vaqtlar va tasdiqlangan reja bloklarini ko'rsatadi. `/addbusy YYYY-MM-DD | HH:MM-HH:MM | Nomi` band vaqt kiritadi, `/delbusy ID` uni o'chiradi. Kiritishda dars yoki mavjud blok bilan kesishuv bo'lsa saqlash rad etiladi.

AI javobi avval tasdiqlanmagan taklif sifatida yuboriladi. `Tasdiqlash` bosilmaguncha `daily_plans` va `daily_plan_blocks` o'zgarmaydi; `Qayta tuzish` boshqa variant beradi, u saqlanmaydi. Tasdiqlashdan oldin dars va band vaqtlar qayta o'qiladi. Jadval o'zgargan bo'lsa, yangi soatlar ko'rsatilib, qayta tasdiqlash so'raladi. Hech bir vazifa sig'masa yoki kun to'liq band bo'lsa reja saqlanmaydi. `Tasdiqlash` vaqt matni va alohida bloklarni bitta SQLite tranzaksiyasida yozadi; `/today` tasdiqlangan vazifalarni boshlanish va tugash soatlari bilan ko'rsatadi.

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

`.env` faylida `REMINDER_TIME=08:00` va `TIMEZONE=Asia/Tashkent` sozlamalari ishlatiladi. Windows vaqt mintaqasi ham Toshkentga mos bo'lishi kerak. Bot egasi Telegram'da `/reminder on` bilan eslatmani yoqadi, `/reminder off` bilan o'chiradi; `/reminder` holatni ko'rsatadi. Eslatma bugungi darslarni hamda kelasi 72 soat ichidagi ochiq va muddati o'tmagan akademik topshiriqlarni ko'rsatadi. Tugatilgan va muddati o'tgan topshiriqlar chiqarilmaydi. Muddat vaqti bo'lmasa, faqat sana ko'rsatiladi; ichki hisobda shu kunning 23:59:59 vaqti ishlatiladi. 24 soatdan kam qolganda "Tezis rejasini tayyorlash" tugmasi chiqadi. Tugmani bosishda ega, topshiriq holati va 24 soatlik chegara qayta tekshiriladi. Eslatma ommaviy bot foydalanuvchilariga yuborilmaydi. `.env` qiymatini o'zgartirgandan so'ng botni qayta ishga tushiring va yangi vaqt uchun Windows vazifasini qayta o'rnating.

Xabarni Telegram'ga yubormasdan tayyorlash uchun PowerShell'da quyidagini ishga tushiring:

```powershell
python daily_reminder.py --dry-run
```

Quruq sinov xabar matni va ko'rinadigan tugmalarni chiqaradi. Token talab qilinmaydi; Telegram'ga yuborish, `reminder_log` ga yozish va kunlik yuborish urinishini band qilish bajarilmaydi. Shu sabab sinovni bir kunda bir necha marta takrorlash mumkin.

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
$zaxira = Get-ChildItem .\data\backups\lifeos_*.db | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$tiklash = Join-Path (Get-Location) ("data\lifeos_restore_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".db")
python backup_database.py --restore $zaxira.FullName --to $tiklash
```

Tiklash buyrug'i asosiy `data/lifeos.db` faylini bevosita almashtirishga ruxsat bermaydi. Tiklangan nusxani tekshirib bo'lgach, sinov faylini qo'lda olib tashlash mumkin. Asosiy bazani tiklash zarur bo'lsa, avval xizmatni to'xtatib, sinov nusxasini tekshiring va keyin alohida qo'lda ko'chiring.

2026-12-08 kuni amalda bajarilgan tiklash buyrug'i:

```powershell
python backup_database.py --restore "C:\Users\Baxtiyor\OneDrive\Desktop\LifeOS\data\backups\lifeos_2026-12-08.db" --to "C:\Users\Baxtiyor\OneDrive\Desktop\LifeOS\data\lifeos_restore_test_20261208.db"
```

Tiklangan nusxadagi dars va muddatlarni tekshirish uchun nusxani vaqtincha `LIFEOS_DB_PATH` sifatida tanlang, botni ishga tushiring va `/schedule`, `/deadlines` buyruqlarini yuboring. So'ng sozlamani olib tashlab, asosiy bazaga qayting.

W05-L07 tekshiruv sanasi, sinov natijalari va tashqi ulanishlar holati [v1.2 reliz qaydida](docs/release_v1_2.md) yuritiladi. Egasining jonli Telegram oqimi yakunlanmaguncha reliz qaydi yakuniy deb belgilanmaydi.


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
