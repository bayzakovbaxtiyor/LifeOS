# LifeOS ma'lumotlar bazasi tuzilmasi

Ushbu hujjat LifeOS ning SQLite sxemasi va ma'lumotlar qatlami qoidalarini belgilaydi. Unda vazifalar, kunlik qaydlar, vaqt bloklari va kunlik rejalar uchun jadvallar, ustunlar hamda JSON dan ko'chirish xaritasi berilgan. Eski `data/tasks.json` faqat egasining mahalliy migratsiya nusxasi bo'lib, Git ga kiritilmaydi; kundalik vazifa amallari `data/lifeos.db` bazasida bajariladi. Universitet jadvali, HEMIS importi, vaqt bloklari, imtihon tayyorgarligi, AI to'garagi qaydlari, Telegram forum topiklari, bilimlar grafigi, Google Docs qaydlari, manbali media qoralamalari, bilim takrorlash, AI provayder sarfi, manbalar dayjesti, kurs mundarijasi, vositalar reestri, demo/backtest jurnali, til, Work and Travel, logistika, YHQ, mutolaa va salomatlik uchun 1–21-versiya migratsiyalari ishlatiladi.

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
| `bind_telegram_topic(chat_id, thread_id, subject, created_by, topic_type, db_path)` | Forumdagi topikni fan yoki loyiha bilan bog'laydi; guruh va topik juftligida takror yozuv yaratmaydi. | Faol topik lug'ati. |
| `get_telegram_topic(chat_id, thread_id, active_only, db_path)` | Guruh va topik ID bo'yicha bog'lanishni oladi. | Topik lug'ati yoki `None`. |
| `get_telegram_topics(chat_id, active_only, db_path)` | Guruhdagi topik bog'lanishlarini ro'yxatlaydi. | Topik lug'atlari ro'yxati. |
| `unbind_telegram_topic(chat_id, thread_id, db_path)` | Topik bog'lanishini o'chirmasdan nofaol qiladi. | Nofaol qator yoki topilmasa `None`. |
| `get_daily_plan_blocks(plan_date, db_path)` | Tasdiqlangan rejaning vaqt bloklarini oladi. | Boshlanish vaqti bo'yicha tartiblangan bloklar. |
| `get_busy_intervals(busy_date, db_path)` | Sana uchun darslar, qo'lda band vaqtlar va tasdiqlangan bloklarni oladi. | To'siqlar ro'yxati. |
| `add_busy_interval(busy_date, start_time, end_time, title, db_path)` | Dars yoki boshqa blok bilan kesishmaydigan band vaqtni qo'shadi. | Yangi band vaqt lug'ati. |
| `delete_busy_interval(interval_id, db_path)` | Qo'lda kiritilgan band vaqtni ID bilan o'chiradi. | O'chirilgan qator yoki `None`. |
| `save_daily_plan_with_blocks(content, model, plan_date, blocks, db_path)` | Jadvalni qayta tekshirib, reja matni va vaqt bloklarini bitta tranzaksiyada saqlaydi. | Saqlangan reja lug'ati; kesishuvda `ScheduleConflictError`. |
| `get_weekly_review_data(end_date, days, db_path, owner_id)` | Toshkent sanalari bo'yicha vazifalar, rejalar, qaydlar, progress, mutolaa, salomatlik va W08 shaxsiy soha yig'indilarini o'qiydi. `owner_id` berilsa, egaga bog'langan WAT va YHQ yozuvlarini chegaralaydi. | Faktlar lug'ati. |
| `get_weekly_review(week_start, week_end, db_path)` | Sana oralig'i uchun haftalik tahlilni oladi. | Tahlil lug'ati yoki `None`. |
| `save_weekly_review_draft(week_start, week_end, answers, ai_summary, db_path)` | Tahlilni tasdiqlanmagan qoralama sifatida saqlaydi yoki yangilaydi. | Qoralama lug'ati. |
| `confirm_weekly_review(review_id, db_path)` | Qoralamani tasdiqlangan holatga o'tkazadi. | Yangilangan tahlil lug'ati yoki `None`. |
| `delete_weekly_review_draft(review_id, db_path)` | Faqat tasdiqlanmagan tahlil qoralamasini o'chiradi. | O'chirilgan bo'lsa `True`. |
| `get_daily_note(note_date, db_path)` | Sana bo'yicha kun yakuni qaydini oladi. | Qayd lug'ati yoki `None`. |
| `get_daily_notes(start_date, end_date, db_path)` | Sana oralig'idagi qaydlarni oladi; haftalik tahlil uchun ishlatiladi. | Sana tartibidagi qaydlar ro'yxati. |
| `save_daily_note(content, note_date, db_path)` | Kunlik qaydni saqlaydi yoki shu sana uchun yangilaydi. | Saqlangan qayd lug'ati. |
| `save_daily_plan(content, model, plan_date, db_path)` | Vaqt bloksiz eski reja yozuvlarini saqlash uyumluligi. | Saqlangan reja lug'ati. |
| `add_task(title, domain, priority, deadline, db_path)` | Takrorlanmagan vazifani qo'shadi. | Yangi vazifa maydonlari lug'ati. |
| `get_tasks(status, db_path, domain)` | Barcha vazifalarni yoki holat va soha bo'yicha filtrlangan vazifalarni oladi. | Vazifalar lug'atlari ro'yxati. |
| `get_task_progress(db_path)` | Barcha, bajarilgan va bajarilmagan vazifalar sonini hamda foizini hisoblaydi. | `total`, `done`, `pending`, `percent` maydonli lug'at. |
| `get_task(task_id, db_path)` | Doimiy ID bo'yicha bitta vazifani oladi. | Vazifa lug'ati yoki `None`. |
| `complete_task(task_id, db_path)` | Vazifani bajarildi deb belgilaydi. | Yangilangan vazifa yoki `None`. |
| `update_task(task_id, ..., db_path)` | Vazifa maydonlarini yangilaydi. | Yangilangan vazifa yoki `None`. |
| `delete_task(task_id, db_path)` | Vazifani o'chiradi. | O'chirilgan vazifa yoki `None`. |
| `create_media_ingestion(record, db_path)` | Manba fayli yoki transkript qoralamasini saqlaydi; Telegram xabari takror kelsa mavjud yozuvni qaytaradi. | Media qoralamasi lug'ati. |
| `get_media_ingestion(ingest_id, db_path)` | Media qoralamasini yozuv raqami bilan oladi. | Qoralama lug'ati yoki `None`. |
| `update_media_ingestion(ingest_id, ..., db_path)` | Tahrir, tanlangan manzillar va har bir manzil holatini yangilaydi. | Yangilangan qoralama yoki `None`. |
| `cancel_media_ingestion(ingest_id, db_path)` | Faqat tasdiqlanmagan qoralamani bekor qiladi. | Bekor qilingan qoralama yoki `None`. |
| `record_llm_usage(...)` | Provayder, model, so'rov turi, kechikish, token sarfi va taxminiy xarajatni matnsiz qayd etadi. | Yagona urinish raqami. |
| `get_llm_usage_logs(request_id, limit, db_path)` | So'rov raqami bo'yicha xavfsiz sarf metama'lumotlarini qaytaradi. | Sarf qaydlari ro'yxati. |
| `upsert_channel_registry(rows, db_path)` | Blueprintdagi manbalarni SRC kodi bo'yicha takrorlamasdan yangilaydi; bo'sh havola oldingi berilgan havolani o'chirmaydi. | Reestrdagi qatorlar soni. |
| `get_channels_registry(db_path)` | SRC-01–SRC-18 reestrini va ruxsat metama'lumotlarini oladi. | SRC kodi bo'yicha tartiblangan lug'atlar. |
| `import_authorized_digest(source, items, confirmed_by, cursor, db_path)` | Ruxsat tasdig'i, manba, e'lonlar va cursorni bitta tranzaksiyada yozadi. | Yangi, yangilangan va o'zgarmagan qatorlar soni. |
| `get_digest_sources(db_path)` | Dayjest manbalari va oxirgi muvaffaqiyatli importni oladi. | Manba lug'atlari. |
| `get_digest_items(item_type, limit, db_path)` | Faqat tasdiqlangan ruxsatli dayjest yozuvlarini tur bo'yicha oladi. | Sana bo'yicha tartiblangan e'lonlar. |
| `upsert_course_catalog(source_code, materials, imported_by, db_path)` | Mahalliy kurs darslari va fayllarini ruxsat holati bilan SRC kodi bo'yicha yangilaydi. | Kiritilgan darslar va materiallar soni. |
| `get_course_materials(source_code, course_name, db_path)` | Manifestda mavjud kurs fayllari va ruxsat holatini oladi. | Kurs va dars tartibidagi fayllar. |
| `create_course_ingest_draft(source_code, course_name, lessons, excluded_material_count, created_by, db_path)` | Faqat ruxsatli materiallardan tasdiqlanadigan mundarija qoralamasini yozadi. | Qoralama lug'ati. |
| `confirm_course_ingest_draft(draft_id, confirmed_by, db_path)` | Dars tugunlari va kurs-manba bog'lanishini tranzaksiyada tasdiqlaydi. | Yaratilgan yoki mavjud Brain tugunlari. |
| `get_course_material_sources(node_id, db_path)` | Brain tuguniga bog'langan ruxsatli asl fayl manbalarini topadi. | Manba fayllari va kurs metama'lumotlari. |
| `add_tool_registry_entry(...)` | Vosita nomi, manba HTTPS havolasi, versiyasi va platformasini takrorlamasdan kiritadi yoki yangilaydi. | Vosita qatori. |
| `get_tools_registry(domain, db_path)` | Soha bo'yicha vositalar va uch tekshiruv holatini o'qiydi; hech qanday tashqi kodni ishga tushirmaydi. | Tartiblangan vosita qatorlari. |
| `update_tool_registry_state(...)` | O'rnatish, Windows sinovi yoki LifeOS aloqasi holatini sana va dalil bilan qayd qiladi. | Yangilangan vosita qatori yoki `None`. |
| `create_tool_action_request(...)` | O'rnatish yoki ishga tushirish amalini egasining alohida qaroriga yuboradi. | Kutilayotgan tasdiq qatori. |
| `decide_tool_action_request(...)` | So'rovni uni boshlagan egasi tasdiqlaydi yoki rad etadi; buyruqni o'zi bajarmaydi. | Qaror holatidagi so'rov. |
| `add_trade_journal_entry(...)` | Faqat demo yoki backtest mashqini yozadi; real savdo rejimi mavjud emas. | Yangi, o'zgarmas ID li jurnal qatori. |
| `get_trade_journal_entries(mode, db_path)` | Jurnalni hammasi, demo yoki backtest bo'yicha ID tartibida o'qiydi. | Jurnal qatorlari. |
| `trade_analytics.hisobla_trade_stats(entries, mode)` | Python'da yutuqlar ulushi, o'rtacha rejalangan nisbat, foyda omili va zarar ketma-ketligini hisoblaydi. | Ko'rsatkichlar hamda hisoblab bo'lmaydigan qiymatlarning sabablari. |
| `create_live_check_draft(config, created_by, db_path)` | Ega kiritgan chegaralarni tasdiq kutayotgan qoralama sifatida saqlaydi. | Qoralama sozlamasi. |
| `confirm_live_check_draft(draft_id, confirmed_by, db_path)` | Qoralamani faqat uni yaratgan egasi tasdiqlaydi. | Tasdiqlangan sozlama yoki topilmasa `None`. |
| `get_live_check_settings(status, db_path)` | Oxirgi tasdiqlangan yoki kutilayotgan mezonlarni oladi. | Sozlama lug'ati yoki `None`. |
| `save_live_check_report(report, config_snapshot, created_by, settings_id, db_path)` | Beshta mezonning o'quv natijasini va ishlatilgan chegara nusxasini saqlaydi. | Hisobot ID si va saqlangan nusxa. |
| `get_live_check_reports(limit, db_path)` | Saqlangan o'quv hisobotlarini yangi sanadan boshlab oladi. | Hisobotlar ro'yxati. |

