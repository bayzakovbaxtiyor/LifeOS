# W09-L01 sinov qaydi

**Sana:** 2026-12-16
**Dars:** Kontent navbati va tasdiqlash arxitekturasi

## Bajarilgan ishlar

- 22-migratsiya `content_queue` jadvalini va takroriy faol yozuvlarni to'xtatuvchi indeksni qo'shdi.
- Ommaviy maydonlar ro'yxati `title`, `body`, `hashtags` va HTTPS `source_urls` bilan cheklangan. Boshqa kalitlar saqlanmaydi va oldindan ko'rinishga chiqmaydi.
- Qoralama brend, platforma, manzil, reja vaqti, yakuniy matn xeshi va versiya bilan saqlanadi.
- Tasdiq tugmasi egasining shaxsiy chatida ishlaydi. U matn, manzil, reja vaqti hamda versiya nusxasiga bog'langan.
- Matn, manzil yoki vaqt o'zgarsa versiya oshadi, eski tasdiq bekor bo'ladi va yangi tasdiq talab qilinadi.
- `/post_draft`, `/post_edit` va `/post_queue` buyruqlari egasining shaxsiy menyusiga qo'shildi.

## Qabul mezonlari

| Tekshiruv | Natija |
| --- | --- |
| Ayni matn, brend, platforma, manzil va vaqtdagi faol qoralamani qayta kiritish | Mavjud yozuv qaytdi; takror qator ochilmadi. Telegram manzili harf kattaligidan qat'i nazar bir xil kalitga keltirildi. |
| Sinovdagi maxfiy maydonni qoralamaga qo'shish | Maydon bazaga ham, oldindan ko'rinishga ham kiritilmadi. |
| Matnni, manzilni yoki reja vaqtini tahrirlash | Har bir holatda versiya oshdi va oldingi tugma tasdiqni o'tkaza olmadi. |
| Qoralama yoki rad etilgan qoralamani nashrga olish | `get_approved_content_payload` nashrga tayyor matn qaytarmadi. |
| Begona foydalanuvchi buyruq yoki tugmani ishlatishi | Ruxsat berilmadi; yozuv holati o'zgarmadi. |
| Eskirgan Telegram tugmasini bosish | Tasdiq rad etildi, tashqi kanalga xabar yuborilmadi. |
| Migratsiyani qayta bajarish | 22-versiya bitta qoldi, mavjud vazifa ID raqami saqlandi. |

## Mahalliy tekshiruvlar

- Avtomatik sinovlar: **189 ta o‘tdi**.
- Ruff: xatosiz.
- Bandit: muammo topilmadi.
- `py_compile`: xatosiz.
- `pip-audit` ushbu tekshiruvda tarmoq javobini kutgani uchun yakunlanmadi; bog'liqlik fayllariga o'zgartirish kiritilmadi.

Sinovlar vaqtinchalik SQLite bazasida va soxta Telegram mijozida o'tkazildi. Haqiqiy Telegram kanali yoki boshqa platformaga xabar yuborilmadi. Bu darsda nashr adapteri ulanmagan: `approved` holati faqat ayni tasdiqlangan nusxaning kelgusi nashr oqimiga ruxsatini bildiradi. Asosiy `data/lifeos.db` bazasida 22-migratsiya ilova ishga tushib bazani boshlaganda qo'llanadi.
