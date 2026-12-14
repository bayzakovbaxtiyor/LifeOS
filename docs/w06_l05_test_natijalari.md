# W06-L05 sinov natijalari

Sana: 2026-12-11

## Avtomatik sinovlar

Sinovlar loyiha ichidagi vaqtinchalik SQLite bazasi, sun'iy rasm va ikki sahifali PDF, MP4 ko'rinishidagi sinov baytlari hamda soxta Gemini, Telegram va Google Docs javoblari bilan bajarildi. Asosiy `data/lifeos.db` o'zgartirilmadi.

- Butun pytest to'plami: 84 ta sinov muvaffaqiyatli o'tdi.
- `python -m py_compile database.py ai_planner.py ai_brain.py google_docs_notes.py media_ingest.py telegram_bot.py daily_reminder.py run_reminder_scheduled.py`: xatosiz.
- `python -m pip check`: bog'liqliklar orasida muammo topilmadi.
- Rasm, ikki sahifali PDF, 75 soniyalik video metama'lumoti va vaqt belgili transkript qabul hamda format tekshiruvlaridan o'tdi.
- PDF sahifa dalili, video yoki transkript vaqt belgisi va manba ichidagi matn bilan dalil mosligi tekshirildi; noto'g'ri sahifa dalili rad etildi.
- Mahalliy vaqtinchalik media fayli muvaffaqiyatli va xatoli yakunda tozalandi.
- Soxta Gemini Files API da video yuklash, `ACTIVE` holatiga o'tish, konspekt so'rovi va video faylini muvaffaqiyat hamda model xatosidan keyin o'chirish tekshirildi.
- Tasdiqdan oldingi bekor qilish Google Docs, AI Brain va Brain Vault ga yozuv yubormasligi tekshirildi.
- Tasdiqlashdan so'ng tanlangan manzillarga yozish, qayta bosilganda dublikat yozuv chiqmasligi va qoralamada barcha manzil yo'llari ko'rinishi tekshirildi.
- Ruxsatli forum topigidan kelgan manba va qoralama egasining shaxsiy chatiga borishi, guruhga qoralama chiqmasligi tekshirildi.

## Jonli xizmat sinovi

Bu ish davomida haqiqiy rasm, PDF yoki video Gemini ga yuborilmadi. Jonli Telegram forum, Gemini API va Google Docs yozuvi ham bajarilmadi. Shuning uchun haqiqiy MP4 mazmuni, egasining Telegram tasdiqlashi, Google hujjatga yozilishi va jonli video ishlov vaqti hali tasdiqlanmagan.

Video ishlov vaqti `processing_ms` maydonida saqlanadi. U mahalliy media tekshiruvi, Gemini Files API ga yuklash va xizmat qayta ishlashini kutish, model tahlili hamda tashqi faylni o'chirish urinishini qamrab oladi. Telegram dan faylni yuklab olish vaqti hisobga kirmaydi. O'chirish API so'rovi muvaffaqiyatsiz bo'lsa, xato turi maxfiy qiymatlarsiz jurnallanadi; tashqi xizmatdagi o'chirishni tarmoq xatosi sharoitida kafolatlab bo'lmaydi.

Keyingi jonli qabul tekshiruvi uchun egasi shaxsiy chatda `/ingest` yuborib, foydalanishga ruxsatli rasm, ikki sahifali PDF va 10 daqiqadan qisqa MP4 ni alohida yuborishi kerak. Har bir qoralamada manba dalilini tekshirib, bekor qilish va tanlangan manzilga tasdiqli saqlash amallarini alohida sinash lozim.
