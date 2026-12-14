# W07-L01 router sinov natijalari

Sana: 2026-12-12

## Avtomatik sinovlar

`tests/test_ai_router.py` dagi 12 ta sinov muvaffaqiyatli o'tdi. Tashqi xizmatlar soxta adapterlar va soxta HTTP javobi bilan taqlid qilindi; haqiqiy API kaliti bilan so'rov yuborilmadi.

- Gemini dagi `503` uzilishi ochiq matn va alohida rozilik bo'lgandagina OpenAI ga o'tdi.
- Maxfiy tasniflangan matn OpenAI ga yuborilmadi. Ikkilamchi provayderga yuborish roziligi bo'lmasa ham zaxira chaqirilmadi.
- Kalitsiz yoki SDK si mavjud bo'lmagan provayder faol tanlovdan chiqarildi. Ochiq matnli so'rov faqat faol va rozilik berilgan zaxira provayderga yo'naltirildi.
- Kalitsiz ikkilamchi provayder Gemini uzilganda chaqirilmadi; ruxsatli zaxira topilmagani egasiga xavfsiz xato bilan qaytdi.
- OpenAI uchun 20 soniyalik kutish, kirish belgisi, chiqish tokeni va xarajat chegaralari tekshirildi. Ko'p baytli o'zbek matnning xarajati UTF-8 baytlari bo'yicha ehtiyotkor yuqori chegara bilan hisoblanadi.
- OpenAI javobi, token sarfi va so'rov vaqti `llm_usage_log` ga yozildi; prompt, javob matni va API kaliti yozuvga kiritilmadi.
- Gemini Flash model zanjiridagi urinishlar alohida qayd etildi; maxfiy so'rov matni jurnalda yo'qligi tekshirildi.
- Muharrir yoki terminaldan qo'lda import qilingan javob `manual_import` provayderi sifatida alohida qayd etildi.

Tekshiruv buyruqlari:

- `python -m pytest -q tests/test_ai_router.py`: 12 ta sinov muvaffaqiyatli.
- Butun loyiha bo'yicha `python -m pytest -q`: 106 ta sinov muvaffaqiyatli.
- `python -m py_compile ai_router.py ai_planner.py database.py telegram_bot.py ai_brain.py google_docs_auth.py google_docs_notes.py media_ingest.py topic_manager.py daily_reminder.py run_reminder_scheduled.py backup_database.py`: xatosiz.
- `python -m pip check`: bog'liqliklar orasida muammo topilmadi.

## Jonli provayder sinovi

Ushbu tekshiruvda haqiqiy Gemini yoki OpenAI API chaqiruvi bajarilmadi. Shu sababli API kalitining ishlashi, hisobga model ruxsati, haqiqiy provayder javobi va hisob-kitob tasdiqlanmagan. Avtomatik sinovdagi ikkinchi provayder javobi taqlid qilingan.

Egasi faqat oshkor qilishga ruxsatli qisqa matn bilan jonli OpenAI chaqiruvini o'zi boshlashi mumkin:

1. `.env` da `OPENAI_API_KEY` ni sozlang va `AI_OPENAI_OPEN_TEXT_ENABLED=true` qiling. Kalitni terminalga yoki chatga yozmang.
2. `python ai_router.py --test-openai` buyrug'ini bajaring.
3. Maxfiy material o'rniga ommaviy test jumlasini kiriting va yuborishga ruxsat berishda `OPENAI` deb yozing.
4. Natija va model nomini tekshiring. So'rov matni va kalit logga yoki `llm_usage_log` jadvaliga yozilmasligi kerak.

Gemini asosiy provayderining uzilishini zaxira oqimi bilan tekshirish `tests/test_ai_router.py` da soxta `503` javobi orqali bajariladi. Bu sinov haqiqiy uzilish yoki haqiqiy OpenAI javobi deb belgilanmaydi.

## Ma'lumot ruxsati

OpenAI adapteri faqat matn, `open` tasnifi, `.env` dagi umumiy yoqish sozlamasi va har bir so'rovdagi alohida rozilik bo'lganda ishlaydi. Shaxsiy vazifa, profil, foydalanuvchi qaydi, rasm, PDF, audio va video OpenAI ga uzatilmaydi. `store=false` API javobini odatiy javob omborida saqlashni o'chiradi, ammo xizmatning barcha nazorat jurnallari uchun saqlash muddati yo'q degani emas. Shu sababli ikkinchi provayderga faqat oshkor qilishga ruxsatli ochiq matn yuboriladi.
