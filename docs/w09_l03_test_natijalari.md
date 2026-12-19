# W09-L03 sinov qaydi

**Sana:** 2026-12-16
**Dars:** Dominant FX ochiq va VIP test kanallari, VIP obuna muddatlari

## Bajarilgan ishlar

- 24-migratsiya `content_queue.channel_type` va egaga bog'langan `vip_subscribers` jadvalini qo'shdi. Migratsiyani takror ishga tushirish bo'yicha sinov jadval va migratsiya yozuvi bittaligini tekshirdi.
- `.env.example` ga ochiq kanal, VIP kanal va obuna eslatmasi muddati uchun alohida sozlamalar kiritildi. Ochiq va VIP manzillari teng bo'lsa yuborish to'xtaydi.
- `/dfx_demo` AI orqali faqat muallifning demo kuzatuvi va o'quv izohini tahrirlaydi. So'rov maxfiy turda yuboriladi va ikkilamchi provayderga o'tishga ruxsat bermaydi. Muallif kiritmagan raqamli qiymatli javob rad etiladi.
- Narx yoki yo'nalish `-` bo'lsa, qator qoralamaga va AI so'roviga qo'shilmaydi. Post demo o'quv kuzatuvi ekanini va real savdo qarori emasligini bildiradi.
- Tasdiq oldidan post turi va aniq manzil qayta tekshiriladi. Ochiq post ochiq test kanaliga, VIP post VIP test kanaliga boradi. Telegram qaytargan xabar ID si navbatda saqlanadi.
- `/vip_add`, `/vip_list` va `/vip_update` faqat egasining shaxsiy chatida ishlaydi. Obuna belgisi ommaviy postga yoki AI so'roviga kirmaydi. Tonggi eslatma faqat yaqinlashgan faol obunalarni egasiga ko'rsatadi.
- Dominant FX qoralamasini tahrirlashda kanal, manba, vaqt, bozor vositasi, tahlil turi, ixtiyoriy maydonlar va demo xavfsizlik izohi saqlanadi; oldingi tasdiq bekor bo'ladi.

## Qabul mezonlari

| Tekshiruv | Natija |
| --- | --- |
| Ochiq va VIP sozlamalari bir xil bo'lishi | Yuborish rad etildi. |
| VIP demo qoralamasi va oldindan ko'rinishi | Yopiq VIP turi va VIP test manzili ko'rsatildi. |
| Egasi tasdiqlagan VIP demo posti | Soxta Telegram faqat VIP test manziliga bitta post yubordi; xabar ID si saqlandi. |
| Kirish narxi va yo'nalish kiritilmagan holat | Ikkala qator qoralama matnida yo'q. |
| AI muallif kiritmagan raqam qo'shishi | Qoralama saqlanishidan oldin rad etildi. |
| Obunachilar ro'yxatiga begona foydalanuvchi yoki guruhdan kirish | Ruxsat berilmadi. |
| Obuna muddati yaqin bo'lgan yozuv | Ega ro'yxati va egaga mo'ljallangan eslatmada ko'rindi; uzoq muddatli yozuv eslatmaga kirmadi. |
| Quruq eslatma sinovi | Xabar matni tayyorlandi; yuborish va eslatma urinishini saqlash bajarilmadi. |

## Mahalliy tekshiruvlar

- Ruff: muvaffaqiyatli.
- `python -m py_compile`: loyihadagi barcha Python fayllari uchun muvaffaqiyatli.
- `pytest`: **202 ta sinov o'tdi**.
- `git diff --check`: muvaffaqiyatli. Git faqat ayrim matn fayllarining satr oxiri kelajakda CRLF bo'lishi mumkinligi haqida ogohlantirdi.
- O'zgartirilgan va yangi 19 faylda kirill harflari topilmadi.
- Shaxsiy `.env` fayliga tegilmadi; Git commit yaratilmadi.

## Jonli sinov holati va keyingi amal

Haqiqiy Telegram kanaliga post yuborilmadi. Avtomatik sinovlarda vaqtinchalik SQLite baza, soxta Telegram mijoz va soxta AI javobi ishlatildi. Jonli tekshiruv uchun `.env` faylida `DOMINANT_FX_OPEN_TEST_CHANNEL_ID` va `DOMINANT_FX_VIP_TEST_CHANNEL_ID` ga bir-biridan farq qiladigan test kanallarini belgilang, botni ikkala kanalga post yozish huquqi bilan qo'shing va egasining shaxsiy chatida `/dfx_demo` qoralamasini tekshirib tasdiqlang.
