# HEMIS ma'lumotlarini xavfsiz import qilish

## Manba tekshiruvi

Manbalar 2026-12-07 kuni ko'rib chiqildi.

- [HEMIS rasmiy sayti](https://hemis.uz/) talaba xizmatlari orasida dars jadvali va fanlar bo'yicha topshiriq muddatlarini sanaydi. Bu imkoniyatlar borligini tasdiqlaydi, ammo LifeOS ishlatishi mumkin bo'lgan talaba eksport faylining aniq ustunlari yoki ruxsat etilgan talaba API sini ko'rsatmaydi.
- [HEMIS_University rasmiy yo'riqnoma kanali](https://t.me/s/hemis_university?after=522) jadval uchun schedule-list va nazorat jadvali uchun exam-list API funksiyalarini tilga oladi. Shu ko'rsatmada HEMIS instansiyasiga qarab /rest/docs sahifasi borligi, API User roli va administrator yaratadigan token zarurligi aytilgan. Bu OTM xodimlari yoki ma'muri vakolatiga bog'liq integratsiyadir; talaba akkauntiga API huquqi borligini anglatmaydi.
- Yo'riqnoma misolida Guliston davlat universiteti instansiyasining API hujjatlari berilgan. Bu manzil boshqa OTM uchun ishlatilmaydi va LifeOS undan so'rov yubormaydi.
- Ko'rilgan ochiq materialda talaba API si orqali topshiriq muddatlarini olish yo'li tasdiqlanmadi. HEMIS sayti topshiriqlarni talaba ko'rishini tasdiqlaydi, ammo API yoki eksportning umumiy formati ma'lum emas.

**Holat:** HEMIS jonli ulanish tasdiqlanmagan va bu ishda so'rov yuborilmagan. HEMIS paroli, API tokeni yoki sessiya ma'lumoti so'ralmaydi va saqlanmaydi. Joriy sinov LifeOS uchun belgilangan namunaviy JSON formatida amalga oshiriladi. Bu rasmiy OTM eksportining o'zi emas. Aniq OTM eksporti mavjud bo'lgach, shu faylni o'qiydigan moslashtirgich va uning namunali fayli qo'shilishi kerak.

## LifeOS import fayli

Namunaviy fayl: data/samples/hemis_export_sample.json. U faqat sinov yozuvlarini o'z ichiga oladi. Sinov bazasiga import qilish:

    python hemis_sync.py --file data/samples/hemis_export_sample.json --database data/lifeos_test.db

Yoki Telegram egasining shaxsiy chatida /hemis_sync buyrug'ini yuborib, JSON faylni keyingi xabar sifatida jo'nating. Fayl 2 MB dan kichik bo'lishi kerak. Bot faylni xotirada tekshiradi; nusxasini diskka yozmaydi. Bekor qilish uchun /cancel yuboring.

Fayl UTF-8 kodlangan JSON bo'lib, aynan quyidagi yuqori qatlam maydonlarini o'z ichiga oladi:

- format — lifeos-hemis-json;
- version — 1;
- source — OTM uchun o'zgarmas key va ko'rsatiladigan name;
- schedule — darslar ro'yxati;
- deadlines — topshiriqlar ro'yxati.

Schedule yozuvida weekday (1 dushanba, 7 yakshanba), start_time, end_time, subject, lesson_type va valid_from majburiy. Room va valid_until ixtiyoriy.

Topshiriqda subject, title va haqiqiy due_date (YYYY-MM-DD) majburiy; due_time ixtiyoriy.

Har bir yozuvda tashqi tizimdan olingan barqaror external_id bo'lishi ma'qul. U mavjud bo'lmasa, identity ichida yozuv o'zgarganda ham saqlanadigan manba maydonlarini bering. Masalan, dars uchun fan kodi, guruh kodi, mashg'ulot kodi va semestr kodi; topshiriq uchun fan kodi va topshiriq kodi. Jadval va muddat vaqti, xona, sana yoki sarlavha o'zgarishi mumkin, shuning uchun ularni identity tarkibiga kiritmang.

Identity maydonlari nomi va qiymatidan tartiblangan barmoq izi olinadi. Shuning uchun bir xil identity va manba keyi qayta kelganda yozuv takrorlanmaydi; vaqt yoki muddat o'zgarsa mavjud ID bilan qator yangilanadi. Bir fayl ichida kalit takrorlansa, identity yo'q bo'lsa yoki JSON qisman/buzuq bo'lsa, import butunlay to'xtaydi. Faylning hech bir qatori yozilmagani uchun avvalgi jadval va muddatlar saqlanadi. Xato xabari ro'yxat turi va qator raqamini ko'rsatadi, yozuv mazmunini jurnalga yozmaydi.

Import faqat faylda bor yozuvlarni qo'shadi yoki yangilaydi. Faylda yo'q qolgan yozuvlarni o'chirmaydi. Har bir import muvaffaqiyatli bo'lgach jadval va muddat o'zgarishlari hamda sinxron holati bitta SQLite tranzaksiyasida saqlanadi. Import natijasi qo'shilgan, yangilangan va o'zgarmagan qatorlar sonini ko'rsatadi.

## Holat va xavfsizlik

Sinxronlash jadvalida oxirgi muvaffaqiyatli fayl importining vaqti, manba kaliti, natija sonlari hamda jonli tekshiruv holati alohida saqlanadi. /schedule javobida oxirgi import vaqti va “Jonli HEMIS tekshiruvi o'tkazilmagan” holati chiqadi. Namunaviy faylni muvaffaqiyatli import qilish HEMIS bilan jonli ulanishni tasdiqlamaydi.

Fayl importida API chaqirig'i bo'lmaydi. Kelajakda OTM tasdiqlagan jonli API ulansa, token faqat mahalliy .env sozlamasidan olinishi, so'rov va javob kutish vaqti chegaralanishi, qayta urinish soni cheklanishi va avval butun javob tekshirilib keyin bitta tranzaksiyada saqlanishi shart. Talaba parolini so'rash yoki brauzer sessiyasini taqlid qilish ushbu import usulining bir qismi emas.
