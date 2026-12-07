# LifeOS ma'lumotlar bazasi tuzilmasi

Ushbu hujjat LifeOS ning SQLite sxemasi va ma'lumotlar qatlami qoidalarini belgilaydi. Unda vazifalar, kunlik qaydlar va kunlik rejalar uchun jadvallar, ustunlar hamda JSON dan ko'chirish xaritasi berilgan. Eski `data/tasks.json` manba nusxasi saqlanadi; kundalik vazifa amallari `data/lifeos.db` bazasida bajariladi.

## Umumiy qoidalar

- `note_date` va `plan_date` foydalanuvchining Toshkentdagi mahalliy sanasini `YYYY-MM-DD` ko'rinishida saqlaydi.
- `created_at`, `updated_at` va `completed_at` vaqt tamg'alari UTC da `YYYY-MM-DDTHH:MM:SS.sssZ` ko'rinishida saqlanadi.
- Majburiy matn qiymatlari saqlashdan oldin bosh va oxiridagi bo'shliqlardan tozalanadi. Bo'sh yoki faqat bo'shliqdan iborat qiymat qabul qilinmaydi.
- `deadline` qiymati bo'lmasa `NULL` saqlanadi. Bo'sh matn ishlatilmaydi.
- Sana maydonlari ilova qatlamida haqiqiy kalendar sana ekaniga tekshiriladi. Jadvaldagi `GLOB` tekshiruvi faqat yozilish shaklini nazorat qiladi.

## Ma'lumotlar qatlami

`database.py` barcha ilova SQL so'rovlarining yagona joyidir. Telegram bot, terminal boshqaruvi, AI rejalashtiruvchisi va migratsiya skripti bazaga shu moduldagi funksiyalar orqali murojaat qiladi.

`LIFEOS_DB_PATH` muhit sozlamasi baza faylini tanlaydi. U yo'q bo'lsa, barcha ishga tushirish usullari `data/lifeos.db` ni ishlatadi. Sinov jarayonida uni vaqtincha `data/lifeos_test.db` ga o'rnatib, testlardan so'ng olib tashlash mumkin. CLI, Telegram bot va AI rejalashtiruvchisi `.env` faylini bazani yuklashdan oldin o'qiydi, shu sababli tanlangan yo'l ular uchun bir xil bo'ladi.

