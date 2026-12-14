# W06-L07 integratsion sinov natijalari

Sana: 2026-12-11

## Avtomatik sinovlar

Sinovlar loyiha virtual muhitidagi vaqtinchalik SQLite bazalari, soxta Telegram botlari va taqlid qilingan tashqi xizmatlar bilan bajarildi. Asosiy `data/lifeos.db` ga sinov ma'lumoti kiritilmadi.

| Oqim | Avtomatik natija | Sinov chegarasi |
| --- | --- | --- |
| Ikki fan topigi | Muvaffaqiyatli. Ikki topikdan kelgan javoblar o'z topiklariga qaytarildi. | Forum guruhi va Telegram API soxta bot bilan taqlid qilindi. |
| Ovoz qaydi | Muvaffaqiyatli. Transkript tahrirlandi, ikki marta tasdiqlashda hujjatga bitta yozuv qo'shildi. | Ovoz va Google Docs tashqi xizmatlari jonli chaqirilmadi. |
| Rasm va ikki sahifali PDF | Muvaffaqiyatli. Rasm yo'li hamda ikki sahifali PDF dan manbali qoralama tekshirildi. | Rasm baytlari sun'iy sinov ma'lumoti; PDF vaqtinchalik test hujjati. Gemini ga yuborilmadi. |
| Tasdiq, tahrir va bekor qilish | Muvaffaqiyatli. Tasdiqdan oldin saqlash bo'lmadi; bekor qilish tanlangan manzillarni o'zgartirmadi; qayta tasdiq dublikat yaratmadi. | Telegram tugmalari va Docs yozuvi taqlid qilindi. |
| Google Docs xatosi | Muvaffaqiyatli. Yozuvdan oldingi va yozuvdan keyingi ulanish uzilishi, hujjatdan yozuv raqamini topish va xavfsiz qayta urinish tekshirildi. | Xatolar soxta Docs xizmatida keltirib chiqarildi; haqiqiy Google ruxsati sinovdan o'tmadi. |
| `/brain` | Muvaffaqiyatli. Tasdiqlangan tushuncha manbasi bilan qidirildi; bekor qilingan qoralama saqlanmadi. | Vaqtinchalik SQLite va soxta Telegram bot ishlatildi. |
| `/recall` | Muvaffaqiyatli. Muddati kelgan mavzu chiqarildi, javob bahosi saqlandi, bir xil tugmani qayta bosish hisoblagichni o'zgartirmadi. | Vaqtinchalik SQLite va soxta Telegram bot ishlatildi. |
| Vazifa topigini yopish | Muvaffaqiyatli. `/done` dan keyingi tasdiq topikni yopdi va havolani saqladi; bekor qilish topikni ochiq qoldirdi. | Telegram forum amali soxta botda taqlid qilindi. |
| Vaqtinchalik media | Muvaffaqiyatli. Mahalliy fayl muvaffaqiyatli va xatoli yakunda o'chirildi. | Mahalliy test papkasi ishlatildi; Gemini Files API jonli tekshirilmadi. |

2026-12-11 dagi yakuniy loyiha tekshiruvi:

- `python -m pytest -q`: 94 ta sinov muvaffaqiyatli o'tdi.
- `python -m py_compile database.py ai_planner.py ai_brain.py google_docs_auth.py google_docs_notes.py media_ingest.py topic_manager.py telegram_bot.py daily_reminder.py run_reminder_scheduled.py backup_database.py`: xatosiz.
- `python -m pip check`: bog'liqliklar orasida muammo topilmadi.

## Jonli xizmat tekshiruvi

Ushbu W06-L07 tekshiruvida egasining haqiqiy Telegram akkauntida forum va shaxsiy chat sinovi, Gemini ga haqiqiy ovoz, rasm yoki PDF yuborish, hamda tanlangan Google Docs hujjatiga yozish bajarilmadi. Shu sababli bu bo'limda jonli sinalgan band yo'q. Avtomatik sinov natijalari xizmatga kirish yoki foydalanuvchi qurilmasidagi xabar yetkazilishini tasdiqlamaydi.

Jonli qabulni belgilashdan oldin egasi quyidagilarni amalda tekshiradi va sana hamda natijani shu qaydga qo'shadi:

1. Ruxsat etilgan forum guruhida ikki fan topigini ulang, har biriga alohida xabar yuboring va javoblar aralashmaganini tekshiring.
2. Botning shaxsiy chatida ovozli qayd, rasm va ikki sahifali PDF yuboring. Har bir qoralamani ko'rib chiqing, bittasini tahrirlang va tasdiqlang, bittasini bekor qiling. Tanlangan Google Docs hujjatida faqat tasdiqlangan qayd bir marta paydo bo'lganini tekshiring.
3. `/brain` bilan manba ko'rsatilgan tushunchani qidiring. `/recall` da javobni ochib baholang, eski tugmani qayta bosganda hisob o'zgarmaganini tekshiring.
4. Ochiq vazifada `/done ID` yuboring. Topikni yopishni tasdiqlab havola va tarix saqlanganini; keyingi alohida sinovda bekor qilish topikni ochiq qoldirishini tekshiring.
5. Mahalliy vaqtinchalik media papkasida sinovdan keyin fayl qolmaganini tekshiring. Docs yoki Gemini da xato yuz bersa, xavfsiz xabar ko'rsatilishi, maxfiy qiymat logga chiqmasligi va dublikat yozuv bo'lmasligini qayd qiling.

Jonli sinovda qoralama ichida hujjat ID si yoki boshqa maxfiy ma'lumotni umumiy forumga yubormang. Sinov natijasiga Telegram xabari, hujjat yoki qaydning maxfiy mazmunini emas, faqat sanani va muvaffaqiyat yoki xato holatini yozing.

## v1.3 reliz holati

Tekshiruv boshlanganda faol tarmoq `main`, oxirgi commit `2ce9e06` edi; `v1.3` tegi topilmadi. W06 o'zgarishlari ishchi nusxada commit qilinmagan. Hech qanday commit, teg yoki GitHub yuborishi bajarilmadi. Jonli xizmat tekshiruvi yakunlanmagani uchun v1.3 hozir avtomatik sinovlardan o'tgan mahalliy reliz nomzodi holatida; jonli qabul qilingan reliz deb belgilanmagan.
