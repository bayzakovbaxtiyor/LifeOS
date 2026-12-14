# W08-L02 sinov natijalari

## Qamrov

2026-12-14 kuni demo va backtest o'quv intizomini besh mezon bo'yicha baholash tekshirildi. Mezonlar: strategiya hujjati manbasi, backtest soni, demo davri va foyda omili, risk qoidalariga rioya foizi hamda intizom foizi. Chegaralar va kuzatuv oynasi egasi kiritgan qoralama sifatida saqlanadi, faqat egasining tasdig'idan keyin qo'llanadi.

## Tekshiruvlar

| Tekshiruv | Natija |
| --- | --- |
| Python sintaksisi | `database.py`, `telegram_bot.py` va `live_check.py` xatosiz kompilyatsiya qilindi. |
| Ruff | `ruff check .` barcha qoidalarni o'tkazdi. |
| Bandit | `bandit -q -r . -c pyproject.toml` topilmasiz yakunlandi. |
| W08-L02, savdo jurnali va migratsiya sinovlari | 25 ta sinov o'tdi. |
| To'liq loyiha sinovlari | 147 ta sinov o'tdi. |
| Kirill yozuvi tekshiruvi | O'zgartirilgan kod va hujjatlarda kirill belgisi topilmadi. |
| `git diff --check` | Bo'shliq yoki yamoq xatosi topilmadi. |

## Qabul mezonlari

- Barcha besh mezon chegaraga yetgan namuna `Bajarildi` holatini berdi; hisobot har mezon uchun chegara, kuzatilgan qiymat, `trade_journal` ID manbasi va izohni ko'rsatdi.
- Chegaradan past backtest soni, demo davri, foyda omili va intizom foizi `Chegaradan past` deb belgilandi.
- Risk qoidasi belgisi noma'lum yozuv hamda demo yozuvlarida zarar bo'lmagan holat tegishli mezonlarda `Ma'lumot yetarli emas` berdi.
- `-` bilan qoldirilgan chegara `Chegara belgilanmagan` holatida qoldi; mavjud kuzatuv qiymatlari borligi mezonni bajarilgan deb belgilamadi.
- Kuzatuv oynasi Asia/Tashkent sanasida hisoblandi. Tasdiqlash tugmasi egadan boshqa akkauntda rad etildi. Hisobot SQLite ga o'quv natijasi sifatida saqlandi.
- Hisobotning barcha mezonlari bajarilgan holatda ham natija savdo ruxsati yoki tavsiyasi emas. Brokerga ulanish, buyurtma yuborish va AI savdo signali qo'shilmadi.

## Mahalliy sinov bazasi

Sinov izolyatsiyasidagi muammo tufayli dastlabki avtomatik sinovlardan olti ta aniq namunaviy savdo yozuvi va bitta mezon qoralamasi asosiy mahalliy bazaga tushgan edi. Ular sinovga xos maydonlar va vaqt tamg'alari bo'yicha topilib olib tashlandi; keyingi sinovlar vaqtinchalik bazaga aniq yo'naltirildi. Yakuniy o'qish tekshiruvida shu namunaviy yozuvlar va qoralama soni nol bo'ldi. Mahalliy baza sxemasi 16-migratsiyagacha yangilangan.

## Jonli xizmat holati

Telegram botga jonli xabar yuborilmadi. Gemini, broker yoki savdo platformasiga so'rov yuborilmadi. Telegram tasdiqlash oqimi taqlid qilingan bot sinovida tekshirildi. Jonli ulanish natijasi mavjud emas.

Git commit yoki push bajarilmadi.