| Funksiya | Vazifasi | Natijasi |
| --- | --- | --- |
| `connection_manager(db_path)` | Baza ulanishini ochadi, tranzaksiyani yakunlaydi va ulanishni yopadi. | `with` ichida ishlatiladigan ulanish. |
| `initialize_database(db_path)` | Jadvallar va indeksni ular yo'q bo'lsa yaratadi. | Hech narsa qaytarmaydi. |
| `get_daily_plan(plan_date, db_path)` | Sana bo'yicha tasdiqlangan kunlik rejani oladi. | Reja lug'ati yoki `None`. |
| `get_weekly_review_data(end_date, days, db_path)` | Toshkent sanalari bo'yicha bajarilgan va kutilayotgan vazifalar, rejalar, qaydlar hamda progressni yig'adi. | Faktlar lug'ati. |
| `get_weekly_review(week_start, week_end, db_path)` | Sana oralig'i uchun haftalik tahlilni oladi. | Tahlil lug'ati yoki `None`. |
| `save_weekly_review_draft(week_start, week_end, answers, ai_summary, db_path)` | Tahlilni tasdiqlanmagan qoralama sifatida saqlaydi yoki yangilaydi. | Qoralama lug'ati. |
| `confirm_weekly_review(review_id, db_path)` | Qoralamani tasdiqlangan holatga o'tkazadi. | Yangilangan tahlil lug'ati yoki `None`. |
| `delete_weekly_review_draft(review_id, db_path)` | Faqat tasdiqlanmagan tahlil qoralamasini o'chiradi. | O'chirilgan bo'lsa `True`. |
| `get_daily_note(note_date, db_path)` | Sana bo'yicha kun yakuni qaydini oladi. | Qayd lug'ati yoki `None`. |
| `get_daily_notes(start_date, end_date, db_path)` | Sana oralig'idagi qaydlarni oladi; haftalik tahlil uchun ishlatiladi. | Sana tartibidagi qaydlar ro'yxati. |
| `save_daily_note(content, note_date, db_path)` | Kunlik qaydni saqlaydi yoki shu sana uchun yangilaydi. | Saqlangan qayd lug'ati. |
| `save_daily_plan(content, model, plan_date, db_path)` | Foydalanuvchi tasdiqlagan rejani saqlaydi yoki shu sana rejasini yangilaydi. | Saqlangan reja lug'ati. |
| `add_task(title, domain, priority, deadline, db_path)` | Takrorlanmagan vazifani qo'shadi. | Yangi vazifa maydonlari lug'ati. |
| `get_tasks(status, db_path)` | Barcha vazifalarni yoki berilgan holatdagilarni oladi. | Vazifalar lug'atlari ro'yxati. |
| `get_task_progress(db_path)` | Barcha, bajarilgan va bajarilmagan vazifalar sonini hamda foizini hisoblaydi. | `total`, `done`, `pending`, `percent` maydonli lug'at. |
| `get_task(task_id, db_path)` | Doimiy ID bo'yicha bitta vazifani oladi. | Vazifa lug'ati yoki `None`. |
| `complete_task(task_id, db_path)` | Vazifani bajarildi deb belgilaydi. | Yangilangan vazifa yoki `None`. |
| `update_task(task_id, ..., db_path)` | Vazifa maydonlarini yangilaydi. | Yangilangan vazifa yoki `None`. |
| `delete_task(task_id, db_path)` | Vazifani o'chiradi. | O'chirilgan vazifa yoki `None`. |

`add_task`, `get_tasks`, `complete_task`, `update_task` va `delete_task` SQLite tranzaksiyasidan foydalanadi. Yozish amallari o'zgarishni boshlashdan oldin yozuv qulfini oladi. Qiymatlar parametrli so'rovlar orqali uzatiladi.

Tonggi eslatma sozlamasi va kunlik yuborish urinishlari ham shu SQLite bazasida saqlanadi. `reminder_settings` egasining yoqish yoki o'chirish tanlovini saqlaydi. `reminder_log` har bir egasi va Toshkent sanasi uchun yagona qayd saqlaydi; yuborishdan avval qayd atomar qo'shiladi, shuning uchun Windows vazifasi takror ishga tushsa ham qayta xabar yuborilmaydi.

Vazifalar ro'yxatida `#id` ko'rsatiladi. Telegram buyruqlari (`/done`, `/edit`, `/del`), inline tugmalar va terminal boshqaruvi aynan shu doimiy ID bilan ishlaydi. Vazifa o'chirilganda qolgan ID lar o'zgarmaydi; yangi vazifaga yangi ID beriladi.

`DatabaseLockedError` bazaning bandligini, `DatabasePathError` fayl manzili yoki ruxsat muammosini, `DatabaseConstraintError` jadval qoidasi buzilganini bildiradi. Bularning barchasi `DatabaseError` turidan kelib chiqadi va foydalanuvchiga maxfiy ma'lumotlarsiz tushunarli sabab ko'rsatadi.

## `tasks` jadvali

Har bir yozuv bitta vazifani ifodalaydi. `id` vazifaning doimiy raqami bo'lib, foydalanuvchiga ko'rsatiladigan ro'yxat o'rni bilan bir xil bo'lishi shart emas.