`add_task`, `get_tasks`, `complete_task`, `update_task` va `delete_task` SQLite tranzaksiyasidan foydalanadi. Yozish amallari o'zgarishni boshlashdan oldin yozuv qulfini oladi. Qiymatlar parametrli so'rovlar orqali uzatiladi.

Tonggi eslatma sozlamasi va kunlik yuborish urinishlari ham shu SQLite bazasida saqlanadi. `reminder_settings` egasining yoqish yoki o'chirish tanlovini saqlaydi. `reminder_log` har bir egasi va Toshkent sanasi uchun yagona qayd saqlaydi; yuborishdan avval qayd atomar qo'shiladi, shuning uchun Windows vazifasi takror ishga tushsa ham qayta xabar yuborilmaydi.

Vazifalar ro'yxatida `#id` ko'rsatiladi. Telegram buyruqlari (`/done`, `/edit`, `/del`), inline tugmalar va terminal boshqaruvi aynan shu doimiy ID bilan ishlaydi. Vazifa o'chirilganda qolgan ID lar o'zgarmaydi; yangi vazifaga yangi ID beriladi.

`DatabaseLockedError` bazaning bandligini, `DatabasePathError` fayl manzili yoki ruxsat muammosini, `DatabaseConstraintError` jadval qoidasi buzilganini bildiradi. Bularning barchasi `DatabaseError` turidan kelib chiqadi va foydalanuvchiga maxfiy ma'lumotlarsiz tushunarli sabab ko'rsatadi.

## `media_ingestions` jadvali

To'qqizinchi migratsiya bitta rasm, PDF, MP4 video yoki foydalanuvchi bergan vaqt belgili transkript uchun qoralama va tasdiqlash holatini saqlaydi. Asl fayl baytlari bazaga yozilmaydi. Manba xabarining chat ID si va xabar ID si, fayl nomi va turi, hajmi, video davomiyligi yoki PDF sahifalari soni, o'qilgan matn, dalillar, konspekt, tanlangan manzillar, manzil yozish holatlari va ishlov vaqti saqlanadi.

`UNIQUE (source_chat_id, source_message_id)` bir Telegram xabaridan takroriy qoralama ochilishining oldini oladi. Qoralama `draft`, `saving`, `saved` yoki `cancelled` holatida bo'ladi. Har bir manzilning holati `target_status_json` da `pending`, `saved` yoki `failed` sifatida yuritiladi. Google Docs yozuvi LifeOS yozuv raqami bilan idempotent tekshiriladi. Bilim tuguni (`knowledge_nodes`) sarlavha, fan va manba bo'yicha `INSERT OR IGNORE` bilan takrorlanmaydi. Brain Vault fayli yozuv raqamidan tuzilgan nom va atomar almashtirish bilan yaratiladi. `processing_ms` media tekshiruvi, Gemini yuklash va qayta ishlash, hamda tashqi video faylini o'chirish urinishini qamrab oladi; Telegram dan faylni yuklab olish vaqti kirmaydi.

### W06 saqlash manzillari, ruxsat va tozalash

Qoralama Google Docs, AI Brain va Brain Vault manzillarini alohida tanlaydi. Google Docs manzili `.env` dagi yagona `LIFEOS_GOOGLE_DOC_ID` qiymatidir; yozish uchun bot ishlayotgan mahalliy OAuth hisobiga `documents` doirasida ruxsat beriladi va shu hisob tanlangan hujjatga tahrirlash huquqiga ega bo'lishi kerak. OAuth token `.secrets/google_docs_token.json` da turadi, Git ga kiritilmaydi. Tasdiqdan oldin manzillar o'zgarmaydi; bekor qilish barcha tanlangan manzillarga yozishni to'xtatadi.

Takrorni aniqlash manba Telegram chat va xabar ID lari, qaydning o'zgarmas `entry_id` yoki `ingest_id` raqami va har bir manzilning saqlash holati orqali bajariladi. Google Docs ga qo'shishdan avval o'sha noyob yozuv raqami hujjatdan qidiriladi. Hujjatni tekshirib bo'lmasa, tizim dublikat xavfi tug'diradigan avtomatik qayta yozishni bajarmaydi. AI Brain fan, sarlavha va manba kalitlari bilan takror bilim tuguni yaratmaydi; Brain Vault fayl nomi qoralama ID sidan olinadi.

Mahalliy asl media faqat vaqtinchalik tizim papkasida qayta ishlanadi; muvaffaqiyat yoki xatoda `finally` tozalashi uni o'chiradi. Audio xotirada ishlanadi va diskka yozilmaydi. SQLite ga asl fayl baytlari emas, qoralama matni va manba metama'lumoti yoziladi. Video tahlilida Gemini Files API ga yuborilgan nusxani o'chirish so'rovi yuboriladi; tarmoq yoki xizmat xatosi sababli tashqi nusxa o'chganini kafolatlab bo'lmaydi. Shu sabab video yuklash va o'chirish holati jurnal va jonli tekshiruv qaydida alohida baholanadi.

Avtomatik taqlid natijalari haqiqiy Google Docs ruxsati, jonli Telegram yetkazilishi yoki Gemini tahlilini tasdiqlamaydi. Har bir jonli tekshiruv sana, ishlatilgan xizmat, natija va qolgan muammoni `docs/w06_l07_integratsion_test_natijalari.md` faylida qayd etadi.

## `llm_usage_log` jadvali

O'n birinchi migratsiya AI provayderidagi har bir urinish uchun mazmunsiz hisob qaydini yaratadi. Gemini model zanjiridagi har bir urinish, OpenAI so'rovi va muharrir yoki CLI dan qo'lda import qilingan natija alohida provayder sifatida qayd etiladi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `attempt_id` | `TEXT PRIMARY KEY`, 32 kichik o'n oltilik belgi | Shu API yoki qo'lda import urinishining ID si. |
| `request_id` | `TEXT NOT NULL`, 32 kichik o'n oltilik belgi | Bitta mantiqiy so'rovdagi provayder urinishlarini guruhlaydi. |
| `attempt_number` | `INTEGER NOT NULL`, musbat | Shu so'rov ichidagi tartib raqami. |
| `provider` | `gemini`, `openai` yoki `manual_import` | Javob manbasini ko'rsatadi. |
| `model` | `TEXT NOT NULL`, 1–100 belgi | Ishlatilgan model yoki qo'lda ko'rsatilgan model nomi. |
| `task_type` | `TEXT NOT NULL`, 1–64 belgi | `plan`, `weekly_review` yoki `media_summary` kabi vazifa turi. |
| `request_type` | `text`, `image`, `pdf`, `audio` yoki `video` | So'rovning ma'lumot turi. |
| `latency_ms` | `INTEGER NOT NULL`, 0 yoki undan katta | Provayder javobining millisekunddagi davomiyligi. |
| `input_tokens`, `output_tokens` | `INTEGER`, bo'sh yoki 0 dan katta | Provayder qaytargan token sarfi; mavjud bo'lmasa `NULL`. |
| `estimated_cost_usd` | `REAL`, bo'sh yoki 0 dan katta | Gemini yoki OpenAI uchun sozlangan narx bo'yicha hisoblangan taxmin. Bu provayder hisob-fakturasi emas. |
| `status` | `success`, `failure` yoki `manual_import` | Urinish holati. |
| `error_code` | `TEXT`, bo'sh bo'lishi mumkin | Kalit va xato matnisiz qisqa kod, masalan `HTTP_503` yoki `QUOTA`. |
| `created_at` | `TEXT NOT NULL`, UTC | Urinish qayd etilgan vaqt. |

Jadvalda so'rov matni, javob matni, API kaliti, foydalanuvchi ID si yoki shaxsiy material saqlanmaydi. Sarf yozuvi parametrli SQL bilan `with conn:` tranzaksiyasida yoziladi. `AI_OPENAI_OPEN_TEXT_ENABLED` global ruxsati va so'rovdagi alohida rozilik bo'lmasa, `openai` tanlanmaydi. Shaxsiy yoki nozik ma'lumotlar ikkinchi provayderga o'tmaydi. OpenAI kirish hajmi, chiqish tokenlari va taxminiy xarajati `.env` dagi chegaralardan oshsa, HTTP so'rovidan oldin rad etiladi. Gemini ham so'rovdan oldin kirish tokenlarini hisoblab, JSON sxemasi va xizmat ustamasi uchun zaxira qo'shadi; to'rtta model urinishining jami eng yuqori taxmini `.env` dagi `AI_GEMINI_MAX_ESTIMATED_COST_USD` chegarasidan oshsa so'rov rad etiladi. Token hisoblagichi multimodal va sxemali so'rovda taxminal; qo'shilgan zaxira to'lovni aniq kafolatlamaydi. Narx sozlamalari [Google Gemini narxlari](https://ai.google.dev/gemini-api/docs/pricing) sahifasiga qarab yangilanadi.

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

Har bir mahalliy sana uchun bitta kunlik reja yozuvi saqlanadi. Yangi tasdiqlangan vaqt bloklari mavjud reja matniga qo'shiladi; yaratilgan vaqt saqlanib qoladi.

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
| `content` | `TEXT NOT NULL` | Tasdiqlangan reja matni va vaqt oralig'i. Yangi tasdiqlar avvalgi matnga qo'shiladi. |
| `model` | `TEXT`, bo'sh bo'lishi mumkin | Reja AI bilan tuzilgan bo'lsa ishlatilgan model nomi. Qo'lda yozilgan rejada `NULL`. |
| `created_at` | `TEXT NOT NULL` | Reja ilk yaratilgan UTC vaqt. Qayta tuzilganda o'zgarmaydi. |
| `updated_at` | `TEXT NOT NULL` | Reja oxirgi marta yangilangan UTC vaqt. Ilova har yangilashda bu maydonni o'zgartiradi. |

## `busy_intervals` va `daily_plan_blocks` jadvallari

`busy_intervals` foydalanuvchi kiritgan darsdan tashqari band vaqtlarni saqlaydi. Sana Toshkent mahalliy sanasi, soatlar esa shu sananing mahalliy `HH:MM` qiymatlaridir. Bir band vaqtning tugashi boshlanishidan keyin bo'lishi shart. Qo'shish amali mavjud darslar, reja bloklari va boshqa band vaqtlar bilan kesishuvni rad etadi.

`daily_plan_blocks` har bir tasdiqlangan vazifaning doimiy ID sini, nom nusxasini, boshlanish/tugash vaqtini va davomiyligini saqlaydi. Vazifa keyin o'chirilsa, `task_id` `NULL` bo'ladi, nom nusxasi esa tarixiy reja uchun qoladi. Bir kun uchun bir nechta taklif tasdiqlansa, yangi bloklar avvalgi bloklarni o'chirmasdan qo'shiladi.

```sql
CREATE TABLE IF NOT EXISTS busy_intervals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    busy_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (start_time < end_time)
);

CREATE TABLE IF NOT EXISTS daily_plan_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    daily_plan_id INTEGER NOT NULL REFERENCES daily_plans(id) ON DELETE CASCADE,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    task_title TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 1440),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (start_time < end_time)
);
```

Reja tuzishda `class_schedule`, `busy_intervals` va shu sanada tasdiqlangan `daily_plan_blocks` birgalikda band vaqt hisoblanadi. Vaqt oralig'i ulardan ayiriladi va vazifalar sig'adigan eng erta bo'sh oraliqqa joylashtiriladi. Tasdiqlashda shu hisob qayta bajariladi. `save_daily_plan_with_blocks` yozish tranzaksiyasi ichida dars va band vaqtlarni yana tekshiradi; kesishuv topilsa reja ham, bloklar ham saqlanmaydi.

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

