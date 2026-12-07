# LifeOS v1.2 reliz qaydi

## Holat

Reliz nomzodi `main` tarmog'iga `25b4825` topshiriq bilan yuborildi. Mahalliy integratsion tekshiruvlar va zaxiradan tiklash bajarildi. Egasining jonli Telegram buyruq oqimi hali tekshirilishi kerak; shu sabab yakuniy `v1.2` belgisi va GitHub relizi hozircha nashr qilinmagan.

## Sana va qamrov

- Tekshiruv sanasi: 2026-12-08, Toshkent vaqti.
- Qamrov: MOD-W05, universitet jadvali, akademik muddatlar, jadvalga mos reja, HEMIS fayl importi, imtihon tayyorgarligi, AI_Togaragi va Word hisoboti.
- Asosiy baza zaxirasi: `data/backups/lifeos_2026-12-08.db`.

## Mahalliy tekshiruvlar

- Sinovlar: `python -m pytest -q` — 46 ta muvaffaqiyatli.
- Python sintaksisi: barcha W05 modullari va boshqaruv skriptlari kompilyatsiyadan xatosiz o'tdi.
- Buyruqlar oqimi: vaqtinchalik bazada `/schedule`, `/deadlines`, `/plan`, tasdiqlash tugmasi va `/today` ketma-ketligi bajarildi. 09:00–10:20 dars band qoldi; 90 daqiqalik reja 10:20–11:50 ga joylashtirildi.
- Word hisoboti: sinov `.docx` fayli `python-docx` bilan o'qildi va Microsoft Word dasturida amalda ochildi. Bir sahifali hujjatda titul, fan, mavzu, talaba maydoni, sana va maqsad bo'limlari ko'rindi.
- Asosiy baza zaxirasi: `backup_database.py` `data/backups/lifeos_2026-12-08.db` faylini yaratdi. Asosiy baza va tiklangan nusxa yaxlitlik tekshiruvidan o'tdi; vazifalar soni 7 va mazmuni bir xil.
- Asosiy baza holati: zaxira olingan paytda unda akademik jadvallar yo'q edi. Shu sabab dars va muddatni tiklash sinovi alohida vaqtinchalik bazada o'tkazildi.
- Alohida tiklash sinovi: vaqtinchalik bazadan zaxira olindi, haqiqiy yo'llar bilan `backup_database.py --restore ... --to ...` ishga tushirildi. Tiklangan bazada 1 dars va 1 muddat o'qildi; ikkalasi ham manba bazadagi yozuvlarga to'liq mos keldi.
- Oqim uzilishi: HEMIS so'rovi xato berishi taqlid qilindi. Mahalliy jadval va muddatlar o'qildi, reja dars vaqtiga to'qnashmadi.

## Tashqi ulanishlar

| Ulanish | Sinov turi va sana | Natija va ochiq band |
| --- | --- | --- |
| Telegram Bot API | `getMe`, 2026-12-08 00:13, Toshkent vaqti | HTTP 200; bot tokeni ishladi. Eganing Telegram oynasidagi `/schedule` → `/plan` → tasdiq → `/today` jonli oqimi hali kutilyapti. |
| Gemini | Model ro'yxati va LifeOS JSON zaxira oqimi, 2026-12-08 | Haqiqiy JSON so'rovi `gemini-3.5-flash-lite` modelida muvaffaqiyatli tugadi. Oldingi urinishlarda `gemini-3.5-flash` 504, `gemini-2.5-flash` 404 qaytardi; zaxira modelga o'tish ishladi. |
| HEMIS | Fayl importi sinovlari, 2026-12-08 | Namuna JSON importi va uzilish holati tekshirildi. Jonli HEMIS API yoki OTM eksport formati tasdiqlanmagan; jonli so'rov bajarilmadi. |

## Maxfiy fayllar

`.env`, SQLite bazalari, zaxira fayllari va hisobotlar `.gitignore` bilan gitdan chetda. `data/daily_plan.txt` va `data/profil.json` relizga kiritilmaydi, chunki ular foydalanuvchi ma'lumotlarini saqlaydi.

## Relizni yakunlash uchun qolgan ish

Ega o'z Telegram akkauntidan `/schedule`, `/plan` yuborib, taklifni tasdiqlasin va `/today` bilan natijani tekshirsin. Sana va haqiqiy natijani yuqoridagi ulanishlar jadvaliga kiritgach, `v1.2` belgisi va GitHub relizini yakunlash mumkin.
