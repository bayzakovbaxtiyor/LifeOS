# W06-L06 sinov natijalari

Sana: 2026-12-11

## Avtomatik sinovlar

- W06-L06 uchun 10 ta alohida sinov muvaffaqiyatli o'tdi.
- Butun loyiha bo'yicha `pytest`: 94 ta sinov muvaffaqiyatli o'tdi.
- Loyiha modullarining `py_compile` tekshiruvi xatosiz tugadi.
- `pip check` bog'liqliklar orasida muammo topmadi.
- Eski bazadagi bilim tuguni migratsiyadan keyin o'zgarmas ID sini saqlashi, ertangi sanaga belgilanishi va takror migratsiyada dublikat bo'lmasligi tekshirildi.
- Bugun muddati kelgan ikki mavzu ro'yxatga kirdi, ertangi mavzu chiqarilmadi. Natija uchta mavzu bilan cheklandi.
- To'g'ri javoblar uchun keyingi sanalar 3, 7 va 21 kun oraliqlarida hisoblandi. Xato javob hisoblagichni nolga tushirib, ertangi kunga belgiladi.
- Bir xil javob tugmasi takror bosilganda faqat bitta natija saqlanib, hisoblagich o'zgarmadi.
- Soxta Telegram botda `/recall` mavzu kartalari, javobni ochish, baholash va begona foydalanuvchini rad etish tekshirildi.

Sinovlarda vaqtinchalik SQLite bazalari va soxta Telegram bot ishlatildi. Asosiy `data/lifeos.db` fayliga sinov yozuvlari qo'shilmadi.

## Jonli Telegram tekshiruvi

Bu bosqichda haqiqiy Telegram bot ishga tushirilmadi va egasining akkauntida tugmalar bosilmadi. Shu sababli avtomatik sinov natijalari jonli xabar yetib borishi yoki haqiqiy inline tugma ishlashini tasdiqlamaydi. Jonli qabul uchun botni ishga tushirib, egasining shaxsiy chatida `/recall` yuboring; mavzu javobini oching, to'g'ri yoki xato deb belgilang va qayta bosganda hisoblagich o'zgarmasligini tekshiring.
