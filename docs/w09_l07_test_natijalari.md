# W09-L07 integratsion sinovi va v1.6 reliz qaydi

- Sana: 2026-12-19
- Reliz maqsadi: `v1.6`
- Sinov muhiti: vaqtinchalik SQLite bazalari va soxta Telegram bot
- Haqiqiy kanalga post yuborilmadi; shaxsiy `.env` o'qilmadi yoki o'zgartirilmadi

## To'rt brend tekshiruvi

| Brend | Tekshirilgan xatti-harakat |
| --- | --- |
| Hisobot | Egasi tasdig'idan keyin soxta sinov manziliga bitta post yuboriladi; qaytgan Telegram xabar ID si qoralamada saqlanadi. |
| Dominant FX | VIP demo qoralamasi faqat VIP sinov manziliga yuboriladi; kiritilmagan narx yoki yo'nalish qo'shilmaydi. |
| Bayzak0f | Tasdiq ichki arxivga yoziladi; ommaviy manzilga yuborish urinishi bo'lmaydi. |
| Fiscaluxe | Uch platforma qoralamasi va tasdiq holati alohida tekshiriladi; tashqi platformaga yuborilmaydi. |

## Yuborish va tiklash sinovlari

- Ikki parallel yuborish urinishidan faqat bittasi SQLite navbatini band qildi.
- Ikki marta bosilgan tasdiq va eskirgan tugma qo'shimcha post yubormadi.
- Yuborish vaqtida uzilish taqlid qilindi. Navbat `tekshirish kerak` holatida qoldi va avtomatik takrorlanmadi.
- Egasi yuborilgan deb belgilab, haqiqiy xabar ID sini berganda u mos qoralamaga bog'landi va navbat `published` bo'ldi.
- Egasi yuborilmaganini tasdiqlamaguncha `/post_retry` ishlamadi. Tasdiqdan keyingi qayta urinish alohida buyruq bilan boshlandi va yangi urinish raqamini oldi.
- Begona foydalanuvchi yoki guruh `post_check` va `post_retry` buyruqlaridan foydalana olmadi. Tekshiruv javobiga post matni yoki maxfiy qiymat qo'shilmadi.
- Zaxirani alohida vaqtinchalik SQLite fayliga tiklash va `PRAGMA integrity_check` sinovi muvaffaqiyatli o'tdi.

## Avtomatik tekshiruvlar

- `ruff check .` — muvaffaqiyatli.
- `python -m py_compile database.py content_queue.py publisher.py telegram_bot.py` — muvaffaqiyatli.
- `python -m pytest tests/test_content_queue.py -q` — 37 sinov muvaffaqiyatli.
- `python -m pytest -q` — 224 sinov muvaffaqiyatli.
- `git diff --check` — xatosiz.
- O'zgargan va yangi fayllardagi kirill harflari tekshirildi — topilmadi.
- Kod o'zgarishlarida keng tarqalgan API kaliti va bot token ko'rinishlari tekshirildi — topilmadi.

## Ochiq holat

Haqiqiy Telegram kanallariga jonli yuborish, Gemini, Instagram va YouTube ulanishlari tasdiqlanmadi. Hisobot va Dominant FX faqat konfiguratsiyadagi sinov kanallariga yuborishga ruxsat etilgan. Bayzak0f va Fiscaluxe tasdiqlari tashqi nashrni boshlamaydi. Jonli tekshiruvni egasi test kanallarini ko'zdan kechirib, alohida bajaradi.

Qayta tiklash amallari [README.md](../README.md) va [v1.6 reliz qaydida](v1.6_release_notes.md) berilgan.
