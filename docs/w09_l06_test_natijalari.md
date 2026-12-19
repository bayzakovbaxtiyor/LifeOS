# W09-L06 sinov natijalari

- Sana: 2026-12-19
- Holat: bajarildi
- Sinov bazasi: har bir sinov uchun alohida vaqtinchalik SQLite fayli
- Jonli Telegram yoki tashqi kanalga xabar yuborilmadi
- Shaxsiy `.env` fayli o'qilmadi va o'zgartirilmadi

## Tekshirilgan holatlar

1. Universitet darsi 08:00–09:00 oralig'ini band qilganda, 30 daqiqalik media tayyorlovi 09:00–09:30 ga joylandi va umumiy band vaqtlar ro'yxatiga kirdi.
2. Tayyorlov vaqti haftalik chegaradan oshganda yozuv saqlanmadi va hisoblangan vaqt nol bo'lib qoldi.
3. Kontent kalendari haftani, manzilni, Toshkent vaqtidagi nashr soatini, post holatini, alohida tayyorlov soatini va byudjet sarfini ko'rsatdi.
4. Avval tasdiqlangan postning nashr vaqti o'zgartirilganda eski tasdiq yaroqsiz bo'lib, post yangi ko'rinishni tasdiqlash holatiga qaytdi.
5. Nashr vaqtini tayyorlov bloki tugashidan oldinga ko'chirish rad etildi.
6. Rad etilgan postning rejalashtirilgan tayyorlov bloki bekor qilindi va haftalik byudjetdan chiqarildi.
7. Bekor qilingan postning rejalashtirilgan tayyorlov bloki bekor qilindi va haftalik byudjetdan chiqarildi.

## Avtomatik tekshiruvlar

- `ruff check .` — muvaffaqiyatli.
- `python -m py_compile database.py media_calendar.py telegram_bot.py tests/test_media_calendar.py` — muvaffaqiyatli.
- `python -m pytest tests/test_media_calendar.py -q` — 7 sinov muvaffaqiyatli.
- `python -m pytest -q` — 219 sinov muvaffaqiyatli.
- `git diff --check` — xatosiz.
- O'zgargan va yangi fayllar kirill harflariga tekshirildi — topilmadi.

## Ochiq tekshiruv

Avtomatik sinovlar vaqtinchalik baza va soxta bot bilan bajarildi. Egasi Telegram'da `/media_budget`, `/media_prepare`, `/content_calendar` va `/content_move` buyruqlarini jonli tekshirishi kerak; bu qayd jonli Telegram ulanishini tasdiqlamaydi. Hech qanday Git commit yaratilmagan.