`get_weekly_review_data(end_date, days, owner_id)` Toshkent mahalliy sanalari bo'yicha davrni hisoblaydi. Bajarilgan vazifalarni `completed_at` vaqtini Toshkent vaqtiga o'tkazib tanlaydi; bajarilmagan vazifalar joriy `pending` holatidan olinadi. Kunlik rejalar va qaydlar sana oralig'i bilan olinadi, progress esa barcha vazifalardan qayta hisoblanadi. Mutolaa sahifalari va daqiqalari, sport daqiqalari va kunlari, foydalanuvchi kiritgan charchoq baholari hamda ixtiyoriy ekran vaqti alohida yig'iladi. W08-L07 savdo mashqlarini `trade_journal.created_at`, til mashqlarini `language_tracker.practice_date`, Germaniya Work and Travel bosqichlarini `program_milestones.created_at` va `completed_at`, YHQ javoblarini `yhq_quiz_items.answered_at` bo'yicha jamlaydi. WAT va YHQ yozuvlari `owner_id` bilan egaga ajratiladi. Parametrli SQL ishlatiladi; soha yozuvlari haftalik hisob uchun o'zgartirilmaydi.

`/review` buyrug'i faqat bot egasining shaxsiy chatida ishlaydi. Javoblar va AI natijasi tasdiqlash tugmasi bosilguncha `draft` bo'ladi. Qayta yozish qoralamani yangilaydi; bekor qilish faqat qoralamani o'chiradi. Vazifalar jadvaliga ta'sir qilmaydi.