```sql
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    domain TEXT NOT NULL DEFAULT 'Umumiy'
        CHECK (length(trim(domain)) > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'done')),
    priority INTEGER NOT NULL DEFAULT 2
        CHECK (priority BETWEEN 1 AND 3),
    deadline TEXT
        CHECK (
            deadline IS NULL OR
            deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        ),
    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    completed_at TEXT,
    CHECK (
        (status = 'pending' AND completed_at IS NULL) OR
        (status = 'done' AND completed_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_priority
    ON tasks(status, priority, id);
```

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Vazifaning o'zgarmas, avtomatik beriladigan raqami. |
| `title` | `TEXT NOT NULL` | Vazifa nomi. Bo'sh nom qabul qilinmaydi. |
| `domain` | `TEXT NOT NULL DEFAULT 'Umumiy'` | Vazifa sohasi, masalan, `Universitet`, `Kod` yoki `Savdo`. Bo'sh qiymat qabul qilinmaydi. |
| `status` | `TEXT NOT NULL`, `pending` yoki `done` | Vazifaning bajarilish holati. Yangi vazifaning holati `pending`. |
| `priority` | `INTEGER NOT NULL`, 1 dan 3 gacha | Muhimlik darajasi: 1 eng muhim, 2 o'rtacha, 3 pastroq. Yangi vazifa uchun qiymat 2. |
| `deadline` | `TEXT`, bo'sh bo'lishi mumkin | Vazifaning oxirgi muddati, `YYYY-MM-DD` ko'rinishida. Muddati yo'q bo'lsa `NULL`. |
| `created_at` | `TEXT NOT NULL` | Vazifa yaratilgan vaqt, UTC da. Qiymat berilmasa SQLite joriy UTC vaqtini qo'yadi. |
| `completed_at` | `TEXT`, bo'sh bo'lishi mumkin | Vazifa bajarilgan vaqt, UTC da. `pending` bo'lsa `NULL`, `done` bo'lsa to'ldiriladi. |

### Vazifa holatini yangilash

Vazifa `done` ga o'tkazilganda `completed_at` ham shu amal ichida yoziladi. Vazifa qayta `pending` qilinsa, `completed_at` `NULL` qilinadi. Har ikki maydon bitta tranzaksiyada yangilanadi.

### Takroriy vazifalarni aniqlash

- Yangi vazifa saqlashdan oldin `title` va `domain` chetidagi bo'shliqlar olib tashlanadi, ketma-ket ichki bo'shliqlar bittaga keltiriladi.
- Ilova Python `casefold()` usuli bilan nom va sohani kichik harfga normallashtirib tekshiradi.
- Bir xil normallashtirilgan nom va sohaga ega `pending` vazifa bor bo'lsa, yangi vazifa rad etiladi va foydalanuvchiga mavjud vazifa ko'rsatiladi.
- Oldin `done` bo'lgan vazifa keyin yana yaratilishi mumkin. Bu takrorlanuvchi odatiy vazifalarni qo'llab-quvvatlaydi.
- Tekshiruv va qo'shish SQLite tranzaksiyasida bajariladi, shunda bir vaqtdagi ikkita so'rov bir xil vazifani takror qo'sha olmaydi.

## `daily_notes` jadvali

Har bir mahalliy sana uchun bitta kunlik qayd saqlanadi. O'sha kun uchun qayd yana yuborilsa, yangi qator yaratish o'rniga mavjud qator yangilanadi.

```sql
CREATE TABLE IF NOT EXISTS daily_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_date TEXT NOT NULL UNIQUE
        CHECK (note_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
```

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Qaydning o'zgarmas, avtomatik beriladigan raqami. |
| `note_date` | `TEXT NOT NULL UNIQUE` | Qayd tegishli bo'lgan Toshkent mahalliy sanasi. Har sanaga bitta qayd. |
| `content` | `TEXT NOT NULL` | Foydalanuvchining kunlik qaydi. Bo'sh matn qabul qilinmaydi. |
| `created_at` | `TEXT NOT NULL` | Qayd ilk yaratilgan UTC vaqt. Qayd tahrirlanganda o'zgarmaydi. |
| `updated_at` | `TEXT NOT NULL` | Qayd oxirgi marta tahrirlangan UTC vaqt. Ilova har yangilashda bu maydonni o'zgartiradi. |

### Kunlik qaydlar bilan ishlash

