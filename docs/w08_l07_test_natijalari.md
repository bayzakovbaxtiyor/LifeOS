# W08-L07 integratsion sinovi va v1.5 reliz qaydi

## Sinov holati

- Sana: 2026-12-14, Toshkent vaqti.
- Sinov turi: vaqtinchalik SQLite baza, soxta Telegram bot va avtomatik sinovlar.
- Haqiqiy Telegram, Gemini yoki tashqi xizmatga ulanish bajarilmadi. Ushbu natija jonli ishlashni tasdiqlamaydi.
- Ko'zlangan reliz tegi: `v1.5`. Ushbu qayd avtomatik sinov dalillarini jamlaydi; jonli ulanishlarni tasdiqlamaydi.

## Shaxsiy sohalar bo'yicha bir haftalik sinov

Sinov haftasi 2026-12-08 dan 2026-12-14 gacha deb olindi. Yozuvlar vaqtinchalik bazaga kiritildi va buyruqlar natijalari jadvaldagi qiymatlar bilan solishtirildi.

| Buyruq | Sinovdagi asosiy natija | Qo'lda kutilgan qiymat | Holat |
| --- | --- | --- | --- |
| `/trade_stats demo` | 1 ta demo, 1 ta yutuq, yutuqlar ulushi 100,0 foiz, foydali natija +2 R | Bitta musbat natija: 1/1 va +2 R. Zarar yo'q, shuning uchun foyda omili aniqlanmaydi. | Mos |
| `/live_check` | Kuzatuv oynasida savdo jurnalidan dalil topildi; foyda omili uchun ma'lumot yetarli emas deb chiqdi | Yagona +2 R bitimda zarar yig'indisi nol, demak foyda omili hisoblanmaydi. | Mos |
| `/lang en` | Inglizcha yozish mashqi 25 daqiqa bo'lib ko'rindi | Haftada 1 mashq va 25 daqiqa | Mos |
| `/wat` | Germaniya Work and Travel 2027 bosqichini ko'rsatdi | Egaga tegishli bitta ochiq bosqich | Mos |
| `/yhq_quiz 2` | Egasi uchun ikki savolli sinov boshlandi | Buyruq sinovni egasining shaxsiy chatida boshlashi kerak | Mos |
| `/review` | Demo 1 ta, ingliz tili 1/25 daqiqa, WAT 1 band, YHQ 2 javobdan 1 to'g'ri va 1 xato, sport 30 daqiqa | Manba jadvallaridagi yozuvlar bilan bir xil | Mos |

Sinov uchun haftaga kiritilgan sana va vaqt Toshkent sanasiga aylantirildi. Nemis tilidagi 2026-12-07 mashqi davrdan tashqarida bo'lgani uchun haftalik yig'indiga kirmadi. Boshqa foydalanuvchining WAT bosqichi va YHQ javobi ham `owner_id` filtri bilan egasining `/review` ma'lumotidan chiqarildi.

## Bo'sh soha sinovi

Sinov ikkinchi marta ingliz tili mashqisiz bajarildi. Hisobotda `Ingliz tili: qayd yo'q` chiqdi. Savdo +2 R, WAT dagi bitta ochiq bosqich, YHQ 2 javobdan 1 to'g'ri/1 xato va sport 30 daqiqa bo'lib qoldi. Bo'sh til bo'limi boshqa sohalarning natijasini o'zgartirmadi.

AI ga savdo, til, WAT va YHQ jadvallarining xom qatorlari berilmadi; tekshirilgan yig'indilar uzatildi. YHQ savol matni va tanlangan javob AI ma'lumotiga kirmaydi. Mutolaa nomlari, kunlik salomatlik qaydlari, charchoq bahosi va ekran vaqti ham AI ma'lumotiga qo'shilmaydi.

## Tasdiqlangan hisobotni qayta ochish

Vaqtinchalik bazadagi tasdiqlangan haftalik tahlil `/review 2026-12-14` buyrug'i bilan qayta ochildi. Bot arxivdagi matnni ko'rsatdi, yangi so'rov boshlamadi va tasdiqlangan yozuvni qayta hisoblamadi.

## Tekshiruvlar

- `.venv` ichidagi `pytest`: 179 ta sinov o'tdi.
- Ruff: o'tdi.
- Bandit: topilma yo'q.
- pip-audit: ma'lum zaiflik topilmadi.
- O'zgartirilgan Python modullari va integratsion sinov `py_compile` dan o'tdi.
- `git diff --check` va `git diff --cached --check`: xato topilmadi; Git LF/CRLF bo'yicha ogohlantirish chiqardi.

## Sinov chegaralari

Bu avtomatik sinovda haqiqiy Telegram akkaunti, Gemini kaliti, Google Docs hujjati, HEMIS portali yoki tashqi kurs manbasi ishlatilmadi. Buyruq oqimlari soxta Telegram obyektlari bilan tekshirildi. Jonli tekshiruvlar egasi amalda bajarganidan keyingina alohida qayd etiladi.