Haftalik hisobotda savdo faqat demo/backtest soni va R yig'indilari, til mashqlari til va daqiqa bo'yicha, WAT esa Germaniya 2027 bosqichlari soni va holati bo'yicha chiqadi. YHQ bo'yicha faqat urinishlar hamda to'g'ri/xato javoblar soni ko'rsatiladi; savol matni va tanlangan javob AI ga uzatilmaydi. AI ga shaxsiy soha qaydlarining xom satrlari emas, tekshirilgan yig'indilari yuboriladi. Bo'sh soha `qayd yo'q` deb beriladi va boshqa sohalarning hisobiga kirmaydi. Tasdiqlangan tahlil `/review` bilan qayta ochilganda arxivdagi matn o'qiladi; u qayta hisoblanmaydi va tahrir qilinmaydi.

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

## Akademik ma'lumotlar

Universitet jadvali va topshiriq muddatlari birinchi migratsiyada, HEMIS import kalitlari hamda sinxronlash holati ikkinchi migratsiyada, band vaqt va kunlik reja bloklari uchinchi migratsiyada qo'shiladi. To'rtinchi migratsiya imtihon sanasi va 0–100 oralig'idagi o'zlashtirish bahosini hamda `ai_club_notes` jadvalini qo'shadi. Beshinchi migratsiya forum topiklari uchun `telegram_topics` jadvalini yaratadi. Oltinchi migratsiya jadvalni vazifa topiklari, havola va yopilgan holatni saqlash uchun kengaytiradi; mavjud topik ID raqamlari va bog'lanishlari ko'chiriladi. Yettinchi migratsiya bilim tugunlari, ular orasidagi aloqalar, FTS5 qidiruv jadvali va indeksni yangilovchi triggerlarni qo'shadi. Sakkizinchi migratsiya Google Docs qaydlarini, to'qqizinchi migratsiya manbali media qoralamalarini, o'ninchi migratsiya esa `knowledge_nodes` takrorlash maydonlari va `knowledge_reviews` natija jadvalini qo'shadi. O'ninchi migratsiya mavjud bilim tugunlarini ertangi Toshkent sanasiga belgilaydi; mavjud ID raqamlarini o'zgartirmaydi. O'n birinchi migratsiya AI provayder urinishlari uchun `llm_usage_log` va qidiruv indekslarini qo'shadi. Eski imtihon yozuvlaridagi `target_date` qiymati `exam_date` ga ko'chiriladi; avvalgi yozuvlarda o'zlashtirish bahosi noma'lum bo'lgani uchun 0 qilib belgilanadi. `schema_migrations` jadvali qo'llangan versiya raqamini saqlaydi. Migratsiya takroran ishga tushirilsa yangi yozuvlarni ko'paytirmaydi. Eski `tasks` jadvali qayta tuzilmaydi; uning mavjud ID raqamlari saqlanadi. Barcha qo'shish, o'qish, tahrirlash, bajarish va o'chirish amallari `database.py` orqali bajariladi.

### class_schedule

Har bir qator hafta kunida takrorlanadigan bitta darsni ifodalaydi. Hafta kuni ISO usulida saqlanadi: 1 dushanba, 7 yakshanba.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| id | INTEGER PRIMARY KEY AUTOINCREMENT | Darsning o'zgarmas ID raqami. |
| weekday | INTEGER NOT NULL, 1 dan 7 gacha | Dars o'tiladigan hafta kuni. |
| start_time, end_time | TEXT NOT NULL, HH:MM | Dars boshlanishi va tugashi. Tugash vaqti boshlanishdan keyin bo'lishi shart. |
| subject | TEXT NOT NULL | Fan nomi; bo'sh matn qabul qilinmaydi. |
| lesson_type | TEXT NOT NULL | Ma'ruza, amaliyot yoki boshqa dars turi. |
| room | TEXT, NULL bo'lishi mumkin | Xona raqami yoki joyi. |
| valid_from | TEXT NOT NULL, YYYY-MM-DD | Jadval yozuvi amal qila boshlaydigan Toshkent sanasi. |
| valid_until | TEXT, NULL bo'lishi mumkin | Amal qilishning oxirgi sanasi; NULL bo'lsa muddatsiz. |
| source | TEXT NOT NULL | Ma'lumot manbasi; qo'lda kiritilganda manual. |
| created_at | TEXT NOT NULL | Yozuv yaratilgan UTC vaqt. |
| source_key | TEXT, NULL bo'lishi mumkin | Import manbasining o'zgarmas kaliti. Qo'lda kiritilgan darsda NULL. |
| source_record_key | TEXT, NULL bo'lishi mumkin | Shu manbadagi tashqi ID yoki identity maydonlaridan olingan barmoq izi. |

Hafta kuni, vaqt oralig'i, sana oralig'i va majburiy matnlar ilova qatlamida tekshiriladi. get_class_schedule sana ichidagi darslarni boshlanish vaqti, tugash vaqti va ID bo'yicha tartiblab qaytaradi.

### academic_deadlines

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| id | INTEGER PRIMARY KEY AUTOINCREMENT | Muddatning o'zgarmas ID raqami. |
| subject | TEXT NOT NULL | Fan nomi. |
| title | TEXT NOT NULL | Topshiriq yoki nazorat ishi nomi. |
| due_date | TEXT NOT NULL, YYYY-MM-DD | Topshiriqning mahalliy tugash sanasi. |
| due_time | TEXT, NULL yoki HH:MM | Ixtiyoriy tugash vaqti. |
| status | TEXT NOT NULL, pending yoki done | Bajarilish holati. |
| source | TEXT NOT NULL | Kiritilgan ma'lumot manbasi. |
| created_at | TEXT NOT NULL | Yaratilgan UTC vaqt. |
| completed_at | TEXT, NULL bo'lishi mumkin | Bajarilgan vaqt; pending holatida NULL. |
| source_key | TEXT, NULL bo'lishi mumkin | Import manbasining o'zgarmas kaliti. Qo'lda kiritilgan muddatda NULL. |
| source_record_key | TEXT, NULL bo'lishi mumkin | Shu manbadagi tashqi ID yoki identity maydonlaridan olingan barmoq izi. |

Muddat sanasi haqiqiy kalendar sana bo'lishi kerak. Ochiq muddatlar sana va soat bo'yicha tartiblanadi.

### exam_prep_items

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| id | INTEGER PRIMARY KEY AUTOINCREMENT | Tayyorlanish yozuvining o'zgarmas ID raqami. |
| subject | TEXT NOT NULL | Fan nomi. |
| topic | TEXT NOT NULL | Tayyorlanish mavzusi. |
| target_date | TEXT, NULL yoki YYYY-MM-DD | Rejalashtirilgan tayyorlanish sanasi. |
| exam_date | TEXT, NULL yoki YYYY-MM-DD | Imtihon sanasi; yangi buyruqlarda `target_date` bilan bir xil qiymat saqlanadi. |
| mastery_score | INTEGER NOT NULL, 0 dan 100 gacha | Talabaning mavzuni o'zlashtirish bahosi; boshqa maydon tahrirlanganda saqlanib qoladi. |
| planned_minutes | INTEGER NOT NULL, 1 dan 1440 gacha | Ajratiladigan daqiqa. |
| academic_deadline_id | INTEGER, ixtiyoriy tashqi kalit | academic_deadlines.id bilan bog'lanadi; muddat o'chirilsa NULL bo'ladi. |
| status | TEXT NOT NULL, pending yoki done | Tayyorlanish holati. |
| notes | TEXT, NULL bo'lishi mumkin | Qo'shimcha izoh. |
| created_at | TEXT NOT NULL | Yaratilgan UTC vaqt. |
| completed_at | TEXT, NULL bo'lishi mumkin | Bajarilgan vaqt. |

Imtihon sanalari bo'yicha `exam_date, status, id` indeksi mavjud. `mastery_score` Python qatlami va SQLite `CHECK` qoidasi bilan 0–100 oralig'ida tekshiriladi.

### ai_club_notes

AI to'garagida yaratilgan konspekt faqat foydalanuvchi Telegram tugmasi bilan tasdiqlagandan keyin ushbu jadvalga yoziladi. Tasdiqlanmagan qoralama bazaga kiritilmaydi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| id | INTEGER PRIMARY KEY AUTOINCREMENT | Konspektning o'zgarmas ID raqami. |
| topic | TEXT NOT NULL, bo'sh bo'lmaydi | Konspekt mavzusi. |
| content | TEXT NOT NULL, bo'sh bo'lmaydi | Tasdiqlangan konspekt matni. |
| created_at | TEXT NOT NULL | Saqlangan UTC vaqt. |

### `knowledge_nodes`

Tasdiqlangan bilim yozuvlari shu jadvalda saqlanadi. Izoh, fan va manba ham qidiruv indeksiga kiradi. Bir xil tushuncha, fan va manbani takror saqlash SQLite yagona qoidasi bilan rad etiladi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Bilim tugunining o'zgarmas ID raqami. |
| `name` | `TEXT NOT NULL`, 1–200 belgi | Tushuncha nomi. |
| `description` | `TEXT NOT NULL`, 1–8000 belgi | Tasdiqlangan izoh yoki ta'rif. |
| `subject` | `TEXT NOT NULL`, 1–200 belgi | Tushuncha tegishli bo'lgan fan. |
| `source` | `TEXT NOT NULL`, 1–500 belgi | Ma'ruza, kitob yoki boshqa manba nomi. |
| `created_at` | `TEXT NOT NULL` | Tugun yaratilgan UTC vaqt. |
| `updated_at` | `TEXT NOT NULL` | Oxirgi tahrirlangan UTC vaqt. |
| `next_review_date` | `TEXT` | Toshkent sanasida navbatdagi takrorlash kuni. Migratsiya eski tugunlarni ertangi kunga qo'yadi. |
| `review_count` | `INTEGER NOT NULL DEFAULT 0` | Ketma-ket to'g'ri eslangan bosqichlar soni; xato javobda nol bo'ladi. |

Yangi bilim tuguni tasdiqlanib saqlanganda `next_review_date` ertangi Toshkent sanasiga belgilanadi. To'g'ri baho `review_count` ni oshiradi va keyingi oraliqni 3, 7, 21 kun tartibida belgilaydi; uchinchi bosqichdan so'ng 21 kun saqlanadi. Xato baho hisoblagichni nolga tushirib, keyingi sanani ertangi kunga qo'yadi.

### `knowledge_reviews`

Takrorlash tugmasining natijasini va bir martalik ishlov kalitini saqlaydi. `review_id` Telegram tugmasi uchun yaratilgan noyob 32 belgili raqamdir. Bir xil raqam bilan takror so'rov kelganda avvalgi natija qaytariladi va `knowledge_nodes` hisoblagichi o'zgarmaydi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `review_id` | `TEXT PRIMARY KEY`, 32 kichik lotin harfi yoki raqam | Tugma bosilishini dublikatdan himoyalovchi kalit. |
| `node_id` | `INTEGER NOT NULL`, tashqi kalit | Takrorlangan bilim tuguni. Tugun o'chirilsa natijalar ham o'chadi. |
| `answered_correctly` | `INTEGER NOT NULL`, 0 yoki 1 | Egasi javobni to'g'ri yoki xato deb belgilagani. |
| `reviewed_on` | `TEXT NOT NULL`, `YYYY-MM-DD` | Javob berilgan Toshkent sanasi. |
| `review_count_after` | `INTEGER NOT NULL` | Javobdan keyingi bosqich hisoblagichi. |
| `next_review_date` | `TEXT NOT NULL`, `YYYY-MM-DD` | Tranzaksiyadan keyingi navbatdagi sana. |
| `created_at` | `TEXT NOT NULL` | Javob yozuvi yaratilgan UTC vaqt. |

### `knowledge_edges`

Ikki bilim tuguni orasidagi yo'nalishli aloqani saqlaydi. Tugun o'chirilsa unga ulangan aloqalar tashqi kalit orqali birga o'chadi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Aloqaning o'zgarmas ID raqami. |
| `source_node_id` | `INTEGER NOT NULL`, tashqi kalit | Aloqa boshlanadigan tugun. |
| `target_node_id` | `INTEGER NOT NULL`, tashqi kalit | Aloqa yo'naltirilgan tugun. |
| `relation` | `TEXT NOT NULL`, 1–120 belgi | Masalan, `aloqa`, `asos` yoki `davomi`. |
| `created_at` | `TEXT NOT NULL` | Aloqa yaratilgan UTC vaqt. |

Bir tugunni o'zi bilan bog'lash mumkin emas. Bir xil yo'nalish va munosabat takror kiritilsa, mavjud aloqa qaytariladi.

### `knowledge_fts`

SQLite FTS5 virtual jadvali `knowledge_nodes` jadvalidagi nom, izoh, fan va manbani indekslaydi. `knowledge_nodes_ai`, `knowledge_nodes_au` va `knowledge_nodes_ad` triggerlari qo'shish, tahrirlash va o'chirish amallarida indeksni yangilaydi. Tasdiqlanmagan qoralamalar jadvalga kiritilmagani uchun qidiruvda ko'rinmaydi.

| Ustun | Manba |
| --- | --- |
| `rowid` | `knowledge_nodes.id` bilan teng. |
| `name` | Tushuncha nomi. |
| `description` | Tushuncha izohi. |
| `subject` | Fan nomi. |
| `source` | Ma'lumot manbasi. |

### `telegram_topics`

Forum guruhidagi Telegram mavzusini fan, loyiha yoki bitta vazifa bilan bog'laydi. Vazifa topigining xabarlar tarixi Telegram'da qoladi; yopilganda topik o'chirilmaydi, faqat yopilgan holati bazada arxivlanadi. Bog'langan topikdagi matnli xabarga javob `message_thread_id` bilan o'sha topikka yuboriladi. Ushbu bosqichda xabar matni bazaga saqlanmay.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Bog'lanishning o'zgarmas ID raqami. |
| `chat_id` | `INTEGER NOT NULL`, manfiy | Ruxsat etilgan forum superguruhining Telegram ID raqami. |
| `thread_id` | `INTEGER NOT NULL`, musbat | Shu guruh ichidagi topik ID raqami. |
| `task_id` | `INTEGER UNIQUE`, musbat yoki `NULL` | Vazifa topigi bo'lsa, vazifaning o'zgarmas ID raqami. |
| `subject` | `TEXT NOT NULL`, 1–120 belgi | Fan, loyiha yoki vazifa topigi sarlavhasi. |
| `topic_type` | `subject`, `project`, `general` yoki `task` | Bog'langan topik turi. |
| `status` | `active`, `inactive` yoki `closed` | Faol, bog'lanishdan chiqarilgan yoki yopilib arxivlangan holat. |
| `topic_link` | `TEXT`, bo'sh bo'lishi mumkin | Topikka qaytish uchun saqlangan `t.me` havolasi. |
| `created_by` | `INTEGER NOT NULL`, musbat | Bog'lashni bajargan egasining Telegram ID raqami. |
| `created_at` | `TEXT NOT NULL` | Birinchi bog'langan UTC vaqt. |
| `updated_at` | `TEXT NOT NULL` | Oxirgi bog'lash yoki uzish UTC vaqti. |
| `closed_at` | `TEXT`, bo'sh bo'lishi mumkin | Telegram topigi yopilib arxivlangan UTC vaqt. |

`UNIQUE(chat_id, thread_id)` bir guruhdagi har bir topik uchun yagona bog'lanishni, `UNIQUE(task_id)` esa bitta vazifaga bittadan ortiq tarixiy topik biriktirilmasligini ta'minlaydi. `NULL` vazifa ID si fan va loyiha topiklariga ruxsat beradi. Qayta bog'lash shu qatorni yangilaydi; uzish qatorni o'chirmay `inactive` holatiga o'tkazadi. Yopish topikni Telegram'da yopib, qatorni `closed` qiladi; `topic_link` va Telegram'dagi yozishmalar tarixi saqlanadi. Guruh, topik va vazifa ID raqamlari parametrli so'rovlarda uzatiladi.

### Akademik ma'lumotlar qatlami

| Funksiya | Vazifasi |
| --- | --- |
| add_class_schedule, get_class_schedule, get_class_schedule_item | Dars qo'shish, sana bo'yicha tartibli ro'yxat olish va ID bo'yicha o'qish. |
| update_class_schedule, delete_class_schedule | Darsni tahrirlash yoki o'chirish. |
| add_academic_deadline, get_academic_deadlines, get_academic_deadline | Muddat qo'shish va ID yoki filtrlar bilan olish. |
| update_academic_deadline, complete_academic_deadline, delete_academic_deadline | Muddatni tahrirlash, bajarish yoki o'chirish. |
| add_exam_prep_item, get_exam_prep_items | Imtihon sanasi va 0–100 o'zlashtirish bahosi bilan tayyorgarlik yozuvi qo'shish va ro'yxat olish. |
| update_exam_prep_item, complete_exam_prep_item, delete_exam_prep_item | Tayyorlanish yozuvini tahrirlash, bajarish yoki o'chirish; baho boshqa maydon tahrirlanganda saqlanadi. |
| add_ai_club_note, get_ai_club_notes | Foydalanuvchi tasdiqlagan AI to'garagi konspektini saqlash va olish. |
| add_knowledge_node, get_knowledge_node, get_knowledge_nodes | Bilim tugunini qo'shish va olish. |
| update_knowledge_node, delete_knowledge_node | Tugunni tahrirlash yoki aloqalari bilan o'chirish; FTS5 triggerlari indeksni yangilaydi. |
| add_knowledge_edge, get_related_knowledge_nodes | Ikki tugunni bog'lash va bog'langan mavzularni olish. |
| search_knowledge_nodes | Nom, izoh, fan va manba bo'yicha FTS5 qidiruv. |
| get_due_knowledge_nodes, record_knowledge_review | Bugun kelgan ko'pi bilan uch mavzuni olish va javob hamda keyingi sanani bitta tranzaksiyada idempotent saqlash. |
| bind_telegram_topic, get_telegram_topic, get_telegram_topics | Forum topiklarini fan yoki loyiha bilan bog'lash va faol bog'lanishlarni olish. |
| unbind_telegram_topic | Topikni o'chirmasdan nofaol holatga o'tkazish. |
| get_task_telegram_topic, bind_task_telegram_topic | Vazifa topigini topish va bitta topikni vazifaga bog'lash. |
| archive_task_telegram_topic | Yopilgan topik holati va yopilish vaqtini saqlash, havolani qoldirish. |
| import_academic_records | Tekshirilgan dars va topshiriqlarni manba kaliti bilan qo'shish yoki yangilash; natija sonlari va oxirgi sinxron vaqtini bir tranzaksiyada yozish. |
| get_latest_academic_sync | Eng oxirgi muvaffaqiyatli importni va jonli ulanish holatini olish. |

Qiymatlar faqat parametrli SQL so'rovlari orqali uzatiladi. Yozuv amallari tranzaksiya ichida bajariladi. Har bir jadval o'zgarmas ID ishlatadi; ro'yxat tartibi o'zgarsa ham ID o'zgarmaydi. Akademik buyruqlar Telegram'da faqat egasining shaxsiy chatiga ochiq.

### schema_migrations jadvali

Sxema migratsiyasi qo'llangan versiyani bir marta qayd etadi. Har bir versiya uchun yagona qator bor; shu versiyadagi barcha sxema o'zgarishlari va migratsiya qaydi tranzaksiya ichida bajariladi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| version | INTEGER PRIMARY KEY | Migratsiyaning o'zgarmas versiya raqami. |
| name | TEXT NOT NULL | Migratsiya nomi. |
| applied_at | TEXT NOT NULL | Qo'llangan UTC vaqt. |

### academic_sync_state jadvali

Har bir manba keyi uchun oxirgi muvaffaqiyatli import va uning natijalari saqlanadi. Holat qatori akademik yozuvlarni qo'shish yoki yangilash bilan bitta tranzaksiyada yoziladi; import xato bersa, oldingi holat saqlanadi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| source_key | TEXT PRIMARY KEY | OTM eksport manbasining o'zgarmas kaliti. |
| source_name | TEXT NOT NULL | Foydalanuvchiga ko'rsatiladigan manba nomi. |
| source_format | TEXT NOT NULL | Import faylining nomi va versiyasi. |
| live_check_status | TEXT NOT NULL | not_tested, verified yoki failed qiymatlari; namunaviy fayl not_tested bo'ladi. |
| last_success_at | TEXT NOT NULL | Oxirgi muvaffaqiyatli import vaqti UTC da. |
| schedule_added | INTEGER NOT NULL | Importda qo'shilgan darslar soni. |
| schedule_updated | INTEGER NOT NULL | Importda o'zgartirilgan darslar soni. |
| schedule_unchanged | INTEGER NOT NULL | Oldingi qiymatiga teng qolgan darslar soni. |
| deadlines_added | INTEGER NOT NULL | Importda qo'shilgan topshiriqlar soni. |
| deadlines_updated | INTEGER NOT NULL | Importda o'zgartirilgan topshiriqlar soni. |
| deadlines_unchanged | INTEGER NOT NULL | Oldingi qiymatiga teng qolgan topshiriqlar soni. |

Sinxronlangan jadval va muddatlarda source_key hamda source_record_key juftligiga qisman yagona indeks bor. Qo'lda kiritilgan yozuvlarda bu ikki maydon NULL bo'lib qoladi. Dublikatni tekshirish manba ichida bajariladi; tashqi manbalar bir xil identifikator ishlatsa ham o'zaro to'qnashmaydi.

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

Bu xarita mahalliy `data/tasks.json` faylidan SQLite ga bajarilgan ko'chirishda qo'llanilgan qoidalarni ko'rsatadi. Migratsiya natijasi `migration_log` jadvalida qayd etiladi; skript qayta ishga tushsa, vazifalarni takroran qo'shmaydi. `migrate_json_to_sqlite.py` migratsiya kodi versiya nazoratida qoladi, ammo egasining haqiqiy JSON ma'lumoti `.gitignore` bilan chiqariladi.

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

## document_note_entries jadvali va Google Docs qaydlari

Migratsiyaning 8-versiyasi tasdiq bilan bitta tanlangan Google Docs hujjatiga qo'shiladigan matnli va ovozli qaydlarni saqlaydi. Har qayd entry_id orqali o'zgarmas yozuv raqamiga ega. source_chat_id va source_message_id juftligi yagona; Telegram bir xabarni qayta yetkazsa ikkinchi qoralama yaratilmaydi.

| Ustun | Turi va qoida | Vazifasi |
| --- | --- | --- |
| entry_id | TEXT PRIMARY KEY, 32 kichik o'n oltilik belgi | Qayd raqami. Hujjat ichida takroriy yozuvni aniqlashga xizmat qiladi. |
| source_chat_id | INTEGER NOT NULL | Manba xabar kelgan shaxsiy chat ID si. |
| source_message_id | INTEGER NOT NULL, musbat | Qaydning asl Telegram xabar raqami. |
| source_type | TEXT NOT NULL: text yoki voice | Manba xabar matn yoki ovoz bo'lganini bildiradi. |
| source_text | TEXT NOT NULL | Asl matn yoki ovozdan olingan ilk transkripsiya. |
| draft_text | TEXT NOT NULL | Egasi tahrirlagan va tasdiqlashi mumkin bo'lgan matn. |
| unclear_segments_json | TEXT NOT NULL, odatiy qiymat [] | Transkripsiyadagi eshitilishi noaniq bo'laklar ro'yxati. |
| document_id | TEXT, bo'sh bo'lishi mumkin | .env dagi yagona tanlangan Google hujjat ID si. |
| document_url | TEXT, bo'sh bo'lishi mumkin | Yozuv tasdiqlangach qaytariladigan hujjat havolasi. |
| status | TEXT NOT NULL: draft, saving, saved, cancelled | Tasdiq va Google Docs yozuvi holati. |
| created_at, updated_at | TEXT NOT NULL, UTC | Qoralama yaratilgan va oxirgi o'zgargan vaqt. |
| saved_at | TEXT, bo'sh bo'lishi mumkin | Google Docs yozuvi tasdiqlangan vaqt. |

Matn va ovoz qoralamalari faqat egasining shaxsiy chatida qabul qilinadi. Ovozli xabar 2 daqiqadan va 10 megabaytdan oshmasligi kerak. Ovoz baytlari vaqtincha xotirada qayta ishlanadi; ilova audio faylini diskka yozmaydi. Transkripsiya xizmati Gemini API bo'lgani uchun ovoz baytlari transkripsiya so'rovida Google ga yuboriladi. Egasi tahrirlash, saqlash yoki bekor qilishni tanlaydi. Bekor qilish jadvaldagi holatni belgilaydi va Google hujjatiga so'rov yubormaydi.

Tasdiqlangan matn Google Docs API ning documents.batchUpdate amali bilan mavjud hujjat tanasining oxiriga qo'shiladi. Har yozuvda sana, Toshkent vaqt mintaqasi, manba xabar ID si va o'zgarmas qayd raqami ko'rinadi. Eski matn o'chirilmaydi. Takror tasdiqlanganda avval saved holati tekshiriladi. Ulanish javobi noaniq bo'lsa, qayd holati saving bo'lib qoladi; keyingi urinish oldidan hujjat o'qilib, aynan shu yozuv raqami qidiriladi. Raqam bor bo'lsa, qayta yozish o'rniga baza saved deb yangilanadi. Hujjatni o'qib bo'lmasa, qayta yozish xavfsizligi tasdiqlanmaydi va avtomatik qayta urinish qilinmaydi.

Google OAuth mijoz fayli credentials.json, token fayli .secrets/google_docs_token.json nomida mahalliy turadi va .gitignore da berkitiladi. Token, OAuth mijoz siri, qayd matni yoki ovoz mazmuni jurnalga yozilmaydi. document_note_entries bazaga kiritilgan qayd qoralamasi va holatini saqlaydi; tasdiqlanmagan va bekor qilingan yozuvlar Google hujjatiga tushmaydi. Baza kunlik zaxiralash tartibiga kiradi.

## channels_registry jadvali

Migratsiya 12 Blueprintdagi `SRC-01` dan `SRC-18` gacha bo'lgan 18 ta Telegram manba yozuvini `channels_registry` jadvaliga qo'shadi. Seed qayta bajarilganda mavjud qatorni o'zgartirmaydi. `upsert_channel_registry` takror importni `source_code` orqali bir qatorga jamlaydi va mavjud kanal havolasini bo'sh qiymat bilan tasodifan o'chirmaydi.

| Ustun | Vazifasi |
| --- | --- |
| `source_code` | `SRC-01`–`SRC-18` barqaror birlamchi kaliti. |
| `name`, `area` | Blueprintdagi kanal nomi va yo'nalishi. |
| `monitoring_mode` | Blueprintdagi rejalashtirilgan `COURSE_INGEST`, `MONITOR_NEWS` yoki `CONDITIONAL_COURSE` turi. Bu amalda kuzatuv yoqilganini anglatmaydi. |
| `goal_rule` | Blueprintdagi bog'langan maqsad va agent harakat qoidasi. |
| `original_url`, `url_status` | Asl kanal havolasi va uning `unresolved` yoki `provided` holati. URL noma'lum bo'lsa `NULL` va `unresolved` saqlanadi. |
| `status` | Amaliy holat. W07-L02 da barcha qatorlar `catalog_only`; kanal postlarini olish yoki kuzatish mexanizmi mavjud emas. |
| `platform_permission_status`, `platform_permission_source` | Platforma shartining holati va manbasi. Seed ruxsatni tasdiqlamaydi; boshlang'ich holat `unknown`. |
| `content_permission_status`, `content_permission_source` | Kontent egasining alohida ruxsati va dalil manbasi. Boshlang'ich holat `unknown`. |
| `acquisition_method` | Ruxsatli material qo'lda kiritilsa, uning qanday yo'l bilan olinganini qayd etadi. |
| `verified_on` | Blueprint nomi, yo'nalishi va rejimi qachon tekshirilgan sana; URL yoki kontent ruxsati tekshirilganini bildirmaydi. |
| `created_at`, `updated_at` | Qator yaratilgan va tavsifiy maydonlar oxirgi marta yangilangan UTC vaqti. |

Platforma shartlari va kontent egasi ruxsati alohida tekshiriladi. Faqat katalog holatidagi manbadan post olinmaydi. Telegram foydalanuvchi kontentini ommaviy yig'ish yoki AI ga indekslash bu versiyada amalga oshirilmagan. Rasmiy shartlar: [Telegram kontent litsenziyasi](https://telegram.org/tos/content-licensing).

## digest_sources va digest_items jadvallari

`digest_sources` faqat `official_page`, `official_feed` yoki `owner_file` manba turlarini qabul qiladi. Platforma sharti `reviewed_and_allowed` yoki mahalliy fayl uchun `not_applicable` bo'lishi kerak. Kontent ruxsati `approved` bo'lmaguncha import rad etiladi. Egasining Telegram shaxsiy chatidagi `/digest_import ruxsat` buyrug'i importdan oldingi alohida tasdiq hisoblanadi; JSON ichidagi matn o'zi tasdiq o'rnini bosa olmaydi.

`source_key` manbani, `(source_key, external_id)` esa e'lonni yagona belgilaydi. `digest_items` sarlavha, asl havola, grant/reklama/yangilik turi, e'lon sanasi, ixtiyoriy muddat, ahamiyat sababi va qisqa mazmunni saqlaydi. Yo'q sana yoki muddat SQLite da `NULL`, Telegram dayjestida `ko‘rsatilmagan` ko'rinishida bo'ladi.

Import JSON to'liq tekshirilgandan keyin manba va e'lonlar bitta `with conn:` tranzaksiyasida yoziladi. Barcha qatorlar muvaffaqiyatli kiritilgandan keyingina `last_success_cursor` va `last_success_at` yangilanadi. Xato bo'lsa yozuvlar va cursor birga rollback bo'ladi. Fayl cursor bermasa `sha256:<hex>` qiymati ishlatiladi. Aynan bir e'lon ID si ikkinchi marta kelsa yangi qator ochilmaydi; o'zgarmagan qator `unchanged`, o'zgargan qator yangilangan deb sanaladi.

`source_digest.py` faylni xotirada o'qiydi, tashqi sahifaga ulanmaydi va `ai_router` ni import qilmaydi. Shuning uchun ruxsatsiz material AI ga yuborilmaydi; ushbu dayjest oqimida ruxsatli material ham avtomatik AI tahliliga berilmaydi. Telegram domenidagi havolalar rad qilinadi. Bu darvoza ruxsat dalillarini mustaqil tekshirish o'rnini bosmaydi; egasi faqat haqiqatan foydalanish huquqi bor materialni tasdiqlashi kerak.

## Kurs mundarijasi jadvallari

Migratsiya 13 `course_lessons`, `course_material_files`, `course_ingest_drafts` va `course_knowledge_links` jadvallarini yaratadi. `/ingest_channel SRC-16` faqat `data/course_vault/manifest.json` dagi mahalliy fayl yozuvlarini ko'radi. U Telegram kanaliga ulanmaydi, fayl matnini ajratmaydi va AI provayderiga so'rov yubormaydi.

| Jadval | Saqlanadigan ma'lumot |
| --- | --- |
| `course_lessons` | SRC kodi, barqaror dars kaliti, kurs, modul, tartib raqami, sarlavha, egasi bergan qisqa izoh va manifestda faol holat. Kurs/modul/dars raqami takror qator bo'lmaydi. |
| `course_material_files` | Material ID si, dars kaliti, material turi, `data/course_vault/` ichidagi nisbiy yo'l, asl manba, fayl hajmi va o'zgargan vaqt belgisi, ruxsat holati, ruxsat dalili, olish usuli va importni tasdiqlagan ega. |
| `course_ingest_drafts` | SRC kodi, kurs, ruxsatli darslar ro'yxatining qoralamasi, katalogda qolgan fayllar soni, holat va yaratgan/tasdiqlagan egasi. |
| `course_knowledge_links` | Tasdiqlangan kurs darsi, `knowledge_nodes` tuguni, SRC kodi va tasdiqlash qoralamasi orasidagi yagona bog'lanish. |

Manifestdan kelgan har bir mahalliy yo'l `data/course_vault/` ichida qolishi va fayl haqiqatan mavjud bo'lishi tekshiriladi. Faylning faqat hajmi va o'zgargan vaqti olinadi; fayl mazmuni o'qilmaydi. `permission_status` `unknown` yoki `denied` bo'lsa, fayl katalogda qoladi va qoralamaga hamda Brain ga kiritilmaydi. `approved` uchun ruxsat manbasi, olish usuli va egasining import amali talab qilinadi.

Qoralama tasdiqlanishidan oldin mahalliy fayllar qayta tekshiriladi. Ruxsat, manifest yoki fayl belgisi o'zgargan bo'lsa, eski qoralama rad qilinib yangisini tayyorlash so'raladi. Tasdiqlash `knowledge_nodes` yozuvlari va `course_knowledge_links` bog'lanishlarini bitta tranzaksiyada yaratadi yoki yangilaydi. Barqaror dars kaliti qayta import qilinganda dublikat tugun ochilmaydi. `ai_brain.search_knowledge` natijaga faqat ruxsati tasdiqlangan dars fayllarining asl manbasi va mahalliy yo'lini qo'shadi.

`data/course_vault/` `.gitignore` ichida berkitilgan. `docs/samples/course_materials.example.json` faqat tuzilma namunasi; unda haqiqiy fayl yoki tasdiqlangan ruxsat yo'q. Ega haqiqiy fayl yo'llari va ruxsat dalillarini kiritgandan keyingina `/ingest_channel` qoralama chiqaradi.

## tools_registry va tool_action_requests jadvallari

Migratsiya 14 vosita nomi, soha, manba HTTPS havolasi, versiya va platformani `tools_registry` da saqlaydi. O'rnatish holati, Windows sinovi va LifeOS bilan aloqa alohida ustunlar to'plamida yuritiladi. Har bir holatga oxirgi tekshiruv vaqti, dalil matni hamda tekshirgan egasining ID raqami saqlanadi. Dastlabki holatlar tekshirilmagan bo'ladi. Vosita versiyasi yoki platformasi o'zgarsa, avvalgi tekshiruv dalillari tozalanadi va qayta tekshirish talab qilinadi.

| Ustunlar | Vazifasi |
| --- | --- |
| `domain`, `tool_name`, `source_url`, `version`, `platform` | Vositaning sohasi va o'zgarmas tavsiflari. Havola faqat HTTPS bo'lishi, maxfiy parametr yoki fragment saqlamasligi tekshiriladi. |
| `installed_status`, `installed_checked_at`, `installed_evidence`, `installed_checked_by` | Vosita o'rnatilganmi, qachon va kim dalil bilan tekshirganini ko'rsatadi. |
| `windows_test_status`, `windows_tested_at`, `windows_test_evidence`, `windows_tested_by` | Windows muhitida o'tgan yoki o'tmagan sinov dalili va sanasini saqlaydi. |
| `lifeos_connection_status`, `lifeos_connection_checked_at`, `lifeos_connection_evidence`, `lifeos_connection_checked_by` | LifeOS orqali amalda ishlatilgan ulanishni alohida isbotlaydi. O'rnatilgan yoki Windows'da sinovdan o'tgan bo'lishi o'z-o'zidan ulanish hisoblanmaydi. |
| `created_by`, `updated_by`, `created_at`, `updated_at` | Reestr yozuvini kim va qachon kiritgani yoki yangilaganini qayd qiladi. |

`tool_action_requests` jadvali tashqi vositani o'rnatish yoki ishga tushirish so'rovi uchun manba havolasi, kutilayotgan o'zgarish, egasi va qaror vaqtini saqlaydi. Bitta vosita uchun bir vaqtda faqat bitta kutilayotgan so'rov bo'lishi mumkin. `/tool_request` egasiga manba va kutilayotgan o'zgarishni ko'rsatib, alohida tasdiq tugmalarini chiqaradi. Tasdiq faqat qarorni reestrga yozadi; katalogda tashqi dastur, buyruq yoki tarmoq so'rovi ishga tushmaydi.

Holat ustunlaridagi ichki qiymatlar: `installed_status` uchun `unknown`, `installed`, `not_installed`; `windows_test_status` uchun `not_tested`, `passed`, `failed`; `lifeos_connection_status` uchun `not_connected`, `connected`, `failed`. Bot ularni foydalanuvchiga o'zbekcha ko'rsatadi. `tool_action_requests.status` faqat `pending`, `approved` yoki `rejected` bo'ladi.

`/tools` va holatni boshqarish buyruqlari faqat egasining shaxsiy chatida ishlaydi. Reestrni ko'rish ma'lumotlar bazasidan faqat `SELECT` orqali o'qiydi; vositalarni import qilish, o'rnatish yoki ishga tushirish funksiyasi emas.

## `trade_journal` jadvali

O'n beshinchi migratsiya faqat o'quv maqsadidagi demo va tarixiy backtest mashqlarini `trade_journal` jadvalida saqlaydi. Jadvalda `live` yoki real pul bilan savdo turi yo'q; `mode` faqat `demo` yoki `backtest` qiymatini qabul qiladi. Buyruqlar ommaviy bot rejimida ham faqat egasining shaxsiy chatida ishlaydi.

| Ustun | Vazifasi |
| --- | --- |
| `id` | Mashqning doimiy identifikatori. |
| `mode` | Mashq `demo` yoki `backtest` bo'lganini belgilaydi. |
| `instrument`, `session`, `method` | O'quv mashqidagi instrument nomi, bozor sessiyasi va tahlil usulini qayd etadi. |
| `entry_reason` | Egasi mashqdagi kirish sababini yozadi; AI izohiga yuborilmaydi. |
| `planned_risk_pct` | Mashq uchun oldindan belgilangan risk foizi; bu real buyurtma yoki hisob amali emas. Qiymat 0 dan katta va 100 dan oshmaydi. |
| `planned_rr` | Rejalangan foyda va risk nisbati; 0 dan katta va 100 dan oshmaydi. |
| `result_r` | Mashqning R birlikdagi natijasi. Musbat qiymat yutuq, manfiy qiymat zarar, nol esa teng natija hisoblanadi. |
| `discipline` | Egasi intizom qoidalariga amal qilganini rost/yolg'on sifatida belgilaydi. |
| `risk_rules_followed` | Risk qoidalariga rioya qilinganini rost/yolg'on sifatida belgilaydi. Eski yozuvda `NULL` bo'lsa, mezon ma'lumotsiz hisoblanadi. |
| `mistake_tags_json` | Egasi ixtiyoriy kiritgan, ko'pi bilan o'nta xato belgisi. |
| `created_at` | Qayd yaratilgan UTC vaqti. |

`/trade_log` yangi shaklda o'n bir maydonni `|` belgisi bilan qabul qiladi; eski o'nta maydonli shakl ham ishlaydi. Eski shaklda `risk_rules_followed` noma'lum qoladi. Rejalangan risk foizi va rejalangan foyda-risk nisbati shart; natija R musbat, manfiy yoki nol bo'lishi mumkin. `/trade_stats`, `/trade_stats demo` va `/trade_stats backtest` mos jurnallarni Python'da ID tartibida hisoblaydi. Yutuqlar ulushida faqat `result_r > 0` yutuq sanaladi; nol natija maxrajdagi umumiy yozuvlar soniga kiradi, ammo zarar ketma-ketligini uzadi. Foyda omili foydali R yig'indisini zararli R modullari yig'indisiga bo'lish orqali hisoblanadi. Zarar bo'lmasa bo'luvchi nol bo'lgani sababli ko'rsatkich hisoblanmaydi va sababi chiqariladi. Bo'sh jurnalda statistik ko'rsatkichlar hisoblanmaydi.

Ixtiyoriy `/trade_stats [demo|backtest|all] izoh` Gemini orqali qisqa kuzatuv oladi. AI ga faqat agregat ko'rsatkichlar, ularning hisoblanmaslik sabablari va eng ko'p uchragan 30 tagacha egasi belgilagan xato yorlig'i yuboriladi. Instrument, kirish sababi, sessiya va alohida yozuvlar yuborilmaydi. Router so'rovni `sensitive` deb belgilaydi, shuning uchun ikkilamchi provayderga o'tkazmaydi. Javobda raqam, kirish-chiqish tavsiyasi, narx nishoni, savdo signali, xarid yoki sotuv qarori yoxud real pul bilan savdo ko'rsatmasi bo'lmaydi.

## `live_check_settings` va `live_check_reports` jadvallari

O'n oltinchi migratsiya `trade_journal.risk_rules_followed` nullable ustunini, tasdiqlanadigan mezon sozlamalarini va o'quv hisobotlari arxivini qo'shadi. Eski qaydlarda risk qoidasi alohida belgilanmagani uchun `NULL` saqlanadi; baholash bunday yozuvlarni bajarildi deb taxmin qilmaydi.

`live_check_settings` egasi bergan strategiya hujjati manbasini, eng kam backtest sonini, demo davri va foyda omili chegaralarini, risk qoidasi rioya foizi, intizom foizi hamda kuzatuv oynasi kunlarini `config_json` da saqlaydi. Har bir yangi qoralama uchun 32 belgili ID, yaratuvchi ega, `draft`/`confirmed`/`cancelled` holati va tasdiq vaqti qayd etiladi. Faqat shu qoralamani yaratgan ega tasdiqlay oladi. `-` bilan qoldirilgan chegara `NULL` bo'ladi va hisobotda `not_configured` holatini oladi.

`live_check_reports` tasdiqlangan sozlama ID sini, hisobot tuzilgan paytdagi mezon nusxasini, besh mezonning kuzatilgan qiymati/manbasi/holatini va yaratuvchi egani saqlaydi. Hisobotda beshta holat quyidagicha: `met`, `below_threshold`, `insufficient_data`, `not_configured`. Hisobot faqat ta'lim va tahlil natijasidir; u brokerga ulanmaydi, buyurtma yubormaydi va savdoga ruxsat bermaydi.

`live_check.hisobla_live_check` yozuv vaqtlarini Asia/Tashkent mahalliy sanasiga o'tkazib, tasdiqlangan kuzatuv oynasidagi ma'lumotni baholaydi. Demo foyda omilining zarar yig'indisi nol bo'lsa, ko'rsatkich aniqlanmagan bo'ladi. Risk qoidasi belgisi bo'lmagan yozuvlar foizni to'liq hisoblashga to'sqinlik qiladi; intizom foizi `discipline` belgilaridan olinadi. Har bir hisobot mezon bo'yicha chegarani, kuzatilgan qiymatni, `trade_journal` ID larini va holat izohini qaytaradi.

## `language_tracker` va `vocab_cards` jadvallari

O'n yettinchi migratsiya til mashg'ulotlari hamda lug'at kartalarini qo'shadi. `language_tracker.language` faqat `en`, `de` yoki `ru` bo'ladi. `activity_type` odatiy mashg'ulotni, AI bergan IELTS mashq bahosini yoki rasmiy IELTS natijasini ajratadi. Mashg'ulotda sana, ko'nikma, daqiqa va ixtiyoriy izoh saqlanadi. IELTS natijalarida 0 dan 9 gacha bo'lgan yarim bandli qiymatlar ishlatiladi; rasmiy yozuv umumiy, tinglash, o'qish, yozish va gapirish natijalarini hamda manba qaydini tutadi. AI mashq bahosi va rasmiy natija alohida qatorlarda turadi. 7,0+ maqsadi faqat eng so'nggi rasmiy IELTS umumiy bandiga qarab ko'rsatiladi.

`vocab_cards` til, so'z, normallashtirilgan so'z kaliti, ma'no, maqola nomi, HTTPS havola, egasi qayd etgan ruxsat asosi, keyingi takrorlash sanasi va takrorlash hisobini saqlaydi. Til, maqola manbasi va normallashtirilgan so'z uchun yagona kalit bir xil maqolani takror import qilishda dublikatni to'xtatadi. Bir maqola importi aynan beshta noyob so'zdan iborat bo'lishi shart; yozuvlar bitta tranzaksiyada kiritiladi. Birinchi takrorlash sanasi Asia/Tashkent bo'yicha ertangi kun qilib belgilanadi.

`record_language_practice`, `record_ielts_ai_practice` va `record_official_ielts_result` funksiyalari tegishli turdagi qaydni kiritadi. `get_language_tracker_entries` va `get_vocab_cards` faqat so'ralgan tilni qaytaradi. Telegramdagi `/lang` buyruqlari egasining shaxsiy chatida ishlaydi. Maqola havolasi tarmoqdan olinmaydi; ruxsat asosi egasi tomonidan kiritiladi va bu alohida mustaqil litsenziya tekshiruvi emas.

## `program_milestones` va `wat_employer_letter_drafts` jadvallari

19-migratsiya dastur nomi va yili, davlat kodi, uch bosqichdan biri, tekshiriladigan talab, rasmiy manba nomi va HTTPS havolasi, manba tekshiruv sanasi, muddat, keyingi amal hamda ixtiyoriy Visalab izohini saqlaydi. Bir dastur, yil, bosqich va normallashtirilgan talab uchun yagona kalit dublikat yozuvni to'xtatadi.

`verification_status` boshlang'ich `needs_check` holatidan egasining manbani tekshirgani qayd etilgan `owner_checked` holatiga o'tadi. Ikkinchi holat tashqi sahifani avtomatik tekshirganini anglatmaydi. Manba nomi, HTTPS havola va tekshiruv sanasi bo'lmasa yozuvni shu holatga o'tkazib bo'lmaydi. Tekshirilmagan bosqichni tugallash ham taqiqlangan. `task_status` bosqichning `open` yoki `done` holatini saqlaydi.

`/wat` faqat `DE`, 2027 va `Germaniya Work and Travel` yozuvlarini bosqich tartibida ko'radi. Shuning uchun boshqa davlat yoki yil ma'lumoti bu javobga qo'shilmaydi. Visalab izohi rasmiy talabdan alohida nomlanadi. `wat_employer_letter_drafts` qabul qiluvchi, mavzu, matn va `draft` holatini tegishli bosqichga bog'laydi. Bot xatni yuborish amalini bajarmaydi.

## `logistics_modules`, `logistics_vocab_links` va YHQ savol banki

20-migratsiya `logistics_modules` jadvalida SRC-13 kursining modul nomi, normallashtirilgan kaliti, tugash sanasi, manba qaydi, holati va egasini saqlaydi. Kurs bo'yicha aynan ikki modul rejasi bor; takror nom yangi yozuv yaratmaydi. Progress bajarilgan modul sonini 2 ga nisbatan ko'rsatadi. `logistics_vocab_links` modulni W08-L03 `vocab_cards` jadvalidagi mavjud inglizcha yoki nemischa kartalarga bog'laydi. Bog'lanish jufti yagona; karta o'chirilsa bog'lanish ham o'chadi.

`yhq_questions` savol, uchta javob varianti, to'g'ri javob, izoh, YHQ bandi, rasmiy manba va tekshirilgan sanani saqlaydi. Faqat `verified` holatidagi savollar sinovga tushadi. Dastlabki o'nta savol O'zbekiston Respublikasi Vazirlar Mahkamasining 2022-yil 12-apreldagi 172-son qarori va unda tasdiqlangan Yo'l harakati qoidalarining amaldagi jamlanma matniga tayangan; LexUZ sahifasi 2026-12-14 kuni ko'rib chiqilgan: `https://lex.uz/uz/docs/-5953883`. Savollar o'quv namunalaridir, rasmiy imtihon banki emas.

