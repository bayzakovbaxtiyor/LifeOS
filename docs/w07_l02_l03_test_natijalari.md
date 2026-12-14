# W07-L02 va W07-L03 sinov natijalari

**Sana:** 2026-12-12
**Holat:** Kod va avtomatik sinovlar bajarildi. Jonli tashqi manba tekshiruvi o'tkazilmadi.

## Bajarilgan ishlar

- Migratsiya 12 `channels_registry`, `digest_sources` va `digest_items` jadvallarini yaratadi.
- Blueprintdagi 18 ta SRC yozuvi nomi, sohasi, kuzatuv rejimi va maqsad qoidasi bilan boshlang'ich katalogga kiritiladi.
- Blueprintda aniq kanal URL lari berilmagani uchun barcha havolalar `NULL` va `unresolved`; faol holat `catalog_only`.
- Platforma sharti va kontent egasi ruxsati alohida maydonlarda `unknown` holatida turadi. Platforma sharti uchun rasmiy havola ko'rsatiladi, lekin bu kontent egasi ruxsatini anglatmaydi.
- Egasi shaxsiy chatida `/sources`, `/digest`, `/digest_import ruxsat` buyruqlari ishlaydi. JSON fayl `/cancel` bilan bekor qilinishi mumkin.
- Dayjest JSON importi faqat rasmiy sahifa metama'lumoti, oldindan olingan rasmiy tasma eksporti yoki egasi bergan faylni qabul qiladi. Telegram domenidagi post havolalari rad etiladi.
- Dayjest importi sahifalarni internetdan o'qimaydi, post yig'maydi va AI Router ni chaqirmaydi.
- Manba va e'lon ID si yagona; yozuvlar hamda oxirgi muvaffaqiyatli cursor bitta tranzaksiyada yangilanadi.

## Avtomatik tekshiruvlar

- `python -m py_compile database.py source_digest.py telegram_bot.py` — muvaffaqiyatli.
- `python -m pytest tests/test_source_digest.py -q` — 10 ta sinov o'tdi.
- `python -m pytest -q` — 116 ta sinov o'tdi.
- Tegishli manba kodi va hujjatlarda `git diff --check` — xatosiz.

Sinovlar vaqtinchalik SQLite bazalaridan va soxta Telegram fayl yuklash javobidan foydalandi. Qabul mezonlari bo'yicha 18 ta noyob SRC kodi, URL bo'lmaganda `unresolved`, katalog holati, takroriy import, grant va reklama filtrlari, tasdiqlanmagan ruxsatni rad etish, Telegram URL ni rad etish, xato paytida eski cursor va dayjestni ortga qaytarish, egasiga `/sources` cheklovi hamda JSON importdagi alohida rozilik tekshirildi. Sun'iy e'lonlar `example.org` manzillaridan foydalanadi va haqiqiy grant yoki reklama emas.

## Tashqi manba va jonli sinov holati

- SRC-01–SRC-18 nomlari, yo'nalishlari, kuzatuv rejimlari va maqsad qoidalari egasi yuborgan Blueprint ro'yxatiga asoslangan.
- Haqiqiy Telegram kanal havolalari Blueprintda yo'q; ular topib qo'yilmadi yoki taxmin qilinmadi.
- Telegram, nashriyot sahifasi yoki rasmiy tasma bilan jonli ulanish bajarilmadi.
- Haqiqiy grant yoki reklama fayli egasi tomonidan berilmagan; dayjest qabul sinovi sun'iy yozuvlarda o'tdi.
- Platforma shartlari yoki kontent egalaridan foydalanish ruxsati mustaqil ravishda tekshirilmadi. Shu bois Telegram reestri `catalog_only` va ruxsat holatlari `unknown` bo'lib qoladi.

Repo bo'yicha umumiy `git diff --check` avvaldan o'zgartirilgan `data/daily_plan.txt` ichidagi oxirgi bo'shliqlarni ko'rsatdi. Bu foydalanuvchi fayli o'zgartirilmadi. Git commit yoki push bajarilmadi.
