# W08-L01 sinov natijalari

## Qamrov

2026-12-14 kuni `trade_journal` uchun 15-migratsiya, demo va backtest yozuvlari, egaga xos Telegram buyruqlari, Python statistik hisoblari va ixtiyoriy AI kuzatuvi tekshirildi. Bu modul ta'lim, tarixiy backtest va demo tahliliga mo'ljallangan; real pul bilan savdo amali yo'q.

## Avtomatik tekshiruvlar

| Tekshiruv | Natija |
| --- | --- |
| `python -m py_compile database.py ai_planner.py telegram_bot.py trade_analytics.py` | Xatosiz o'tdi. |
| `ruff check .` | Barcha qoidalar o'tdi. |
| `bandit -q -r . -c pyproject.toml` | Jiddiy yoki boshqa topilma chiqmadi. |
| W08-L01 va vositalar reestri sinovlari | 17 ta sinov o'tdi. |
| To'liq loyiha sinovlari | 139 ta sinov o'tdi. |
| O'zbek lotin yozuvi tekshiruvi | O'zgartirilgan manba va hujjatlarda kirill belgisi topilmadi. |
| `git diff --check` | Bo'shliq va yamoq xatosi topilmadi. |

## Qabul mezonlari

- `+2R, -1R, -1R` demo namunasi 33,3 foiz yutuq, 2,0 o'rtacha rejalangan foyda-risk nisbati, 1,0 foyda omili va ketma-ket 2 zarar berdi.
- Bo'sh jurnal har bir hisoblanmaydigan ko'rsatkich sababini chiqaradi. Zarar bo'lmagan jurnal foyda omilini bo'luvchi nol bo'lgani uchun hisoblamaydi; zararlar ketma-ketligi esa nol bo'ladi.
- Demo va backtest filtrlari alohida ishlaydi. `real` rejimi bazaga yozish va o'qish tekshiruvlarida rad etildi.
- Ommaviy bot rejimida begona foydalanuvchi va guruhdagi yozuvlar rad etiladi; egasining shaxsiy chatidagi yozuv hamda statistik buyruqlar sinovdan o'tdi.
- AI kuzatuviga instrument, sessiya, kirish sababi va alohida bitim yozuvlari yuborilmaydi. So'rov `sensitive` deb belgilanadi, ikkilamchi provayderga o'tmaydi; qaytgan xato yorliqlari jurnal egasi kiritgan qiymatlar bilan cheklanadi.

## Jonli xizmat holati

Telegram botga jonli xabar yuborilmadi va Gemini API chaqirilmadi. Telegram egasi va guruh cheklovi taqlid qilingan bot sinovi bilan tekshirildi; AI oqimi soxta javob bilan sinovdan o'tdi. Shu sababli jonli Telegram yuborishi, haqiqiy Gemini javobi, model nomi, javob vaqti va hisoblangan API sarfi hali tasdiqlanmagan.

Sinovlar vaqtinchalik SQLite bazasida bajarildi. 15-migratsiya keyingi odatiy `initialize_database()` chaqiruvida qo'llanadi. Git commit yoki push bajarilmadi.