`yhq_quiz_attempts` foydalanuvchi sinovini, savollar sonini, yig'ilgan ballni va holatni saqlaydi. `yhq_quiz_items` urinishdagi savol tartibini va javobni saqlaydi. Javob bir marta yoziladi; `attempt_id` va tartib raqami jufti bo'yicha takror bosish ballni o'zgartirmaydi. Sinov ko'pi bilan o'nta savol beradi. YHQ buyrug'i va tugmalari faqat egasining shaxsiy chatida ishlaydi.

## `reading_log` va `wellness_log` jadvallari

21-migratsiya W08-L06 mutolaa va salomatlik qaydlarini qo'shadi. Ikkala jadval faqat egasining shaxsiy Telegram chatidagi buyruqlardan yoziladi.

| Jadval va ustun | Vazifasi |
| --- | --- |
| `reading_log.id` | Mutolaa qaydining doimiy ID raqami. |
| `reading_log.book_title` | Kitob yoki o'qilgan material nomi. Bo'sh bo'lmaydi va 250 belgidan oshmaydi. |
| `reading_log.unit`, `reading_log.amount` | `pages` sahifani yoki `minutes` daqiqani bildiradi; miqdor 1–10000 oralig'idagi butun son. Birliklar alohida yig'iladi. |
| `reading_log.read_date` | Asia/Tashkent bo'yicha mutolaa sanasi, `YYYY-MM-DD`. |
| `reading_log.created_by`, `reading_log.created_at` | Qayd egasining ID raqami va UTC yaratilish vaqti. |
| `wellness_log.log_date` | Kunlik salomatlik qaydining yagona sanasi. Bir kunda bitta yozuv bo'ladi. |
| `wellness_log.sport_minutes` | Sport davomiyligi, 0–1440 daqiqa. Haftalik hisobotda mutolaadan alohida jamlanadi. |
| `wellness_log.fatigue_rating` | Foydalanuvchi kiritgan charchoq bahosi, 1–5. 4 yoki 5 ixtiyoriy sayr taklifini ko'rsatadi; bu tibbiy baho emas. |
| `wellness_log.screen_minutes` | Ixtiyoriy ekran vaqti, 0–1440 daqiqa yoki `NULL`. Kiritilmagan qiymat nolga aylantirilmaydi. Haftalik yig'indi faqat kiritilgan kunlarni qo'shadi; hech biri kiritilmagan bo'lsa natija `NULL`. |
| `wellness_log.walk_suggestion_status`, `wellness_log.walk_task_id` | Sayr taklifi javobi (`none`, `accepted`, `rejected`) va qabul qilinganda yaratilgan vazifa ID si. Qaror qaydda saqlanadi; rad etish vazifa yaratmaydi. |
| `wellness_log.created_by`, `created_at`, `updated_at` | Qayd egasi va vaqt tamg'alari. |

