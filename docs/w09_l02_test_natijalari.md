# W09-L02 sinov qaydi

**Sana:** 2026-12-16
**Dars:** Hisobot kanali uchun manbali kunlik va haftalik qoralama

## Bajarilgan ishlar

- 23-migratsiya `content_queue` yozuvlariga manba turi, manba yozuvi va takrorni to'xtatuvchi kalit qo'shdi. `content_publication_attempts` bitta nashr urinishini qayd etadi.
- `/hisobot_kunlik` Toshkent sanasida bajarilgan vazifalarni sanaydi va faqat buyruqda egasi tanlagan 1–3 yutuqni qo'shadi. `daily_notes` matni olinmaydi.
- `/hisobot_haftalik` faqat oxirgi tasdiqlangan `/review` xulosasini oladi. Javoblar JSON va kunlik qaydlar nashr matniga qo'shilmaydi.
- Hisobot qoralamasi egasining shaxsiy chatida `Tahrirlash`, `Tasdiqlash` va `Bekor qilish` tugmalari bilan ko'rsatiladi. Tahrirlash eski tasdiqni bekor qiladi.
- Tasdiqlashda ayni tasdiqlangan nusxa va reja vaqti qayta tekshiriladi. Yuborish faqat `HISOBOT_TEST_CHANNEL_ID` kanaliga ruxsat etiladi.
- Telegram qaytargan `message_id` `content_queue.external_message_id` ga va nashr urinishiga yoziladi. Takror bosish ikkinchi yuborishni boshlamaydi.

## Qabul mezonlari

| Tekshiruv | Natija |
| --- | --- |
| Uchta bajarilgan vazifa bilan kunlik qoralama | `3 ta vazifa bajarildi` deb ko'rsatdi. |
| Tasdiqdan avval kanalga xabar yuborish | Soxta Telegram mijozida xabar yuborilmadi. |
| Egasi tasdiqlagach | Sinov yuboruvchisi bitta post qaytardi; `message_id` navbat yozuvida saqlandi. |
| Tasdiq tugmasini takror bosish | Ikkinchi kanal xabari yuborilmadi. |
| Qoralamani bekor qilish | Holat `cancelled` bo'ldi; sinov kanaliga xabar ketmadi. |
| Tahrirlash tugmasi | Eski tasdiq darhol bekor bo'ldi; yangi matn yangi versiya bilan qayta ko'rinishga chiqdi. |
| Haftalik qoralama | Tasdiqlangan tahlil olindi; yangi, hali tasdiqlanmagan tahlil olinmadi. Foydalanuvchining javoblari postga kirmadi. |
| Telegram kutish vaqti xatosini taqlid qilish | Yuborish urinishi `failed` deb qayd etildi; takroriy yuborish to'xtatildi. |
| Bir kunlik qoralamani takror yaratish | Manba kaliti dublikat qatorni to'xtatdi. |

## Mahalliy tekshiruvlar

- Avtomatik sinovlar: **196 ta o‘tdi**.
- Ruff: xatosiz.
- Bandit: muammo topilmadi.
- `py_compile`: xatosiz.
- `git diff --check`: xatosiz.

## Jonli nashr holati va chegaralar

Bu sinov soxta Telegram mijozida o'tkazildi; haqiqiy kanalga xabar yuborilmadi. Ishchi `.env` da `HISOBOT_TEST_CHANNEL_ID` hali sozlanmagan. Jonli sinovdan oldin shu qiymatni kiriting va botni sinov kanaliga post yozish huquqi bilan qo'shing. Qoralama faqat egasi shaxsiy chatda `Tasdiqlash` tugmasini bosgandan keyin yuboriladi.

Vazifalar jadvalida hozircha yaratuvchi foydalanuvchi ID si saqlanmaydi. Shu sabab kunlik bajarilganlar soni umumiy jadvalni to'liq hisoblaydi; u faqat egasining vazifalar soni deb talqin qilinmaydi. Kelajak vaqtli qoralama vaqti kelmaguncha tasdiqlanmaydi; avtomatik yuborish rejalashtirgichi bu darsda yo'q. Telegram yuborish javobi noaniq bo'lsa, takroriy postning oldini olish uchun bot qayta yubormaydi va egasi kanalni qo'lda tekshiradi.