`/note` buyrug'i kun xulosasi, to'siqlar, g'oyalar va bajarilmagan vazifalar sabablarini `daily_notes` jadvaliga yozadi. Har bir sana uchun bitta qayd saqlanadi; shu sana qayta yuborilsa, mavjud qayd yangilanadi. Qaydlar shaxsiy bo'lgani uchun buyruq faqat bot egasining shaxsiy Telegram chatida ishlaydi. `get_daily_notes(start_date, end_date)` haftalik tahlil uchun qaydlarni sana oralig'ida beradi.

## `daily_plans` jadvali

Har bir mahalliy sana uchun bitta joriy kunlik reja saqlanadi. Shu kun uchun reja qayta tuzilsa, mavjud qatorning matni va model nomi yangilanadi; yaratilgan vaqt saqlanib qoladi.

```sql
CREATE TABLE IF NOT EXISTS daily_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_date TEXT NOT NULL UNIQUE
        CHECK (plan_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    model TEXT,
    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
```

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Rejaning o'zgarmas, avtomatik beriladigan raqami. |
| `plan_date` | `TEXT NOT NULL UNIQUE` | Reja tegishli bo'lgan Toshkent mahalliy sanasi. Har sanaga bitta joriy reja. |
| `content` | `TEXT NOT NULL` | AI tuzgan yoki foydalanuvchi saqlagan reja matni. Bo'sh matn qabul qilinmaydi. |
| `model` | `TEXT`, bo'sh bo'lishi mumkin | Reja AI bilan tuzilgan bo'lsa ishlatilgan model nomi. Qo'lda yozilgan rejada `NULL`. |
| `created_at` | `TEXT NOT NULL` | Reja ilk yaratilgan UTC vaqt. Qayta tuzilganda o'zgarmaydi. |
| `updated_at` | `TEXT NOT NULL` | Reja oxirgi marta yangilangan UTC vaqt. Ilova har yangilashda bu maydonni o'zgartiradi. |

## `weekly_reviews` jadvali

Haftalik tahlil besh javob va sun'iy intellekt xulosasini avval `draft` holatida saqlaydi. Foydalanuvchi Telegramdagi tasdiqlash tugmasini bosgandagina holat `confirmed` bo'ladi. Har bir sana oralig'i uchun bitta tahlil saqlanadi; mavjud qoralama qayta yozilishi mumkin, tasdiqlangan tahlil esa yangilanmaydi.

```sql
CREATE TABLE IF NOT EXISTS weekly_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_start TEXT NOT NULL
        CHECK (week_start GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    week_end TEXT NOT NULL
        CHECK (week_end GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    answers_json TEXT NOT NULL,
    ai_summary TEXT NOT NULL CHECK (length(trim(ai_summary)) > 0),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (week_start <= week_end),
    UNIQUE (week_start, week_end)
);
```

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Haftalik tahlilning o'zgarmas raqami. |
| `week_start`, `week_end` | `TEXT NOT NULL`, `YYYY-MM-DD` | Toshkent sanasidagi tahlil davrining boshi va oxiri. Sana jufti yagona. |
| `answers_json` | `TEXT NOT NULL` | Besh savolga berilgan javoblar JSON shaklida. |
| `ai_summary` | `TEXT NOT NULL` | Faktlar, javoblar va kelasi hafta takliflarini ajratgan tahlil matni. |
| `status` | `TEXT`, `draft` yoki `confirmed` | Tahlil tasdiqlanishidan oldingi yoki keyingi holati. |
| `created_at` | `TEXT NOT NULL` | Tahlil ilk yozilgan UTC vaqt. |
| `updated_at` | `TEXT NOT NULL` | Tahlil oxirgi yangilangan UTC vaqt. |

`get_weekly_review_data(end_date, days)` Toshkent mahalliy sanalari bo'yicha davrni hisoblaydi. Bajarilgan vazifalarni `completed_at` vaqtini Toshkent vaqtiga o'tkazib tanlaydi; bajarilmagan vazifalar joriy `pending` holatidan olinadi. Kunlik rejalar va qaydlar sana oralig'i bilan olinadi, progress esa barcha vazifalardan qayta hisoblanadi. O'qish amallari bitta tranzaksiyada bajariladi.

