# W07-L06 xavfsizlik auditi va mudofaa mashqi

## Tekshiruv muhiti

- Sana: 2026-12-14, Toshkent vaqti.
- Tizim: Windows, LifeOS `.venv`, Python 3.11.18.
- Ruff: 0.17.7.
- Bandit: 1.9.4.
- pip-audit: 2.10.1.

Tekshiruv vositalari `requirements-dev.txt` orqali loyiha virtual muhitiga o'rnatildi. Tizim Python muhitiga paket qo'shilmadi.

## Natijalar

| Tekshiruv | Buyruq | Natija |
| --- | --- | --- |
| Ruff | `ruff check .` | Barcha qoidalar o'tdi. |
| Bandit | `bandit -r . -c pyproject.toml` | Jiddiyligi yuqori yoki ochiq topilma yo'q. Bitta B310 holati quyidagi asos bilan istisno qilingan. |
| pip-audit | `pip-audit -r requirements-dev.txt` | Ma'lum zaiflik topilmadi. |
| Avtomatik sinovlar | `python -m pytest -q` | 132 ta sinov o'tdi. |

## Topilmalar va qarorlar

| Topilma | Joyi va ta'siri | Qaror va dalil |
| --- | --- | --- |
| Ruff E402 | `.env` yuklangach `database` import qilinadigan modullarda import tartibi Ruff uchun noodatiy ko'rinadi. Import tartibini ko'chirish baza yo'lini yuklashdan oldin o'qishga olib kelishi mumkin. | `pyproject.toml` da faqat shu modullar uchun E402 istisnosi bor. Qolgan Ruff tekshiruvi o'tdi. |
| Ruff E731 | `tests/test_ai_router.py` ichida soxta SDK turlarini qaytaruvchi lambda-fabrikalar bor. Bu sinov yordamchilari va ishlab chiqarish kodi emas. | Istisno faqat shu sinov fayliga qo'llanadi. |
| Ruff F401 | `tests/test_w05_l06.py` da ishlatilmagan `ZoneInfo` importi bor edi. | Import olib tashlandi; Ruff qayta ishga tushirilib o'tkazildi. |
| Ruff format tekshiruvi | `ruff format --check .` mavjud kodning 36 faylini qayta formatlashni taklif qildi. | Keng ko'lamli, aloqasiz format o'zgarishlarini kiritmaslik uchun bu buyruq CI ro'yxatiga qo'shilmadi. VS Code da Python faylini saqlaganda Ruff formatlagichi ishlaydi. CI va mahalliy tekshiruvlarda `ruff check .` aynan bir xil bajariladi. |
| Bandit B110 | `ai_planner.py` video mijozini va `ai_router.py` Gemini mijozini yopishda xato jim yutilishi mumkin edi. | Jim `pass` o'rniga faqat xato turini yozadigan `debug` jurnali qo'shildi. API kaliti, javob matni va foydalanuvchi ma'lumoti jurnalga yozilmaydi. Bandit qayta tekshiruvda bu topilma yo'q. |
| Bandit B105 | `telegram_bot.py` da amaliy hisobot va AI to'garagi qoralamasi yaratilganda `token: None` maydonlari qayd etilgan edi. | Boshlang'ich maydonlar olib tashlandi. Tasdiq tokeni qoralama foydalanuvchiga ko'rsatilishidan oldin yaratiladi; testlar o'tdi. Bandit qayta tekshiruvda bu topilma yo'q. |
| Bandit B310 | `ai_router.py:519` dagi `urlopen` chaqiruvi sxemani tekshirish qoidasi bilan belgilangan. | So'rov URL si foydalanuvchidan olinmaydi; koddagi doimiy manzil `https://api.openai.com/v1/responses`. Shu sababli B310 qatori mahalliy asoslangan istisno bilan belgilandi. Boshqa so'rov manzili yoki foydalanuvchi kiritgan URL ishlatilmaydi. |
| pip-audit | Runtime va ishlab chiqish bog'liqliklari tekshirildi. | Zaiflik topilmadi; ochiq bog'liqlik topilmasi yo'q. |

Bandit yakuniy natijasi: `No issues identified`; bitta B310 holati aniq sabab bilan istisno qilingan. Tekshiruv ishga tushgan sana va muhit yuqorida qayd etilgan.

## Izolyatsiyalangan zaxira tiklash mashqi

- Ishlatilgan zaxira: `data/backups/lifeos_2026-12-13.db`.
- 2026-12-14 kuni zaxira asosiy bazani almashtirmasdan, alohida operatsion tizim vaqtinchalik papkasidagi faylga tiklandi.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: 0 xato.
- `schema_migrations` jadvalidagi eng katta migratsiya raqami: 13.
- Sinov nusxasi vaqtinchalik papka bilan birga o'chirildi.
- Vazifalar, kunlik qaydlar va boshqa shaxsiy satrlar o'qilmadi, chiqarilmadi yoki hisobotga kiritilmadi.

Mashq natijasi `knowledge_nodes` ga `Zaxira tiklash va yaxlitlik tekshiruvi` nomi bilan yozildi. Mahalliy bot handleri egasining ID si va shaxsiy chat shartini tekshirgan holda soxta Telegram yuboruvchisi bilan `/brain yaxlitlik` oqimida ishga tushirildi. Javobda tugun nomi, `integrity_check` va `foreign_key_check` dalillari topildi. Bu mahalliy handler sinovi; jonli Telegram xabari yuborilmadi.

## GitHub va CI holati

`.github/workflows/quality.yml` `ruff check .`, Bandit, pip-audit va pytest buyruqlarini ishga tushiradi. Mahalliy Windows tekshiruvlari tugadi. O'zgarishlar commit yoki GitHub ga yuklanmadi, shuning uchun masofaviy GitHub Actions ishga tushgani tasdiqlanmagan.
