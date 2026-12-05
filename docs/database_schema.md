# LifeOS ma'lumotlar bazasi tuzilmasi

Ushbu hujjat LifeOS ning SQLite bazasi uchun birinchi sxemani belgilaydi. Unda vazifalar, kunlik qaydlar va kunlik rejalar uchun jadvallar, ustunlar, qiymat qoidalari va JSON dan ko'chirish xaritasi berilgan. Bu bosqichda mavjud JSON fayllari o'zgartirilmaydi.

## Umumiy qoidalar

- `note_date` va `plan_date` foydalanuvchining Toshkentdagi mahalliy sanasini `YYYY-MM-DD` ko'rinishida saqlaydi.
- `created_at`, `updated_at` va `completed_at` vaqt tamg'alari UTC da `YYYY-MM-DDTHH:MM:SS.sssZ` ko'rinishida saqlanadi.
- Majburiy matn qiymatlari saqlashdan oldin bosh va oxiridagi bo'shliqlardan tozalanadi. Bo'sh yoki faqat bo'shliqdan iborat qiymat qabul qilinmaydi.
- `deadline` qiymati bo'lmasa `NULL` saqlanadi. Bo'sh matn ishlatilmaydi.
- Sana maydonlari ilova qatlamida haqiqiy kalendar sana ekaniga tekshiriladi. Jadvaldagi `GLOB` tekshiruvi faqat yozilish shaklini nazorat qiladi.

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

## Bo'sh qiymatlar va sanalarni tekshirish

- `title`, `content`, `domain`, `status`, `priority`, `created_at`, `note_date`, `plan_date`, `updated_at` majburiy maydonlardir.
- Matnli majburiy maydonlar `strip()` qilingandan keyin tekshiriladi. Bo'sh qolsa saqlash rad etiladi.
- `domain` yuborilmasa `Umumiy` ishlatiladi; yuborilib, faqat bo'sh joylardan iborat bo'lsa, rad etiladi.
- `deadline`, `completed_at` va `model` kerak bo'lmaganda `NULL` bo'ladi. Bo'sh matn `NULL` o'rniga qo'yilmaydi.
- `deadline`, `note_date` va `plan_date` avval aniq `YYYY-MM-DD` shakliga, so'ng haqiqiy sana ekaniga tekshiriladi.
- `status` faqat `pending` yoki `done`; `priority` faqat 1, 2 yoki 3 bo'lishi mumkin.
- `status` va `completed_at` o'zaro mos bo'lishi shart. Bajarilmagan vazifada tugallangan vaqt bo'lmaydi; bajarilgan vazifada bo'lishi shart.

## JSON ma'lumotlarini kelajakda ko'chirish xaritasi

Bu xarita keyingi ko'chirish darsi uchun; hozir hech qanday ma'lumot ko'chirilmaydi.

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
- Rejalarning eski nusxalari bu sxemada alohida saqlanmaydi. Rejalar tarixi kerak bo'lsa, keyingi versiyada `daily_plan_history` jadvalini qo'shish masalasi ko'rib chiqiladi.
- LifeOS hozir bitta foydalanuvchiga mo'ljallangan. Shu sababli alohida foydalanuvchilar jadvali va tashqi kalit hozircha kerak emas.
