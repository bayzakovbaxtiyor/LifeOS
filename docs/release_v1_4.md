# LifeOS v1.4 reliz qaydi

## Holat

Mahalliy v1.4 reliz nomzodi tekshirildi va ko'rib chiqish uchun tayyorlandi. Git commit, teg, push yoki GitHub nashri bajarilmadi. GitHub Actions ham masofadan ishga tushirilmadi.

- Tekshiruv sanasi: 2026-12-14, Toshkent vaqti.
- Qamrov: W07-L01 dan W07-L07 gacha bo'lgan AI provayder routeri, manbalar katalogi, ruxsatli dayjest, kurs mundarijasi, vositalar reestri, muharrir sozlamalari va xavfsizlik tekshiruvlari.

## AI provayderlari

| Provayder | Vazifasi | Sinov turi va holati |
| --- | --- | --- |
| Gemini | Asosiy matn va multimodal provayder. | Joriy router uchun uzilish soxta `503` javobi bilan sinovdan o'tdi. W07-L07 da haqiqiy Gemini chaqiruvi bajarilmadi. Avvalgi v1.2 qaydida 2026-12-08 kuni eski AI Planner oqimi bilan `gemini-3.5-flash-lite` JSON javobi jonli ishlagani yozilgan; bu router zaxira almashinuvining jonli sinovi emas. |
| OpenAI | Faqat ruxsatli, ochiq matn uchun zaxira provayder. | Gemini xatosidan keyingi yo'naltirish soxta adapter bilan tekshirildi. Maxfiy ma'lumot va alohida roziliksiz so'rov zaxiraga o'tmadi. W07-L07 da haqiqiy OpenAI chaqiruvi bajarilmadi. |
| Qo'lda import | Muharrir yoki terminaldan alohida olingan javobni qayd etish. | `manual_import` holati avtomatik sinovda tekshirildi; bu tashqi provayder chaqiruvi emas. |

Joriy reliz tekshiruvida jonli sinovdan o'tgan AI provayderi yo'q. OpenAI ga ma'lumot yuborish uchun `open` tasnifi, sozlangan provayder, xarajat chegarasi va ayni so'rovdagi alohida rozilik talab qilinadi. Shaxsiy qayd, vazifa, profil, rasm, PDF, audio va video OpenAI zaxirasiga uzatilmaydi.

Routerdagi standart model nomi `gpt-6-luna` OpenAI ning rasmiy API narxlari ro'yxatida mavjud. Bu nomning egasining API hisobida chaqirilishi mumkinligini tasdiqlamaydi; jonli hisob sinovi bajarilmadi. Manba: [OpenAI API narxlari](https://platform.openai.com/pricing/).

## Manba va dayjest

- Takroriy import va ruxsat sinovlarida ishlatilgan manba `sinov-mahalliy-manba` / `LifeOS sinov namunasi`; material test ichida tuzilgan, LifeOS yaratgan sun'iy JSON namunasidir. U `owner_file` turi va faqat shu test mazmuniga tegishli `approved` ruxsat belgisi bilan berildi. Sinovda `Sinov granti` va `Sinov reklamasi` yozuvlari bor; ular haqiqiy grant yoki uchinchi tomon kontenti emas.
- Bir xil namuna ikki marta import qilinganda takroriy e'lon yaratilmagani, grant va reklama filtrlari hamda cursor yaxlitligi tekshirildi.
- `content_permission_status=unknown` bo'lgan material rad etildi; sinov AI routerni chaqirishdan oldin rad javobi qaytishini tekshiradi.
- Haqiqiy nashriyot sahifasi, rasmiy tasma yoki egasi bergan uchinchi tomon fayli bilan jonli import bajarilmadi. Telegram postlari olinmadi va AI ga yuborilmadi.
- SRC-01–SRC-18 manbalari katalog holatida qoladi; manzil yoki qayta ishlash ruxsati aniqlanmagan yozuv faol kuzatilmaydi.

## Maxfiy fayllar va Git holati

- `.env`, API kalit fayllari, OAuth credentials va token fayllari, `.session` fayllari, SQLite bazalari hamda zaxiralar `.gitignore` bilan chiqarildi. `.env.example` sozlama nomlari uchun namuna bo'lib, maxfiy qiymat saqlamasligi tekshiruvdan o'tkaziladi.
- Foydalanuvchining `data/daily_plan.txt`, `data/profil.json`, `data/qaydlar.txt` va `data/tasks.json` fayllari Git indeksidan chiqarildi. Mahalliy nusxalari o'z joyida saqlandi va bundan keyin `.gitignore` bilan chetlatiladi.
- `database.py`, `migrate_json_to_sqlite.py`, testlar va hujjatlardagi sxema hamda migratsiya kodi reliz manba kodida qoladi. Migratsiya JSON faylini faqat egasining mahalliy nusxasi mavjud bo'lganda o'qiydi.
- Fayl nomlari, `.env` va sessiya nomlari hamda ma'lum Gemini, OpenAI, Telegram va shaxsiy kalit ko'rinishlari bo'yicha reliz nomzodi tekshirildi. Haqiqiy kalit yoki maxfiy sessiya fayli topilmadi; Telegram testlari qisqa, faqat sinov uchun mo'ljallangan qiymatdan foydalanadi.
- To'rtta shaxsiy fayl `origin/main` ning mahalliy ko'rsatkich nusxasida kuzatilmoqda. Yangi reliz ularni joriy daraxtdan chiqaradi, ammo oldingi commit tarixidan o'chirmaydi. Bu tekshiruvda masofaviy GitHub holati yangidan olinmadi va tarix qayta yozilmadi.

## Tekshiruvlar

- `python -m pytest -q tests/test_ai_router.py tests/test_source_digest.py` — 22 ta sinov o'tdi.
- `python -m pytest -q` — 132 ta sinov o'tdi.
- `ruff check .` — o'tdi.
- `bandit -r . -c pyproject.toml` — hal qilinmagan topilma yo'q; B310 uchun asoslangan istisno `docs/w07_l06_security_audit.md` da bayon qilingan.
- `pip-audit -r requirements-dev.txt` — ma'lum zaiflik topilmadi.

## Nashr oldidan qoladigan ish

Mahalliy tekshiruvlar yakunlandi. GitHub ga yuborishdan oldin egasi v1.4 reliz nomzodini ko'rib chiqishi kerak. Agar oldingi commitlar GitHub ga yuklangan bo'lsa, ulardagi shaxsiy fayllarni tarixdan olib tashlash alohida, tarixni qayta yozadigan amal bo'ladi; bu reliz nomzodi uni bajarmaydi.