`/review` buyrug'i faqat bot egasining shaxsiy chatida ishlaydi. Javoblar va AI natijasi tasdiqlash tugmasi bosilguncha `draft` bo'ladi. Qayta yozish qoralamani yangilaydi; bekor qilish faqat qoralamani o'chiradi. Vazifalar jadvaliga ta'sir qilmaydi.

## `migration_log` texnik jadvali

JSON dan SQLite ga ko'chirish skripti bu jadvaldan migratsiyani qayta-qayta ishga tushirishni xavfsiz qilish uchun foydalanadi. U foydalanuvchi vazifasi emas, balki manba faylining xeshi va ko'chirilgan SQLite ID larini qayd etadi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `source_path` | `TEXT PRIMARY KEY` | Ko'chirilgan manba faylining nisbiy yo'li. Har manba uchun bitta migratsiya qaydi bo'ladi. |
| `source_sha256` | `TEXT NOT NULL` | Migratsiya vaqtida JSON baytlaridan hisoblangan xesh. Manba o'zgarsa, avtomatik qayta import to'xtatiladi. |
| `imported_count` | `INTEGER NOT NULL` | Shu migratsiyada ko'chirilgan qatorlar soni. Manba ro'yxati bilan solishtirish uchun ishlatiladi. |
| `task_ids_json` | `TEXT NOT NULL` | Manbadagi tartib bo'yicha yaratilgan SQLite `tasks.id` qiymatlari ro'yxati. Takroriy manba qatorlarini ham alohida saqlaydi. |
| `migrated_at` | `TEXT NOT NULL` | Migratsiya qaydi yozilgan UTC vaqt. |

Bu jadval migratsiya skriptida `CREATE TABLE IF NOT EXISTS` bilan yaratiladi. Vazifalar va migratsiya qaydi bitta tranzaksiyada saqlanadi; xato bo'lsa, ikkalasi ham qaytariladi.

## Tonggi eslatma jadvallari

`reminder_settings` jadvalida foydalanuvchi tanlagan eslatma holati saqlanadi. Eslatma sukut bo'yicha o'chirilgan; faqat `ALLOWED_USER_ID` egasi `/reminder on` yoki `/reminder off` orqali holatni o'zgartira oladi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `user_id` | `INTEGER PRIMARY KEY`, musbat | Eslatma oluvchining Telegram ID raqami. Bot faqat sozlangan egasiga yuboradi. |
| `enabled` | `INTEGER`, 0 yoki 1 | Eslatma o'chirilgan yoki yoqilganini bildiradi. |
| `updated_at` | `TEXT NOT NULL` | Holat oxirgi marta o'zgartirilgan UTC vaqt. |

`reminder_log` bir kunda bir martadan ortiq yuborish urinishini to'sadi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `user_id` | `INTEGER`, musbat | Eslatma egasining Telegram ID raqami. |
| `reminder_date` | `TEXT`, `YYYY-MM-DD` | Eslatma tegishli bo'lgan Toshkent mahalliy sanasi. |
| `status` | `TEXT`, `sending`, `sent` yoki `failed` | Yuborish urinishining holati. `sending` qaydi Telegram so'rovidan oldin yoziladi. |
| `attempted_at` | `TEXT NOT NULL` | Urinish boshlangan UTC vaqt. |
| `finished_at` | `TEXT`, bo'sh bo'lishi mumkin | Urinish yakunlangan UTC vaqt. |
| `error_type` | `TEXT`, bo'sh bo'lishi mumkin | Xato yuz berganda faqat xato turi; xato matni yoki token saqlanmaydi. |

`(user_id, reminder_date)` birlamchi kaliti dublikatni cheklaydi. Yuborish xatosi bo'lsa ham shu sana uchun avtomatik qayta urinish qilinmaydi. Bu tanlov noaniq Telegram xatosidan keyingi dublikat xabar xavfini kamaytiradi, lekin xato kuni eslatma yetib bormasligi mumkin.