`record_reading_entry` qaydni qo'shadi; `get_reading_logs` sana bo'yicha ro'yxatlaydi. `record_wellness_log` bir kunda bitta yozuvni yaratadi yoki yangilaydi. Yangi so'rovda ekran vaqti `None` bo'lsa, oldin aniq kiritilgan qiymat saqlanadi. `respond_to_walk_suggestion` egasining qabul yoki rad qarorini bitta tranzaksiyada qayd etadi; takror bosish ikkinchi qaror yoki vazifa yaratmaydi. `/mutolaa`, `/salomatlik`, `/note` va `/review` shaxsiy chatdagi egaga xos buyruqlardir; `/read` va `/sport` qisqa nomlari ham ishlaydi. Haftalik mutolaa va sport yig'indilari AI tahliliga fakt sifatida uzatiladi; kitob nomlari, kunlik salomatlik qatorlari, charchoq baholari va ekran vaqti AI so'roviga qo'shilmaydi. `NULL` ekran vaqti egasiga `kiritilmagan` deb ko'rsatiladi.

## `content_queue` jadvali

22-migratsiya W09-L01 kontent navbati va egasi tasdig'i uchun `content_queue` jadvalini yaratadi. 23-migratsiya Hisobot manbasini va nashr urinishlarini qayd etish maydonlarini qo'shadi. 24-migratsiya Dominant FX postining kanal turini biriktiradi. Jadval quyidagi maydonlarni saqlaydi:

| Ustun | Vazifasi |
| --- | --- |
| `id`, `created_by` | Qoralamaning doimiy raqami va uni boshqaradigan egasi. |
| `brand`, `platform`, `destination` | `Hisobot`, `Dominant FX`, `Bayzak0f` yoki `Fiscaluxe` brendi, platforma turi va aniq kanal yoki manzil. |
| `public_fields_json`, `content` | Ommaga chiqarishga ruxsat etilgan maydonlar nusxasi va ulardan tuzilgan yakuniy matn. |
| `content_sha256`, `version` | Matn izi va tahrir ortidan oshadigan qoralama versiyasi. |
| `scheduled_at` | Vaqt mintaqasi aniq ko'rsatilgan, UTC ga o'tkazilgan nashr reja vaqti. |
| `status` | `draft`, `pending_approval`, `approved`, `rejected`, `published` yoki `cancelled` holati. |
| `confirmation_token`, `approval_fingerprint` | Bir martalik tasdiqni ayni ID, versiya, matn, manzil va reja vaqtiga bog'laydi. |
| `approved_version`, `approved_content_sha256`, `approved_destination`, `approved_scheduled_at` | Tasdiqlangan paytdagi matn, manzil va vaqt nusxasi. |
| `external_message_id` | Telegram muvaffaqiyatli yuborganda qaytargan xabar ID si. |
| `source_type`, `source_reference`, `source_key` | Qoralama turi, manba yozuvi va takror qoralamani to'xtatuvchi barqaror kalit. Kunlik yoki haftalik hisobot manbasi bilan biriktiriladi. |
| `channel_type` | Dominant FX demo postida `open` yoki `vip` kanal turini saqlaydi; boshqa brendlar uchun `NULL`. Kanal turi tasdiq barmoq izi tarkibiga kiradi. |

Ommaga chiqariladigan maydonlarning ruxsat ro'yxati `title`, `body`, `hashtags` va HTTPS ko'rinishidagi `source_urls` dan iborat. Qoralama yaratishda boshqa kalitlar, shu jumladan maxfiy sinov maydoni, saqlash va ko'rsatishdan oldin tashlab yuboriladi. Foydalanuvchining xom qaydlari, AI so'rov konteksti, API kalitlari va ichki izohlar nashr matniga qo'shilmaydi. Yig'ilgan matn 3000 belgidan oshmasligi kerak.

Brend, platforma, manzil, matn va vaqt bir xil bo'lgan faol yozuv ikkinchi marta qo'shilmaydi. Kunlik hisobot uchun bitta Toshkent sanasi, haftalik post uchun bitta tasdiqlangan tahlil ID si manba kalitidir. `rejected` yoki `cancelled` yozuv keyinchalik yangi qoralama yaratishga xalaqit bermaydi. Har bir tahrir `version` ni oshiradi, tasdiq tokenini o'chiradi va holatni `draft` ga qaytaradi. Telegram tugmasi faqat egasining shaxsiy chatida ishlaydi. Hisobot qoralamasidagi `Tahrirlash` tugmasi eski tasdiqni darhol bekor qiladi; `Bekor qilish` uni nashrga yaroqsiz qiladi. Eski tugma versiya yoki token mos kelmasa rad etiladi. Tasdiqlashda matn xeshi, manzil, vaqt va tasdiqlangan versiya qayta tekshiriladi. W09-L02 adapteri faqat `HISOBOT_TEST_CHANNEL_ID` bilan sozlangan Telegram kanaliga kunlik yoki haftalik Hisobot qoralamasini yuboradi.

## `content_publication_attempts` jadvali

Har bir `content_queue` yozuvi uchun ko'pi bilan bitta Telegram nashr urinishini atomar egallaydi. `sending`, `sent` va `failed` holatlari qayd etiladi. Telegram `message_id` qaytarganda u urinishga va `content_queue.external_message_id` ga tranzaksiya bilan yozilib, navbat `published` bo'ladi. Tarmoq javobi noaniq qolsa takroriy yuborish to'xtatiladi; bot qoralamani yana yubormaydi. Bunday holatni egasi sinov kanalida qo'lda tekshiradi.

`get_daily_completed_task_count(local_date)` faqat Toshkent mahalliy sanasiga tushgan `completed_at` yozuvlarini sanaydi. `get_latest_confirmed_weekly_review()` faqat `confirmed` holatdagi oxirgi haftalik tahlilni qaytaradi. Kunlik va haftalik nashr qoralamalari manba kaliti orqali idempotent yaratiladi; haftalik post javoblar JSON ini yoki `daily_notes` xom matnini o'qimaydi.

Dominant FX uchun 24-migratsiyadagi `channel_type` faqat `open` yoki `vip` bo'ladi va faqat manbali, qo'lda kiritilgan Dominant FX qoralamasida ruxsat etiladi. `DOMINANT_FX_OPEN_TEST_CHANNEL_ID` va `DOMINANT_FX_VIP_TEST_CHANNEL_ID` alohida `.env` sozlamalari bo'lib, ikkalasi ham mavjud va qiymatlari turlicha bo'lmasa qoralama tasdiqlanmaydi. Yuborishda qayta tekshiruv `destination` ni tegishli sozlamaga tenglashtiradi. Umumiy `/post_edit` Dominant FX qoralamasidagi manba, vaqt, bozor vositasi, tahlil turi, kanal sarlavhasi va demo xavfsizlik izohini o'zgartira olmaydi; faqat kuzatuv va o'quv izohi tahrirlanadi. Tahrirdan so'ng oldingi tasdiq bekor bo'ladi.

AI tahrir so'rovi `sensitive` sifatida yuboriladi; ikkilamchi provayderga o'tish roziligi berilmaydi. AI ga faqat bozor vositasi, tahlil turi, muallif kuzatuvi va o'quv izohi beriladi. Ixtiyoriy narx va yo'nalish AI promptiga kirmaydi; berilmagan qiymat qoralamada umuman chiqarilmaydi. Javob JSON sxemasi, kirill harflari va muallif kiritmagan raqamlar bo'yicha tekshiriladi. Postda demo/o'quv cheklovi ko'rsatiladi, real savdo qarori yoki tavsiyasi berilmaydi.

## `vip_subscribers` jadvali

24-migratsiya VIP obuna muddatlarini faqat egaga ko'rinadigan alohida jadvalda saqlaydi.

| Ustun | Vazifasi |
| --- | --- |
| `id` | Obuna yozuvining doimiy identifikatori. |
| `owner_id` | Telegram egasining raqami; o'qish va tahrirlash so'rovlari shu egaga cheklanadi. |
| `subscriber_label`, `subscriber_key` | Egasi tanlagan qisqa maxfiy belgi va takrorni to'xtatadigan normallashtirilgan kalit. Aloqa ma'lumotlari talab qilinmaydi. |
| `expires_on` | Obunaning mahalliy sana bo'yicha tugash kuni. |
| `status` | `active`, `paused`, `cancelled` yoki `expired`. Tugash sanasi o'tgan faol yozuv o'qilganda `expired` holatiga o'tadi. |
| `created_at`, `updated_at` | Yozuv yaratilgan va oxirgi yangilangan UTC vaqti. |

