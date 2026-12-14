# W08-L03 sinov natijalari

## Qamrov

2026-12-14 kuni ingliz, nemis va rus tili mashg'ulotlari, lug'at kartalari, IELTS AI mashq bahosi va rasmiy IELTS natijalari uchun SQLite modeli hamda Telegram buyruqlari tekshirildi.

## Tekshiruvlar

| Tekshiruv | Natija |
| --- | --- |
| Python sintaksisi | `database.py`, `telegram_bot.py` va `language_learning.py` xatosiz kompilyatsiya qilindi. |
| Ruff | `ruff check .` barcha qoidalarni o'tkazdi. |
| Bandit | `bandit -q -r . -c pyproject.toml` topilmasiz yakunlandi. |
| To'liq loyiha sinovlari | 154 ta sinov o'tdi. |
| `git diff --check` | Yamoq xatosi topilmadi. |
| Kirill yozuvi tekshiruvi | W08-L03 o'zgartirilgan manba, hujjat va sinov fayllarida kirill harfi topilmadi. |

## Qabul mezonlari

- Bitta ruxsat qaydi va HTTPS manbaga bog'langan maqoladan kiritilgan beshta noyob so'z tranzaksiyada saqlandi. Ayni maqolani takror import qilishda beshta mavjud karta qaytdi va yangi qator qo'shilmadi.
- Lug'at so'zlari va manba kaliti normallashtiriladi. Takroriy so'z, noto'g'ri HTTPS havola yoki beshtadan kam karta bo'lsa, import rad etiladi.
- AI bahosi `ielts_ai_practice`, rasmiy natija esa `ielts_official_result` turi bilan alohida yoziladi. Rasmiy umumiy natija va to'rtta ko'nikma natijasi alohida saqlanadi; AI mashq bahosi ular bilan qo'shilmaydi.
- IELTS 7,0+ maqsadi ingliz tili hisobotida faqat eng so'nggi rasmiy umumiy natijaga qarab baholanadi.
- Nemis mashg'uloti `de` tiliga yozildi; `/lang de` inglizcha mashqni chiqarmadi. Ingliz hisoboti faqat `en` yozuvlarini va IELTS bo'limlarini ko'rsatdi.
- Yangi lug'at kartasining takrorlash sanasi Asia/Tashkent sanasi bo'yicha keyingi kun qilib belgilandi. Hisobotlar 4096 belgilik xabar chegarasiga mos bo'lishi uchun qaydlar qisqartirilib chiqariladi.
- `/lang` egasining shaxsiy chatiga cheklangan. Bot oqimi soxta Telegram bot bilan tekshirildi.

## Jonli tekshiruvlar va cheklov

Sinovlar vaqtinchalik SQLite bazasi va `example.com` namuna havolasi bilan ishladi. Haqiqiy gazeta maqolasi yoki litsenziya tekshirilmadi; maqola mazmuni tarmoqdan olinmadi. Foydalanuvchi o'zi HTTPS manba va ruxsat qaydini kiritadi. `/lang ielts_ai` AI ga matn yubormaydi va baho yaratmaydi; oldin olingan AI bahosini manbasi bilan qayd etadi. Jonli Telegram ulanishi tekshirilmagan.

Git commit yoki push bajarilmadi.