## Bo'sh qiymatlar va sanalarni tekshirish

- `title`, `content`, `domain`, `status`, `priority`, `created_at`, `note_date`, `plan_date`, `updated_at` majburiy maydonlardir.
- Matnli majburiy maydonlar `strip()` qilingandan keyin tekshiriladi. Bo'sh qolsa saqlash rad etiladi.
- `domain` yuborilmasa `Umumiy` ishlatiladi; yuborilib, faqat bo'sh joylardan iborat bo'lsa, rad etiladi.
- `deadline`, `completed_at` va `model` kerak bo'lmaganda `NULL` bo'ladi. Bo'sh matn `NULL` o'rniga qo'yilmaydi.
- `deadline`, `note_date` va `plan_date` avval aniq `YYYY-MM-DD` shakliga, so'ng haqiqiy sana ekaniga tekshiriladi.
- `status` faqat `pending` yoki `done`; `priority` faqat 1, 2 yoki 3 bo'lishi mumkin.
- `status` va `completed_at` o'zaro mos bo'lishi shart. Bajarilmagan vazifada tugallangan vaqt bo'lmaydi; bajarilgan vazifada bo'lishi shart.

## JSON dan SQLite ga ko'chirish xaritasi

Bu xarita `data/tasks.json` dan SQLite ga bajarilgan ko'chirishda qo'llanilgan qoidalarni ko'rsatadi. Migratsiya natijasi `migration_log` jadvalida qayd etiladi; skript qayta ishga tushsa, vazifalarni takroran qo'shmaydi.

| Eski `tasks.json` maydoni | Yangi `tasks` maydoni | Ko'chirish qoidasi |
| --- | --- | --- |
| `nom` | `title` | Bo'shliqlarni tozalab saqlash; bo'sh nomlarni ko'chirishdan oldin ko'rib chiqish kerak. |
| `soha` | `domain` | Bo'sh yoki yo'q bo'lsa `Umumiy` ishlatish. |
| `bajarildi` | `status` | `false` qiymati `pending`, `true` qiymati `done` bo'ladi. |
| Yo'q | `id` | SQLite avtomatik yaratadi. |
| Yo'q | `priority` | Ko'chirilgan vazifaga 2 beriladi. |
| Yo'q | `deadline` | `NULL` bo'ladi. |
| Yo'q | `created_at` | Ko'chirish vaqti UTC da yoziladi; asl yaratilgan vaqt mavjud emas. |
| Yo'q | `completed_at` | `done` vazifaga ko'chirish vaqti UTC da yoziladi; `pending` vazifaga `NULL`. |

## Hozirgi qarorlar

- `daily_notes` va `daily_plans` da sanaga `UNIQUE` qo'yiladi: bir sanada bitta joriy qayd va bitta joriy reja bo'ladi.
- `weekly_reviews` sana oralig'iga `UNIQUE` qo'yadi; faqat `draft` tahlil qayta yoziladi yoki bekor qilinadi, `confirmed` tahlil o'zgarmaydi.
- AI reja taklifi tasdiqlanguncha vaqtincha bot xotirasida turadi; faqat tasdiqlash amali `daily_plans` jadvaliga yozadi.
- Reja sanasi Toshkent mahalliy sanasi bo'ladi. Shu sana uchun tasdiqlangan yangi reja eski yozuvni yangilaydi.
- Rejalarning eski nusxalari bu sxemada alohida saqlanmaydi. Rejalar tarixi kerak bo'lsa, keyingi versiyada `daily_plan_history` jadvalini qo'shish masalasi ko'rib chiqiladi.
- Telegram bot ommaviy sinov rejimida ishlasa, barcha foydalanuvchilar bir xil vazifalar ro'yxatini ko'radi. Hozir alohida foydalanuvchi ma'lumotlari saqlanmaydi.