`add_vip_subscriber` bir egada bir xil belgi va tugash sanasini takror qo'shmaydi. `update_vip_subscriber`, `get_vip_subscribers` va `get_expiring_vip_subscribers` egani har bir parametrli so'rovda cheklaydi. `/vip_add`, `/vip_list` va `/vip_update` faqat egasining shaxsiy chatida ishlaydi. `VIP_EXPIRY_WARNING_DAYS` 0–90 oralig'ida bo'ladi; standart qiymat 7. Tonggi eslatma shu muddat oralig'idagi faol yozuvlarni faqat egasining shaxsiy xabariga kiritadi. Obunachi belgisi AI, ommaviy post, nashr navbati matni yoki umumiy jurnalga yuborilmaydi.

## `voice_style_profiles` jadvali

25-migratsiya egasining Bayzak0f ovoz kartasini saqlaydi. Jadval xom post namunalarini saqlamaydi.

| Ustun | Vazifasi |
| --- | --- |
| `id` | Ovoz kartasining doimiy raqami. |
| `owner_id`, `brand` | Karta egasi va `Bayzak0f` brendi. Bir egada brend uchun bitta faol karta bor. |
| `profile_json` | Tekshirilgan umumiy belgilar: murojaat shakli, xavfsiz uslubiy iboralar, jumla uzunligi va tinish belgisi odatlari. |
| `sample_count` | Aynan uchta muallif namunasi asosida tuzilganini bildiradi; namunalar matni emas. |
| `created_at`, `updated_at` | Karta yaratilgan va yangilangan UTC vaqti. |

`save_voice_style_profile`, `get_voice_style_profile` va `delete_voice_style_profile` egani parametrli SQL bilan cheklaydi. Saqlashdan oldin maydonlar, ruxsatli iboralar va raqamli jumla o'lchovlari tekshiriladi. Telegramdagi `/uslub_namuna` uchta matnni faqat vaqtinchalik xotirada yig'adi, uslubni mahalliy hisoblab, muvaffaqiyatli saqlagach xotiradan olib tashlaydi. Xom matn AI Routerga ham, jurnallarga ham yuborilmaydi. `/uslub` faqat umumiy kartani ko'rsatadi; `/uslub_tozalash` saqlangan profil va to'planayotgan namunalarni o'chiradi.

Bayzak0f `/post` qoralamasi `content_queue.platform='internal'` va ichki arxiv manzili bilan yaratiladi. Ichki platforma oldindan ko'rinish va tasdiq uchun ishlaydi, lekin `claim_content_queue_publication` faqat ruxsat etilgan kanal nashrlarini qabul qilgani uchun hech qachon Telegram kanaliga yuborilmaydi. Tasdiqlangan versiya `approved` holatida arxivlanadi. `/post_edit ID | yangi matn` faqat ichki Bayzak0f qoralamasini tahrirlaydi; matn o'zgarganda versiya ortadi, avvalgi tasdiq barmoq izi va tugmasi yaroqsiz bo'ladi.

## `fiscaluxe_media_campaigns` jadvali

26-migratsiya W09-L05 uchun ruxsati tasdiqlangan yangilikni uch platforma qoralamasi bilan bog'laydi. Qoralamalar `content_queue` jadvalida alohida yozuv bo'lib qoladi; shu sabab ularning versiyasi, tasdiq holati, manzili va reja vaqti mustaqil yuritiladi.

| Ustun | Vazifasi |
| --- | --- |
| `id`, `owner_id` | Kampaniya raqami va uni boshqaradigan Telegram egasi. |
| `source_digest_item_id`, `source_key`, `external_id` | Qayta ishlatilgan ruxsatli W07-L03 yangilik yozuvi va uning barqaror manba kaliti. |
| `source_kind`, `source_title`, `source_publisher`, `source_url`, `published_date` | Manba turi, sarlavha, nashriyot, asl havola va asl e'lon sanasi. |
| `content_permission_source`, `platform_permission_status`, `platform_permission_source`, `acquisition_method`, `permission_confirmed_at` | Kontent egasi ruxsati, platforma sharti, materialni olish usuli va ruxsat tasdiqlangan vaqt. |
| `source_summary`, `checked_facts_line`, `verified_figures_json`, `source_fingerprint` | AI ga berilgan tasdiqlangan xulosa, raqamlar ajratilgan qator, ishlatish mumkin bo'lgan raqamlar va manba o'zgarmaganini aniqlash izi. |
| `instagram_format`, `youtube_format` | Tanlangan `karusel`/`reels` va `shorts`/`video5` ko'rinishlari. |
| `campaign_key` | Ega, manba, formatlar va uch reja vaqtiga asoslangan takrorni to'xtatuvchi kalit. |
| `telegram_queue_id`, `instagram_queue_id`, `youtube_queue_id` | Har platformaning `content_queue` qoralamasiga berilgan alohida ID. |
| `created_at`, `updated_at` | Kampaniya yaratilgan va yangilangan UTC vaqti. |

`get_fiscaluxe_media_source` faqat `news` yozuvini, `content_permission_status='approved'` hamda ruxsatli platforma holatini qaytaradi. Media uchun nashr sanasi, asl HTTPS havolasi, mazmunli xulosa va `Tekshirilgan raqamlar: ...` deb boshlangan bitta alohida qator majburiy. Ushbu qatordagi sonlar kampaniyaga nusxalanadi; AI yaratgan uch matn va keyingi muallif tahriri faqat shu raqamlar to'plamidan foydalana oladi. Uch platformada kamida bitta aynan bir xil tekshirilgan raqam bo'lmasa, qoralamalar saqlanmaydi. Karusel 5–7 slayd, Reels 350–850 belgi, Shorts ko'pi bilan 900 belgi, besh daqiqalik video 2400–2700 belgi bo'lishi tekshiriladi. Manba AI javobi kelganidan keyin, lekin qoralamalar saqlanishidan oldin yana tekshiriladi.

`create_fiscaluxe_media_campaign` uchta `content_queue` yozuvini, har birining alohida tasdiq tokenini va kampaniya bog'lanishini bitta tranzaksiyada saqlaydi. Takror buyruq ayni kampaniya kalitini qaytaradi. `/media_holat ID` kampaniyadagi uch platformaning holatini ko'rsatadi. Tasdiq callback'i faqat tanlangan `content_queue` yozuvini `approved` qiladi; qolgan ikkitasining holatiga tegmaydi. Tasdiq vaqtida manba ruxsati va mazmun izi qayta solishtiriladi. Fiscaluxe uchun ommaviy nashr adapteri ulanmagan: tasdiq hech bir tashqi platformaga yuborish boshlamaydi.

## `media_weekly_budgets` va `media_preparation_blocks` jadvallari

27-migratsiya W09-L06 kontent kalendari va tayyorlov vaqt byudjetini qo'shadi. Tayyorlov vaqti nashr vaqtiga qo'shib yuborilmaydi: nashr `content_queue.scheduled_at` da, tayyorlov esa alohida blokda saqlanadi. Barcha mahalliy sanalar va soatlar `Asia/Tashkent` bo'yicha talqin qilinadi.

`media_weekly_budgets` da egasining bir haftalik tayyorlov daqiqasi chegarasi saqlanadi. `week_start` — dushanba sanasi, `budget_minutes` — 0 dan 10080 daqiqagacha bo'lgan chegara. Bir egada bir haftaga bitta chegara bo'ladi. `planned_minutes`, qolgan va oshgan miqdor tayyorlov bloklaridan hisoblanadi. Rejalashtirilgan va bajarilgan bloklar byudjet sarfiga kiradi; bekor qilinganlari kirmaydi.

`media_preparation_blocks` ustunlari:

| Ustun | Vazifasi |
| --- | --- |
| `id`, `owner_id`, `content_queue_id` | Tayyorlov blokining doimiy ID si, egasi va bog'langan post qoralamasi. |
| `preparation_date`, `start_time`, `end_time`, `duration_minutes` | Tayyorlov sanasi, boshlanish va tugash soati hamda davomiyligi. |
| `timezone_name` | Faqat `Asia/Tashkent` qiymatiga ruxsat beradi. |
| `status` | `scheduled`, `completed` yoki `cancelled` holati. |
| `created_at`, `updated_at` | Blok yaratilgan va oxirgi yangilangan vaqt. |

Bir egada bitta qoralama uchun ko'pi bilan bitta blok bo'ladi; qayta joylash mavjud yozuvni yangilaydi. Ajratish bitta tranzaksiyada haftalik byudjetni, post egasini, tayyorlov nashrdan oldin tugashini va universitet darslari, qo'lda band vaqtlar, kunlik reja bloklari hamda boshqa tayyorlov bilan kesishmasligini tekshiradi. `get_busy_intervals` rejalashtirilgan media tayyorlovlarini W05-L03 reja hisobiga ham uzatadi. Qoralama rad yoki bekor qilinganda bog'liq rejalashtirilgan tayyorlov ham `cancelled` bo'ladi.

`get_content_calendar` faqat egasining yozuvlarini qaytaradi; haftaga nashr sanasi yoki tayyorlov sanasi kirgan postlar ro'yxatlanadi. `/content_move` nashr sanasi yoki soatini o'zgartirganda qoralama versiyasi ko'payadi va oldingi tasdiq bekor qilinadi. Yangi nashr vaqti tayyorlov tugashidan oldin qo'yilmaydi. Yangi matn, manzil yoki nashr vaqti tasdiqlanmaguncha nashrga yaroqli bo'lmaydi.

## Nashr urinishlari va `content_publication_attempt_history`

28-migratsiya `content_publication_attempts.attempt_no` ni qo'shib, egasining noaniq yuborish natijasini tekshirgan qarorlarini `content_publication_attempt_history` jadvalida saqlaydi. `content_queue.status` qoralamaning tasdiq va nashr holatini boshqaradi. Yuborish urinishining `sending` yoki `failed` holati navbatda egaga `tekshirish kerak` deb ko'rsatiladi; eski jarayon yopilib qolgan bo'lsa ham, tizim o'zi qayta yubormaydi.

| Ustun | Vazifasi |
| --- | --- |
| `id` | Egasi tasdiqlagan qarorning doimiy raqami. |
| `content_queue_id`, `attempt_no`, `version` | Qarorni aniq qoralama, yuborish urinish raqami va qoralama versiyasiga bog'laydi. |
| `outcome` | `owner_confirmed_sent` yoki `owner_confirmed_not_sent` egasining qarorini saqlaydi. |
| `destination`, `telegram_message_id` | Egasi tekshirgan kanal manzili va post topilganda mavjud Telegram xabar ID si. |
| `error_type` | Ulanish xatosining faqat turi; xabar matni yoki maxfiy qiymatlar saqlanmaydi. |
| `confirmed_by`, `confirmed_at` | Tekshiruvni bajargan ega va vaqt. |

`get_content_queue_item` va `list_content_queue` joriy urinish holati, raqami va oxirgi egasi qarorini qo'shib qaytaradi. `/post_queue` noma'lum yoki jarayonda qolgan natijani `tekshirish kerak` deb ko'rsatadi. `/post_check ID` egaga sinov manzilini ko'rish va natijani tekshirish yo'riqnomasini beradi. Egasi yuborilgan postni topsa, `/post_check ID | urinish | yuborildi | xabar_ID` xabar ID sini qoralamaga atomar bog'lab, uni `published` qiladi. Egasi post yo'qligini tekshirsa, `/post_check ID | urinish | yuborilmadi` natijani tarixga yozadi va yangi urinishga faqat keyingi aniq amal bilan ruxsat beradi. `/post_retry ID` qayta yuborishni boshlaydi; u muvaffaqiyatsiz bo'lsa yana tekshiruv talab qiladi. Eskirgan urinish raqami yoki boshqa egaga tegishli ID rad etiladi.

Jadval yuborish vaqtida `BEGIN IMMEDIATE` va qoralama ID si bo'yicha yagona faol urinishni ishlatadi. Ikki parallel so'rovdan faqat bittasi urinishni band qiladi. Telegram xabar matni, shaxsiy qaydlar va API kalitlari urinish tarixiga kiritilmaydi.
