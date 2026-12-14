# W08-L06 sinov natijalari

Sana: 2026-12-14

## Sinov qamrovi

- 21-migratsiya takror ishga tushirilganda `reading_log` va `wellness_log` jadvallarini dublikat qilmasligi.
- 12 va 8 sahifalik mutolaa yozuvlarining haftalik 20 sahifa bo'lib chiqishi.
- Sportning 30 daqiqasi mutolaa yig'indisidan alohida ko'rsatilishi.
- Ekran vaqti kiritilmaganida `NULL` saqlanishi va hisobotda `kiritilmagan` deb chiqishi; kiritilgan qiymatlargina jamlanishi.
- Charchoq bahosi 4 yoki 5 bo'lganda kun yakuni qaydi avval saqlanishi, sayrni rad etish qaydni o'zgartirmasligi va qabul qilinganda takroriy bosish faqat bitta vazifa yaratishi.
- `/review` boshlanishida mutolaa va sport yig'indilarining ko'rsatilishi.
- Haftalik AI so'roviga kitob nomlari, kunlik salomatlik qatorlari, charchoq baholari va ekran vaqti yuborilmasligi. Kun yakuni matnidagi tuzilmali salomatlik bo'limi AI ma'lumotlaridan chiqariladi.

## Avtomatik tekshiruv

Vaqtinchalik SQLite bazasida W08-L06 uchun 9 ta alohida sinov o'tdi. Butun loyiha sinovlarida 176 ta sinov o'tdi. Ruff tekshiruvi, uchta asosiy modulning `py_compile` tekshiruvi va `git diff --check` xatosiz yakunlandi.

Sinovlarni quyidagicha qayta ishga tushirish mumkin:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_w08_l06.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m py_compile database.py ai_planner.py telegram_bot.py
```

## Tashqi xizmatlar

Ushbu tekshiruvda Telegram ga jonli xabar yuborilmadi va Gemini API chaqirilmadi. Shu sababli jonli bot xabari hamda AI provayder ulanishi bu sinov qaydida tasdiqlangan deb hisoblanmaydi.
