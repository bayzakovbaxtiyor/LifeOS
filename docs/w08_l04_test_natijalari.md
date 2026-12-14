# W08-L04 sinov natijalari

## Qamrov

2026-12-14 kuni Germaniya Work and Travel 2027 bosqichlari, rasmiy manba holati, Visalab qo'shimcha izohi, davlat va yil bo'yicha filtrlash hamda ish beruvchiga xat qoralamasini saqlash tekshirildi.

## Tekshiruvlar

| Tekshiruv | Natija |
| --- | --- |
| Python sintaksisi | `database.py`, `telegram_bot.py` va `work_travel.py` xatosiz kompilyatsiya qilindi. |
| Ruff | `ruff check .` barcha qoidalarni o'tkazdi. |
| Bandit | `bandit -q -r . -c pyproject.toml` topilmasiz yakunlandi. |
| To'liq loyiha sinovlari | 160 ta sinov o'tdi. |
| `git diff --check` | Yamoq xatosi topilmadi. |
| Kirill yozuvi tekshiruvi | W08-L04 manba, hujjat va sinov fayllarida kirill harfi topilmadi. |

## Qabul mezonlari

- Bir vaqtinchalik bazada DE va US yozuvlari bo'lganda `/wat` faqat `DE`, 2027 va `Germaniya Work and Travel` yozuvini tanladi.
- Bosqich yangi yaratilganda `Tekshirish kerak` holatida turdi. Manba havolasi, nomi va sanasi egasi tomonidan qayd etilmaguncha uni yopish rad etildi.
- Tasdiqlanmagan huquqiy talab kiritilmadi va ishlab turgan bazaga boshlang'ich talablar yuklanmadi. Dastlabki bosqichni egasi `/wat_add` bilan kiritadi.
- Egasi manbani tekshirgach `owner_checked` holati qayd etildi. Bot tashqi sahifani ochmadi yoki manbaning rasmiyligini mustaqil tasdiqlamadi.
- Tekshirilgan birinchi bosqich yopilgach navbatdagi ochiq bosqich ko'rsatildi.
- Visalab izohi alohida maydonda saqlandi va `/wat` javobida rasmiy talab emasligi qayd etildi.
- Ish beruvchiga xat qoralamasi `draft` holatida SQLite ga saqlandi va egaga ko'rsatildi. Xat yuborish amali mavjud emas.
- Bir xil bosqich qayta qo'shilganda dublikat qator yaratilmasligi tekshirildi.

## Jonli manba va ulanish holati

Sinovlar vaqtinchalik SQLite bazasida o'tdi. Havolalar sinov qiymatlari bo'ldi; Germaniya hukumat manbasi, viza talabi yoki 2027-yil dastur sharti internetda tekshirilmagan. Haqiqiy talablar egasi rasmiy manbani tekshirib kiritmaguncha `Tekshirish kerak` bo'lib qoladi. Visalab materialining ruxsati yoki mazmuni ham alohida tekshirilmagan. Jonli Telegram xabari yuborilmadi.

Git commit yoki push bajarilmadi.
