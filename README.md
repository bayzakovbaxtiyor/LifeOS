# LifeOS — Vazifalar boshqaruvi va sun'iy intellekt yordamchisi

LifeOS kunlik vazifalarni Telegram bot va terminal orqali boshqaradi. Sun'iy intellekt rejalashtiruvchisi bajarilmagan vazifalardan kunlik reja tuzadi.

## Asosiy imkoniyatlar

- Universitet jadvali, akademik muddatlar va imtihon tayyorgarligini egasining shaxsiy chatida yuritish.

- `/tasks`, `/add`, `/done`, `/edit` va `/del` buyruqlari orqali vazifalarni boshqarish.
- Har bir vazifa yonidagi tugmalar orqali holatini almashtirish, tahrirlash va o'chirish.
- Vazifani ro'yxatdagi o'rni bilan emas, o'zgarmas ID raqami bilan boshqarish.
- Vazifaga 1-3 oralig'ida ustuvorlik va tugash muddatini berish.
- Vazifalarni `data/lifeos.db` SQLite bazasida saqlash.
- Barcha SQL amallarini `database.py` modulidan bajarish.
- Bazaning bandligi yoki fayl manzili xatosida tushunarli xabar berish.
- `/plan` orqali muddat, ustuvorlik va bo'sh vaqtga qarab Top-3 reja taklifi olish.
- Rejani tasdiqlash yoki boshqa variant so'rash; tasdiqlanmagan taklif bazaga yozilmaydi.
- `/progress` orqali bazadagi bajarilgan va jami vazifalardan hisoblangan haqiqiy progressni ko'rish.
- `/note` orqali kun yakuni qaydini, to'siqlarni, g'oyalarni va bajarilmagan vazifalar sabablarini saqlash.
- `/review` orqali oxirgi 7 kunni besh savol asosida ko'rib chiqish, AI xulosasini tekshirish va tasdiqlash. `/review YYYY-MM-DD` saqlangan haftalik tahlilni o'sha tugash sanasi bilan qayta ochadi.
- `/reminder on` va `/reminder off` orqali faqat bot egasiga tonggi eslatmani boshqarish.
- `/task_topic ID` orqali egaga tegishli vazifa uchun bitta forum topigi ochish va `/done ID` dan keyin tasdiq bilan yopish.
- `/learn` orqali tasdiqlanadigan bilim yozuvi tayyorlash, `/brain` orqali manbasi va bog'langan tushunchalari bilan izlash.
- `/tools` orqali vositalar reestrini va o'rnatish, Windows sinovi hamda LifeOS aloqasi dalillarini ko'rish.
- `/trade_log` va `/trade_stats` orqali faqat demo yoki backtest o'quv mashqlarini egaga xos jurnalda yuritish.

## Telegram buyruqlari

Akademik amallar faqat egasining shaxsiy chatida ishlaydi. Ular umumiy buyruqlar menyusiga qo'shilmaydi; egasiga alohida Telegram menyusi ko'rsatiladi.

Akademik buyruqlar: /schedule, /deadlines, /hemis_sync, /addclass, /editclass, /delclass, /adddeadline, /editdeadline, /donedeadline, /deldeadline, /exam, /exams, /addexam, /editexam, /doneexam, /delexam, /aitogaragi, /plan, /today, /busy, /addbusy, /delbusy.

Savdo o'quv jurnali buyruqlari: /trade_log va /trade_stats. Ular ommaviy bot rejimida ham faqat egasining shaxsiy chatida ishlaydi.

Amaliy ish hisoboti buyruqlari: /labreport va /labset. Ular ham faqat egasining shaxsiy chatida ishlaydi.

`/start` va `/help` amallarni uch guruhga ajratib ko'rsatadi. Telegram oynasidagi `/` menyusi bot ishga tushganda yangilanadi. Menyuni yangilash muvaffaqiyatsiz bo'lsa ham bot ishlashda davom etadi; buyruqlarni matn bilan yuborish mumkin.

1. **Vazifalar:** `/tasks`, `/add`, `/done`, `/edit`, `/del`, `/progress`.
2. **Kunlik reja va eslatma:** `/plan`, `/today`, `/reminder`. `/today` faqat tasdiqlangan bugungi rejani ko'rsatadi.
3. **Kun yakuni va haftalik tahlil:** `/note`, `/review`, `/cancel`. `/note` va `/review` faqat egasining shaxsiy chatida ishlaydi. `/cancel` davom etayotgan savol-javobni yoki haftalik tahlil qoralamasini bekor qiladi.

Shaxsiy chatdagi buyruqlar va tugmalar shaxsiy chat qoidalarini saqlaydi. Forum guruhida ular bazadagi shaxsiy vazifalarni ochmaydi; faqat egasi ruxsat bergan guruhdagi faol bog'langan fan topiklariga umumiy qabul javobi qaytariladi.

## Forum guruhi va fan topiklari

Telegram'da alohida forum superguruhi yarating va mavzularni yoqing. Botga shu guruhda topik xabarlarini ko'rish hamda topiklarni boshqarish huquqini bering. BotFather maxfiylik sozlamasini o'chirish talab qilinmaydi.

1. Egasining Telegram ID raqami `.env` dagi `ALLOWED_USER_ID` qiymatida musbat son bo'lib tursin.
2. Botni forum guruhiga qo'shing. Dastlab istalgan topik ichida egasi `/forumid` buyrug'ini qo'lda yuborsin. Bot forum ID raqamini shu topikda qaytaradi; menyuda forum buyruqlari ID sozlanib bot qayta ishga tushgach ko'rinadi.
3. `.env` dagi `ALLOWED_FORUM_CHAT_ID` qiymatiga shu manfiy ID raqamini yozib botni qayta ishga tushiring. ID sozlanmaguncha forumdagi topik amallari ishlamaydi.
4. `Matematika` topigida `/topic_bind Matematika` yuboring. Bog'lashni faqat `ALLOWED_USER_ID` egasi, sozlangan forum guruhining haqiqiy topigi ichida bajara oladi.
5. Shu topikka oddiy matn yuboring. Qisqa qabul javobi `message_thread_id` orqali aynan o'sha topikka yuboriladi. Boshqa fan topigiga boshqa javob yo'naltiriladi.
6. Bog'lanishni bekor qilish uchun shu topikda `/topic_unbind` yuboring. Qator bazada qoladi, ammo javob qaytmaydi.

`telegram_topics` jadvali `(chat_id, thread_id)` juftligini yagona saqlaydi. Fan nomi, topik turi, faol holat va bog'lagan egasining ID raqami qayd qilinadi. Boshqa foydalanuvchi, boshqa guruh va bog'lanmagan topikdan shaxsiy ma'lumot olinmaydi. Shaxsiy vazifa tugmalari guruh ichida ishlamaydi. Forum topiklariga yuborilgan oddiy matn avtomatik ravishda bilimlar bazasiga yozilmaydi.

### Vazifa topiklari

Ega bot bilan shaxsiy chatda `/task_topic 14` yuborsa, LifeOS #14 vazifa uchun forum topigi yaratadi va havolasini qaytaradi. Buyruqni takror yuborish yangi topik ochmaydi; avvalgi topik havolasi qaytadi. Vazifa ID si mavjud bo'lmasa bot xabar beradi. Bu buyruq hatto ommaviy sinov rejimida ham faqat `ALLOWED_USER_ID` egasiga ochiq.

`/done 14` vazifani bajarilgan deb belgilaganda, unga faol forum topigi bog'langan bo'lsa, bot egasidan topikni yopish yoki ochiq qoldirishni so'raydi. `Topikni yopish` tanlansa Telegram topikni yopadi, bazada `closed` holati va yopilish vaqti saqlanadi. Havola va topik ichidagi Telegram yozishmalari o'chirilmaydi, shuning uchun tarixni keyin ham ko'rish mumkin. `Ochiq qoldirish` tanlansa hech narsa yopilmaydi. Bot forum guruhida topiklarni boshqara olishi uchun unga `can_manage_topics` huquqini bering.

## AI Brain bilimlar bazasi

`/learn Fizika | Mayatnik | 3-ma'ruza` buyrug'i izoh so'raydi. Izoh yuborilgach, fan, tushuncha, manba va izoh qoralamasi chiqadi. Faqat `Tasdiqlab saqlash` tugmasi bosilganda yozuv SQLite ga saqlanadi; `/cancel` yoki qoralamadagi `Bekor qilish` tugmasi bazani o'zgartirmaydi.

`/brain mayatnik` nomi, izohi, fani va manbasidan qidiradi; natijada manba hamda bog'langan tushunchalar ko'rinadi. Ikki tushunchani bog'lash uchun `/brain link 1 | 2 | munosabat` yozing. Bilim tugunlari va aloqalari `knowledge_nodes` hamda `knowledge_edges` jadvallarida turadi. `knowledge_fts` FTS5 indeksi qo'shish, tahrirlash va o'chirishda avtomatik triggerlar bilan yangilanadi. Qoralama tasdiqlanmaguncha indeksga kirmaydi.

`/recall` egasining shaxsiy chatida bugun takrorlash muddati kelgan ko'pi bilan uch tushunchani chiqaradi. Har birida avval javobni yoddan eslab, `Javobni ko'rsatish` tugmasini bosib izoh bilan solishtiring; keyin `To'g'ri esladim` yoki `Xato, ertaga qaytar` deb belgilang. Yangi tasdiqlangan bilim ertangi kunga qo'yiladi. To'g'ri javobdan keyin oraliq 3, 7 va 21 kunga uzayadi; undan keyingi to'g'ri javoblar 21 kunlik oraliqni saqlaydi. Xato javob bosqich hisoblagichini nolga tushirib, ertangi kunga qaytaradi. Javob va navbatdagi sana SQLite da saqlanadi; bir xil tugmani qayta bosish hisoblagichni o'zgartirmaydi.

Migratsiya 10 eski bilim tugunlarining ID raqamlarini saqlab, ularni dastlab ertangi takrorlashga qo'yadi. Yangi yozuvlar ham tasdiqlangach ertangi kunga belgilanadi. Avtomatik va taqlid qilingan Telegram sinovlari [W06-L06 sinov qaydida](docs/w06_l06_test_natijalari.md) jamlangan.

## W07-L01 AI Router va provayder siyosati

`ai_router.py` matnli va multimodal so'rovlar uchun provayder, model, kutish muddati, xarajat va xavfsizlik qoidalarini bir joyda boshqaradi. `ai_planner.py` dagi reja, haftalik tahlil, ovoz va manbali media Gemini adapteri orqali shu routerdan o'tadi. Gemini matn, rasm, PDF, ovoz va video qabul qiladi; OpenAI adapteri hozircha faqat oddiy matnni qo'llaydi. JSON sxemali va shaxsiy so'rovlar OpenAI ga o'tkazilmaydi.

Ikkinchi provayder sifatida OpenAI Responses API tanlangan. Uni ishlatish uchun `.env` ga `OPENAI_API_KEY` va `OPENAI_MODEL` kiriting hamda faqat ochiq matn uchun `AI_OPENAI_OPEN_TEXT_ENABLED=true` ni belgilang. Har bir ikkilamchi yuborishda `RouterRequest` ichida `data_classification="open"` va `secondary_consent=True` bo'lishi ham shart. Sukut bo'yicha ikkilamchi yuborish o'chiq. Shaxsiy vazifa, profil, qayd, ovoz, rasm, PDF va video ma'lumotlari ikkilamchi provayderga o'tmaydi. Kaliti yo'q provayder `get_provider_capabilities()` natijasida faol emas deb ko'rsatiladi.

Faqat maxfiy bo'lmagan matnni ikkinchi provayderda qo'lda sinash uchun terminalda `python ai_router.py --test-openai` ni bajaring. Matnni kiriting va yuborishni tasdiqlash uchun `OPENAI` deb yozing. Sinov OpenAI ga bitta so'rov yuboradi; asosiy Gemini uzilishi va undan keyingi zaxira tanlovi avtomatik taqlid sinovlarida tekshiriladi. CLI kalit yoki matnni terminal jurnaliga yozmaydi. Muharrirda qo'lda olingan javobni tizimga uzatish uchun `ai_router.import_manual_response(...)` ishlatiladi; u `manual_import` provayderi sifatida alohida qayd etiladi.

Har bir Gemini model urinishi va OpenAI chaqiruvi `llm_usage_log` jadvaliga provayder, model, vazifa turi, javob vaqti, mavjud tokenlar, holat va taxminiy xarajatni yozadi. So'rov matni, javob matni, foydalanuvchi ID si va API kaliti yozilmaydi. Gemini SDK har model uchun bitta urinish qiladi; vaqtinchalik uzilishda ko'pi bilan to'rtta Flash model ketma-ket sinaladi. Gemini so'rovidan oldin `count_tokens` kirish hajmini hisoblaydi; JSON sxemasi, multimodal tafovut va qo'shimcha xizmat belgilariga 25 foizlik, kamida 128 tokenli zaxira qo'shiladi. Xarajat chegarasi to'rtta modelning hammasi to'liq javob qaytargan eng yuqori holat bo'yicha tekshiriladi. Dastlabki birlik narxlari million kirish tokeniga 1.50 AQSH dollari va million chiqish tokeniga 9.00 AQSH dollari; butun zanjir uchun standart chegara 0.50 AQSH dollari. `.env` da `AI_GEMINI_INPUT_USD_PER_MILLION`, `AI_GEMINI_OUTPUT_USD_PER_MILLION` va `AI_GEMINI_MAX_ESTIMATED_COST_USD` orqali moslang. Bu oldindan hisoblangan ehtiyotkor taxmin, provayder hisob-fakturasi uchun qat'iy kafolat emas; sanani va amaldagi model narxlarini [Google Gemini rasmiy narxlari](https://ai.google.dev/gemini-api/docs/pricing) hamda [token hisoblash hujjati](https://ai.google.dev/gemini-api/docs/tokens) sahifalarida qayta tekshiring.

OpenAI uchun kutish muddati 20 soniya, kirish matni 8000 belgigacha, javob 500 token bilan va taxminiy bitta so'rov xarajati 0.01 AQSH dollaridan oshmaydigan qilib cheklanadi. Xarajat oldindan UTF-8 baytlar sonini tokenlar uchun ehtiyotkor yuqori chegara deb olib hisoblanadi; yakuniy hisob emas. Narx modelga bog'liq va o'zgarishi mumkin; modelni almashtirganda `AI_OPENAI_INPUT_USD_PER_MILLION`, `AI_OPENAI_OUTPUT_USD_PER_MILLION` va chegara qiymatini yangilang. `gpt-6-luna` modeli va imkoniyatlarini OpenAI ning [rasmiy model katalogidan](https://developers.openai.com/api/docs/models/gpt-6-luna), narxni esa [amaldagi rasmiy narxlar sahifasidan](https://platform.openai.com/pricing) tekshiring. API so'rovi `store=false` bilan yuboriladi, lekin bu ma'lumotni saqlash va qayta ishlashning barcha turlarini o'chirmaydi: OpenAI ning [API ma'lumot nazorati qo'llanmasiga](https://developers.openai.com/api/docs/guides/your-data) ko'ra, odatiy suiiste'molni kuzatish jurnallarida ayrim so'rov mazmuni 30 kungacha qolishi mumkin. Shu sababli OpenAI ga faqat oshkor qilishga ruxsat berilgan ochiq matnni yuboring.

W07-L01 avtomatik tekshiruvlari va jonli ulanish holati [sinov qaydida](docs/w07_l01_router_test_natijalari.md) yuritiladi. Asosiy provayder uzilishi taqlid qilinib, ruxsat berilgan ochiq sinov matni zaxiraga o'tishi hamda maxfiy tasniflangan namuna ikkilamchi provayderga yuborilmasligi tekshiriladi.

## W07-L02 Telegram manbalar reestri

Migratsiya 12 Blueprintdagi `SRC-01` dan `SRC-18` gacha bo'lgan 18 ta yozuvni `channels_registry` jadvaliga kiritadi. Nomi, sohasi, Blueprintdagi kuzatuv rejimi va bog'langan maqsad qoidasi saqlanadi. Blueprintda aniq `@username` yoki `t.me` havolalari yo'q, shu sababli havolalar `aniqlanmagan` holatida qoladi. `verified_on` Blueprint metama'lumotlari qachon tekshirilganini bildiradi; kanal havolasi, kanal egasi yoki qayta ishlash huquqi tekshirilganini anglatmaydi.

Bot egasining shaxsiy chatidagi `/sources` buyrug'i asl havola, holat, platforma sharti manbasi, kontent egasi ruxsati manbasi va materialni olish usulini ko'rsatadi. `COURSE_INGEST`, `MONITOR_NEWS` va `CONDITIONAL_COURSE` qiymatlari Blueprintdagi rejalashtirilgan kuzatuv turini saqlaydi. Amaldagi `status` barcha kanallarda `catalog_only`; bot Telegram kanallariga ulanmaydi, post olmaydi va postlarni indekslamaydi. Platforma shartlari bilan kontent egasining ruxsati alohida maydonlarda qayd etiladi; Telegram shartlariga qarang: [Telegram kontent litsenziyasi](https://telegram.org/tos/content-licensing).

## W07-L03 Ruxsatli grant va yangilik dayjesti

`/digest` sukut bo'yicha faqat grantlarni ko'rsatadi. `/digest reklama`, `/digest yangilik` va `/digest barchasi` boshqa filtrlarni tanlaydi. Har yozuv sarlavha, asl e'lon havolasi, nashriyot, e'lon sanasi, topshirish muddati va ahamiyat sababini ko'rsatadi. Sana yoki muddat yo'q bo'lsa `ko‘rsatilmagan` deb chiqadi.

Ruxsatli materialni import qilish uchun avval `/digest_import ruxsat` yuboring, so'ng bir megabaytgacha JSON fayl jo'nating. Bu amal egasining faylni qayta ishlashga ruxsati borligini tasdiqlashidir; amalda ruxsatingiz bo'lgan materialnigina kiriting. Manba turi `official_page`, `official_feed` yoki `owner_file` bo'lishi kerak. Rasmiy sahifa uchun faqat qo'lda ajratilgan metama'lumot, rasmiy tasma uchun oldindan olingan tasma eksporti, mahalliy fayl uchun esa egasi bergan fayl qabul qilinadi. Bu import vositasi internetdan sahifa olmaydi va `ai_router` ni chaqirmaydi. Telegram postlari yoki Telegram havolalari dayjest importida rad etiladi.

JSON tuzilmasining qisqa namunasi:

```json
{
  "schema_version": 1,
  "source": {
    "source_key": "nashriyot-grantlar-2026",
    "source_kind": "owner_file",
    "publisher": "Nashriyot nomi",
    "original_url": null,
    "platform_permission_status": "not_applicable",
    "platform_permission_source": "mahalliy fayl; platforma sharti qo'llanilmaydi",
    "content_permission_status": "approved",
    "content_permission_source": "Kontent egasining ruxsatini tasdiqlovchi manba",
    "acquisition_method": "owner_provided_file",
    "cursor": "manba-eksporti-2026-12-12"
  },
  "items": [
    {
      "external_id": "grant-001",
      "item_type": "grant",
      "title": "Grant sarlavhasi",
      "original_url": "https://nashriyot.example/grant-001",
      "published_date": "2026-12-12",
      "deadline": null,
      "importance_reason": "Talabaning ta'lim maqsadiga mos keladi.",
      "summary": "Ruxsat doirasida kiritilgan qisqa faktik mazmun."
    }
  ]
}
```

`source_key` va `external_id` takroriy importda yozuvni yangilash yoki o'zgarmagan deb belgilash uchun ishlatiladi. `cursor` faqat barcha yozuvlar bitta tranzaksiyada saqlangandan keyin yangilanadi; import xatosida avvalgi dayjest va cursor saqlanib qoladi. Cursor berilmasa, faylning SHA-256 qiymati ishlatiladi. Import qilingan matn AI ga yuborilmaydi. Avtomatik sinov natijalari [W07-L02/L03 sinov qaydida](docs/w07_l02_l03_test_natijalari.md) beriladi; ular jonli Telegram yoki nashriyot sharti tekshiruvini anglatmaydi.

## W07-L04 Mahalliy kurs mundarijasi va AI Brain manbalari

`/ingest_channel SRC-16` faqat `data/course_vault/manifest.json` faylida ro'yxatlangan mahalliy materiallarni ko'radi. Bot Telegram kanaliga ulanmaydi, post yoki material fayli mazmunini olmaydi. Fayl metama'lumoti tekshiriladi; uning matni Gemini yoki boshqa AI provayderiga yuborilmaydi.

Kurs egasi bergan yoki foydalanish huquqi bor fayllarnigina `data/course_vault/` ichiga qo'ying. Namuna manifestini `docs/samples/course_materials.example.json` dan nusxalang va haqiqiy kurs nomi, modul, dars raqami, dars sarlavhasi, material turi, nisbiy fayl yo'li, asl manba, ruxsat dalili va olish usuli bilan to'ldiring. `permission_status` faqat ruxsat dalili hamda `owner_provided_file`, `course_owner_export` yoki `licensed_download` olish usuli qayd qilingandagina `approved` bo'lsin. Ruxsati noma'lum yoki rad etilgan fayl katalogda qoladi, lekin mundarija qoralamasiga va Brain ga kirmaydi.

`data/course_vault/` `.gitignore` da berkitilgan. Manifest yo'li shu papka ichida qolishi, fayl mavjud va material turiga mos bo'lishi shart. Bir SRC kodi uchun bir nechta kurs bo'lsa, `/ingest_channel SRC-16 | Kurs nomi` shaklida bittasini tanlang. Mundarija dars raqami bo'yicha tartiblanadi va har fayl uchun asl manba hamda mahalliy yo'l ko'rsatiladi.

PowerShell da namunaviy tuzilmani tayyorlash:

```powershell
New-Item -ItemType Directory -Force data/course_vault
Copy-Item docs/samples/course_materials.example.json data/course_vault/manifest.json
```

Kurs papkalarini `data/course_vault/` ichida yarating, egasi taqdim etgan yoki tegishli ruxsat bilan olingan fayllarni joylang va manifestdagi `course_name`, `module_name`, `lesson_number`, `lesson_title`, `material_type`, `local_path` hamda `original_source` maydonlarini moslang. `permission_source` da ruxsatni tasdiqlovchi dalilni, `acquisition_method` da fayl qanday olinganini yozing. Shundan keyingina `permission_status` qiymatini `approved` qiling. Namuna manifestidagi yo'llar va nomlar o'rnini haqiqiy mahalliy ma'lumotlar bilan almashtirmasdan buyruq ishga tushmaydi.

Qoralamada `Tasdiqlash va Brain ga qo'shish` bosilgandagina darslar `knowledge_nodes` ga yoziladi va `course_knowledge_links` orqali dars, SRC kodi hamda Brain tuguni bog'lanadi. `Bekor qilish` bazadagi bilimlarni o'zgartirmaydi. Takror tasdiq yoki qayta import dars tugunlarini ko'paytirmaydi. Keyin `/brain Dars sarlavhasi` bilan qidiring; natija asl fayl manbasi va mahalliy yo'lni ham ko'rsatadi. Avtomatik sinovlar sun'iy vaqtinchalik fayllardan foydalanadi, haqiqiy kurs materialini o'z ichiga olmaydi.

Sinovlar va haqiqiy ma'lumotlar holati [W07-L04 sinov qaydida](docs/w07_l04_test_natijalari.md) keltirilgan.

## W07-L05 Ekotizim vositalari reestri va egasining tasdig'i

Vositalar reestrida Skills, MCP ulagichlar, pluginlar, GitHub repolar va mahalliy dasturlash vositalari soha bo'yicha saqlanadi. Har yozuvda nomi, HTTPS manbasi, versiyasi, platformasi hamda uch alohida holat bor: o'rnatilishi, Windows'da sinalgani va LifeOS orqali ulanganligi. Har tekshiruv o'z sanasi, egasining ID raqami va dalili bilan yuritiladi. O'rnatilgan yoki Windows'da sinalgan holat LifeOS bilan ulangan degani emas. Versiya yoki platforma o'zgarsa, eski holat va dalillar yangidan tekshirilguncha bekor qilinadi.

Faqat egasining shaxsiy chatida ishlating:

- `/tools` yoki `/tools dasturlash` — reestrni ko'rish yoki soha bilan filtrlash. Bu buyruq faqat bazani o'qiydi, hech qanday tashqi kodni ishga tushirmaydi.
- `/tool_add Dasturlash | Python | https://www.python.org/downloads/ | 3.11.18 | Windows` — vositani kiritish. Yangi yozuvning uch holati tekshirilmagan bo'ladi.
- `/tool_state ID | o'rnatish | o'rnatilgan | dalil` — o'rnatilish holatini sana bilan qayd etish.
- `/tool_state ID | windows | o'tdi | dalil` — Windows sinovi natijasini sana bilan qayd etish.
- `/tool_state ID | lifeos | ulangan | dalil` — LifeOS'ga amalda ulanganini dalil bilan belgilash.
- `/tool_request ID | o'rnatish | kutilayotgan o'zgarish` yoki `/tool_request ID | ishga_tushirish | kutilayotgan o'zgarish` — manba va o'zgarishni ko'rsatib, alohida tasdiq so'rash.

Holat qiymatlari: o'rnatish uchun `o'rnatilgan`, `o'rnatilmagan`, `noma'lum`; Windows uchun `o'tdi`, `o'tmadi`, `sinalmagan`; LifeOS aloqasi uchun `ulangan`, `ulanmagan`, `xato`. Har holatga dalil majburiy.

`/tool_request` dagi tasdiq faqat egasining qarorini reestrga yozadi. U o'rnatishni yoki ishga tushirishni avtomatik bajarmaydi. Hozircha katalogda hech qanday paket o'rnatish, shell buyrug'i yoki tashqi tarmoq so'rovi yo'q.

W07-L05 sinov qaydi: [docs/w07_l05_test_natijalari.md](docs/w07_l05_test_natijalari.md).

## W07-L06 Muharrir, Ruff, xavfsizlik tekshiruvi va zaxiradan tiklash

Loyiha `.vscode/settings.json` da Windows virtual muhitidagi Python interpreteri, pytest sinovlari va Ruff formatlagichi sozlangan. Ruff kengaytmasi va Python kengaytmasi faqat tavsiya qilinadi; VS Code ularni egasining tasdig'isiz o'rnatmaydi. Ruff qoidalari `pyproject.toml` da, ishlab chiqish bog'liqliklari esa `requirements-dev.txt` da aniq versiyalar bilan saqlanadi.

Mahalliy PowerShell tekshiruvi:

```powershell
python -m pip install -r requirements-dev.txt
ruff check .
bandit -r . -c pyproject.toml
pip-audit -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions dagi `.github/workflows/quality.yml` Ruff, Bandit, pip-audit va pytest tekshiruvlarini yuqoridagi kabi bir xil buyruqlar bilan ishga tushiradi. Mahalliy va CI tekshiruvlari bir xil Ruff sozlamasi hamda bog'liqlik fayllarini ishlatadi. Bandit ma'lumotlar, hujjatlar, virtual muhit va test kataloglarini ko'rmaydi; pip-audit esa amaldagi va ishlab chiqish bog'liqliklarining barchasini tekshiradi.

Xavfsizlik tekshiruvi natijalari, topilmalar va tuzatishlar [W07-L06 audit qaydida](docs/w07_l06_security_audit.md) yuritiladi. Zaxiradan tiklash mashqi asosiy bazani almashtirmasdan vaqtinchalik alohida faylda bajariladi; faqat maxfiy ma'lumotsiz yakuniy dalil `/brain` da saqlanadi.

## W07-L07 va v1.4 reliz holati

Provayder almashinuvi, ruxsatli dayjest importi, maxfiy fayllarni Git dan chiqarish va jonli ulanish holatlari [v1.4 reliz qaydida](docs/release_v1_4.md) berilgan. Hozirgi tekshiruvda Gemini uzilishi va OpenAI ga o'tish soxta javoblar bilan sinovdan o'tkazildi; ochiq, sun'iy dayjest namunasi qayta import qilindi, ruxsatsiz namuna rad etildi. Haqiqiy Gemini yoki OpenAI chaqiruvi hamda tashqi nashriyot manbasidan jonli dayjest importi bajarilmadi. Shu sababli reliz qaydi bu qismlarni avtomatik taqlid sinovi deb ko'rsatadi.

v1.4 alohida GitHub relizi sifatida nashr qilinmagan. Uning W07 imkoniyatlari v1.5 reliz tarkibiga kiritildi; jonli provayder va manba ulanishlari hali alohida sinalishi kerak.

## W06-L07 integratsion sinov va v1.3 reliz holati

W06-L07 sinov qaydi [docs/w06_l07_integratsion_test_natijalari.md](docs/w06_l07_integratsion_test_natijalari.md) faylida yuritiladi. 2026-12-11 kuni loyiha virtual muhitida 94 ta avtomatik sinov o'tdi; ilova modullari `py_compile` dan xatosiz o'tdi va `pip check` bog'liqlik xatosini topmadi. Sinovlar vaqtinchalik baza, soxta Telegram va tashqi xizmat obyektlari bilan o'tdi. Ikki fan topigi, ovoz, sun'iy rasm, ikki sahifali sinov PDF, tasdiq/tahrir/bekor qilish, Google Docs xato holatlari, `/brain`, `/recall`, vazifa topigini tasdiq bilan yopish va vaqtinchalik faylni tozalash avtomatik qamrovga kirdi.

Bu natijalar jonli Telegram, Gemini yoki Google Docs aloqasini tasdiqlamaydi. Ushbu W06-L07 tekshiruvda egasining haqiqiy Telegram chatida fayl yuborish, haqiqiy Gemini tahlili va tanlangan Google Docs hujjatiga tasdiqli yozuv bajarilmadi. Jonli sinalgan bandlar hozircha yo'q; har bir xizmatning holati va keyingi amali sinov qaydida alohida ko'rsatilgan. Shuning uchun v1.3 ni jonli qabul qilingan reliz deb belgilamang. Git tekshiruvi vaqtida `v1.3` tegi yo'q edi; W06 o'zgarishlari commit qilinmagan va GitHub ga yuborilmagan.

W06 imkoniyatlari v1.5 reliz tarkibiga kiritildi; yuqoridagi jonli sinov cheklovlari o'z kuchida qoladi.

`/plan` va `/review` uchun har bir foydalanuvchiga kamida 20 soniyalik kutish bor. Bir vaqtda bitta Gemini so'rovi ishlaydi. Kutish xabarida ko'rsatilgan soniya tugagach buyruqni qayta yuboring. Haftalik javoblar xotirada saqlanadi; AI so'rovi xato bersa, `/review` bilan shu javoblar asosida qayta urinib ko'ring.

## Ishga tushirish sozlamalari

Bot ishga tushganda `.env` faylida `TELEGRAM_BOT_TOKEN` va `LLM_API_KEY` qiymatlari bo'lishi shart. `BOT_ACCESS_MODE=owner` bo'lsa, musbat son ko'rinishidagi `ALLOWED_USER_ID` ham shart. `BOT_ACCESS_MODE=public` bo'lsa bot buyruqlari hamma uchun ochiq; tonggi eslatma baribir egasining `ALLOWED_USER_ID` raqamidan foydalanadi. `daily_reminder.py` Gemini chaqirmagani uchun unga `LLM_API_KEY` kerak emas.

Ishga tushirish xabarida kalit yoki token qiymati ko'rsatilmaydi. Jurnallarga ham maxfiy qiymatlar, foydalanuvchining javoblari yoki kunlik qaydlari yozilmaydi. Sozlamani o'zgartirgandan keyin botni qayta ishga tushiring.

## Ommaviy sinov tartibi

Bot `BOT_ACCESS_MODE=public` bo'lsa, barcha Telegram foydalanuvchilari undan foydalana oladi. Vazifalar ro'yxati umumiy: har kim boshqalarning qo'shgan, tahrirlagan yoki o'chirgan vazifalarini ko'rishi mumkin. `/plan` bot egasining Gemini API kvotasidan foydalanadi. Sinov vaqtida maxfiy ma'lumot kiritmang. `/note` faqat bot egasining shaxsiy chatida ishlaydi; qaydlar umumiy sinov foydalanuvchilariga ko'rsatilmaydi.

## O'rnatish va ishga tushirish

Windows PowerShell oynasida loyiha papkasiga kirib, quyidagilarni bajaring:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

`requirements.txt` ichida `python-docx` kutubxonasi bor. Hisobot yaratishda rasmiy OTM Word shabloni berilmasa Times New Roman, 14 nuqta va 1,5 qator oralig'i ishlatiladi. Shablon ixtiyoriy: faylni `data/templates/` ichiga joylab, `.env` dagi `LIFEOS_LAB_REPORT_TEMPLATE` qiymatiga uning manzilini yozing.

`.env` fayliga Telegram bot tokeni, Gemini API kaliti va kerakli sozlamalarni kiriting. Token yoki API kalitini suhbatga, manba kodiga yoki Git tarixiga joylamang.

Sozlamalar uchun `.env.example` faylini namuna sifatida oling. `TELEGRAM_BOT_TOKEN` va `LLM_API_KEY` qiymatlarini o'zingiznikiga almashtiring, `ALLOWED_USER_ID` ga Telegram raqamingizni yozing. Forum guruhi yaratilgach, `/forumid` natijasini `ALLOWED_FORUM_CHAT_ID` ga yozing; bu ID manfiy bo'ladi. Qiymat bo'sh qolsa forum oqimi to'liq yopiq qoladi. Ommaviy sinovda `BOT_ACCESS_MODE=public` qolishi mumkin; akademik buyruqlar baribir egasining shaxsiy chatiga cheklangan.

`DAILY_AVAILABLE_MINUTES` odatiy holatda 240 daqiqa. Har bir so'rovda `/plan 180` deb boshqa vaqt berish mumkin. Qiymat 15-1440 daqiqa oralig'ida bo'lishi kerak.

`LIFEOS_DB_PATH` odatiy holatda `data/lifeos.db` bo'ladi. Alohida sinov uchun PowerShell oynasida `$env:LIFEOS_DB_PATH = "data/lifeos_test.db"` deb vaqtincha belgilang. Sinov tugagach `Remove-Item Env:LIFEOS_DB_PATH` buyrug'i bilan sozlamani olib tashlang; keyingi ishga tushirish asosiy bazaga qaytadi.

Botni ishga tushirish:

```powershell
python telegram_bot.py
```

Terminal boshqaruvini ishga tushirish:

```powershell
python task_manager.py
```

## Ma'lumotlar bazasi

`database.py` ulanish menejeri, vazifa amallari va kunlik qaydlarni saqlash hamda o'qish funksiyalarini taqdim etadi. Har bir amal tranzaksiya ichida bajariladi. SQLite so'rovlarida qiymatlar parametrlar orqali uzatiladi.
`topic_manager.py` vazifa ID sini forum topigiga bir marta bog'laydi, mavjud havolani qayta ishlatadi va egasining tasdig'idan keyin yopish jarayonini boshqaradi. Topik o'chirilmaydi; havola va tarix saqlanadi.

Eski `data/tasks.json` faqat mahalliy migratsiya manbasi sifatida kerak bo'lsa saqlanadi. Profil (`data/profil.json`), kunlik reja (`data/daily_plan.txt`), qaydlar (`data/qaydlar.txt`) va eski vazifalar (`data/tasks.json`) foydalanuvchining mahalliy ma'lumotlari bo'lib, `.gitignore` bilan Git va relizdan chiqariladi. Ilovaning kundalik vazifa amallari JSON faylini o'zgartirmaydi; ular SQLite bazasiga yoziladi. Migratsiya kodi esa `migrate_json_to_sqlite.py` ichida saqlanadi.

Telegram bot, terminal boshqaruvi va AI rejalashtiruvchisi bir xil `LIFEOS_DB_PATH` qiymatidan foydalanadi. Sinovdan so'ng bu qiymat `data/lifeos.db` bo'lishi kerak.

Akademik ma'lumotlar class_schedule, academic_deadlines va exam_prep_items jadvallarida saqlanadi. To'rtinchi migratsiya imtihon sanasi va 0–100 foizli o'zlashtirish bahosini, hamda faqat tasdiqlangan AI to'garagi konspektlari uchun ai_club_notes jadvalini qo'shadi. Birinchi ishga tushishda schema_migrations jadvali yangi sxema versiyasini qayd etadi. Migratsiya eski tasks jadvalini qayta yaratmaydi; mavjud vazifa ID raqamlari o'zgarishsiz qoladi. Akademik buyruqlarda source manbasi sukut bo'yicha manual deb belgilanadi. HEMIS bilan jonli ulanish kiritilmagan.

## Universitet jadvali va muddatlar

Hafta kuni 1 dan boshlanadi: 1 dushanba, 2 seshanba va 7 yakshanba. /schedule bugungi jadvalni, /schedule hafta esa bugundan boshlab kelasi 7 kun ichidagi darslarni ko'rsatadi. Darslar boshlanish vaqti bo'yicha tartiblanadi. Tugash vaqti boshlanishdan keyin bo'lishi shart; amal qilish sanalari YYYY-MM-DD shaklida beriladi.

Buyruq namunalari:

    /addclass 1 | 09:00-10:20 | Matematika | Ma'ruza | 204
    /addclass 3 | 13:00-14:20 | Fizika | Amaliyot | 12 | 2027-03-01 | 2027-06-30 | Universitet jadvali
    /editclass 12 | 1 | 10:30-11:50 | Matematika | Ma'ruza | 204
    /delclass 12
    /deadlines
    /adddeadline Matematika | 1-amaliy ish | 2027-03-15 18:00
    /editdeadline 5 | Matematika | 1-amaliy ish | 2027-03-16 18:00 | Fan dasturi
    /donedeadline 5
    /deldeadline 5
    /exam
    /addexam Matematika | 2027-03-10 | Hosila | 65
    /editexam 3 | Matematika | 2027-03-12 | Integral | 75
    /exams
    /doneexam 3
    /delexam 3

Darsda xona bo'lmasa '-' yozing. Amal qilish boshlanish sanasi berilmasa, joriy Toshkent sanasi olinadi; tugash sanasi bo'lmasa, dars muddatsiz takrorlanadi. Akademik muddatda sana majburiy, soat ixtiyoriy. Yangi imtihon yozuvi formati `/addexam Fan | YYYY-MM-DD | Mavzu | 0-100` ko'rinishida. `/exams` eng yaqin imtihonni va 70 foizdan past o'zlashtirilgan mavzularni ko'rsatadi. `101` kabi qiymat rad etiladi; mavzu qayta ochilganda saqlangan foiz o'zgarmaydi. Eski imtihon yozuvlarini ko'rish uchun eski buyruq shakllari ham saqlangan.

/schedule va /deadlines faqat egasining shaxsiy chatida ma'lumot qaytaradi. BOT_ACCESS_MODE public holatida qolgan buyruqlar ommaviy sinovdagidek ishlaydi; akademik ma'lumotlar boshqa Telegram foydalanuvchilariga ochilmaydi.

/hemis_sync buyrug'idan keyin egasining shaxsiy chatiga LifeOS HEMIS JSON faylini yuboring. Import qo'shilgan, yangilangan va o'zgarmagan dars hamda topshiriqlar sonini ko'rsatadi. /schedule oxirgi muvaffaqiyatli import vaqtini va jonli ulanish tekshirilgan yoki o'tkazilmaganini alohida ko'rsatadi. Fayl formati, namuna va HEMIS manba tekshiruvi docs/hemis_import.md hujjatida berilgan. OTMning mahalliy eksport ustunlari hozircha tasdiqlanmagan; namunaviy JSON rasmiy HEMIS eksport formati emas.

HEMIS portali yoki tarmoq uzilsa, `/schedule`, `/deadlines` va `/plan` LifeOS SQLite bazasidagi so'nggi mahalliy ma'lumotdan foydalanadi. Jadval va muddat javoblarida oxirgi muvaffaqiyatli fayl importining Toshkent vaqtidagi sanasi hamda jonli tekshiruv holati ko'rsatiladi; `/plan` ham ishlatgan jadval manbasini qaytaradi. Bu usul HEMIS bilan jonli sinxronlash degani emas. Sinovda ulanish uzilgan deb belgilanganda ham oldin import qilingan dars va muddatlar mahalliy bazada saqlanib, reja vaqt bloklariga to'siq bo'lib qoladi.

## AI to'garagi

`/tasks AI_Togaragi` yoki `/aitogaragi` AI to'garagi sohasidagi ochiq vazifalarni ajratib ko'rsatadi. Yangi konspekt qoralamasi uchun `/aitogaragi Neyron tarmoqlarining asoslari` kabi mavzu yuboring. AI matni qoralama sifatida ko'rsatiladi; faqat `Tasdiqlab saqlash` tugmasi bosilgandan keyin `ai_club_notes` jadvaliga yoziladi. `Bekor qilish` yoki `/cancel` qoralamani saqlamaydi. Bu buyruq faqat egasining shaxsiy chatida ishlaydi.

## Amaliy ish hisoboti

Eganing shaxsiy Telegram chatida `/labreport Fizika | Mayatnik davrini o'lchash` yuborib, hisobot qoralamasini boshlang. Qoralamada maqsad, bajarilgan ish, natija, kod va xulosa bo'limlarini to'ldirish uchun quyidagidan foydalaning:

```text
/labset maqsad | Mayatnik tebranish davrini o'lchash
/labset bajarilgan_ish | 10 ta tebranish vaqti o'lchanib, o'rtacha qiymat olindi.
/labset natija | O'lchangan davr: o'zingiz o'lchagan qiymat
/labset kod | print('Hisoblash kodi shu yerga kiritiladi')
/labset xulosa | O'lchovlar bo'yicha davr aniqlandi.
```

Suratlarni alohida Telegram rasm xabari sifatida yuboring. Har bir bo'lim va suratlar soni qoralamada ko'rsatiladi; kiritilmagan ma'lumot `Talaba to'ldiradi` deb qoladi. Har bir tahrirdan so'ng yangilangan qoralamani tekshiring. Faqat `Tasdiqlab Word faylini olish` tugmasini bosgandan keyin yangi `.docx` yaratiladi va shu shaxsiy chatga yuboriladi. `/cancel` qoralamani bekor qiladi. Hisobotlar `data/exports/` ichiga noyob nom bilan yoziladi va GitHub ga yuklanmaydi.

## Dasturchi sinovlari

Ishlab chiqish uchun pytest kutubxonasini o'rnating va sinovlarni ishga tushiring:

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Akademik sinovlar vaqtinchalik SQLite fayllaridan foydalanadi. Ular data/lifeos.db fayliga, Telegram xizmatiga yoki Gemini xizmatiga ulanmaydi. Sana sinovlarida hafta kuni va sana aniq beriladi.

## Top-3 kunlik rejalashtirish

Yangi vazifa qo'shganda ustuvorlik va muddatni ham ko'rsatish mumkin:

```text
/add Universitet | Imtihonga tayyorlanish | 1 | 2026-12-15
```

Ustuvorlik 1 eng yuqori, 2 o'rtacha, 3 pastroq. Muddat yo'q bo'lsa oxirgi maydonga `-` yozing. Mavjud vazifaning maydonlarini `/edit 14 Soha | Yangi nom | 1 | 2026-12-15` bilan o'zgartirish mumkin. Faqat nomni almashtirish uchun `/edit 14 Yangi nom`, faqat ustuvorlik uchun `/edit 14 | | 1` ishlaydi. Muddatni olib tashlash uchun `/edit 14 | | | -` yuboring.

`/plan HH:MM-HH:MM` o'qish mumkin bo'lgan vaqt oralig'ini oladi. Masalan, `/plan 08:00-18:00` yoki 240 daqiqagacha bo'lgan qo'shimcha cheklov bilan `/plan 08:00-18:00 180`. Eski `/plan 180` shakli ham ishlaydi va 08:00-22:00 oralig'ini qabul qiladi. Bu buyruq universitet jadvali va shaxsiy band vaqtlarni o'qigani uchun faqat egasining shaxsiy chatida ishlaydi.

Rejalashtiruvchi Asia/Tashkent mahalliy sanasi uchun darslar, qo'lda kiritilgan band vaqtlar va avvalgi tasdiqlangan vazifa bloklarini so'ralgan oraliqdan ayiradi. AI faqat vazifa ID si va davomiyligini taklif qiladi; Python vazifalarni sig'adigan bo'sh oraliqlarga joylashtiradi. Masalan, 10:20-10:40 va 14:00-15:00 bo'sh bo'lsa, 30 daqiqalik vazifa 14:00 ga qo'yiladi, chunki birinchi oraliq qisqa.

`/busy` bugungi darslar, qo'lda band vaqtlar va tasdiqlangan reja bloklarini ko'rsatadi. `/addbusy YYYY-MM-DD | HH:MM-HH:MM | Nomi` band vaqt kiritadi, `/delbusy ID` uni o'chiradi. Kiritishda dars yoki mavjud blok bilan kesishuv bo'lsa saqlash rad etiladi.

AI javobi avval tasdiqlanmagan taklif sifatida yuboriladi. `Tasdiqlash` bosilmaguncha `daily_plans` va `daily_plan_blocks` o'zgarmaydi; `Qayta tuzish` boshqa variant beradi, u saqlanmaydi. Tasdiqlashdan oldin dars va band vaqtlar qayta o'qiladi. Jadval o'zgargan bo'lsa, yangi soatlar ko'rsatilib, qayta tasdiqlash so'raladi. Hech bir vazifa sig'masa yoki kun to'liq band bo'lsa reja saqlanmaydi. `Tasdiqlash` vaqt matni va alohida bloklarni bitta SQLite tranzaksiyasida yozadi; `/today` tasdiqlangan vazifalarni boshlanish va tugash soatlari bilan ko'rsatadi.

## Haftalik tahlil

Bot egasi shaxsiy Telegram chatida `/review` yuborib, oxirgi 7 kun bo'yicha bajarilgan vazifalar, hozir bajarilmagan vazifalar, tasdiqlangan rejalar, kun yakuni va shaxsiy soha qaydlari sonini ko'radi. So'ng quyidagi besh savolga ketma-ket javob beradi:

1. Bu hafta qaysi 3 ta muhim natijaga erishdingiz?
2. Nimalar bajarilmay qoldi va asosiy sababi nima?
3. Vaqt va e'tiboringiz ko'proq qayerga ketdi, qaysi yo'nalishda o'sdingiz?
4. Nimani davom ettirish, to'xtatish yoki o'zgartirish kerak?
5. Kelasi haftadagi eng muhim 3 ta maqsadingiz nima?

Suhbat paytida `/cancel` bilan javoblarni bekor qilish mumkin.

AI xulosasida bazadagi faktlar, foydalanuvchi javoblari va kelasi hafta takliflari alohida beriladi. Natija avval qoralama sifatida saqlanadi. `Tahlilni tasdiqlash` tugmasi bosilsa yakuniy holatga o'tadi; `Qayta yozish` qoralamani yangilaydi, `Bekor qilish` qoralamani o'chiradi. Tasdiqlashgacha vazifalar o'zgarmaydi. Tahlil qoralamasi `weekly_reviews` jadvalida saqlanadi. Tasdiqlangan tahlilni qayta ko'rish uchun `/review YYYY-MM-DD` formatida hafta tugagan Toshkent sanasini bering; bot arxivdagi hisobotni ko'rsatadi.

## Tonggi eslatmalar

`.env` faylida `REMINDER_TIME=08:00` va `TIMEZONE=Asia/Tashkent` sozlamalari ishlatiladi. Windows vaqt mintaqasi ham Toshkentga mos bo'lishi kerak. Bot egasi Telegram'da `/reminder on` bilan eslatmani yoqadi, `/reminder off` bilan o'chiradi; `/reminder` holatni ko'rsatadi. Eslatma bugungi darslarni hamda kelasi 72 soat ichidagi ochiq va muddati o'tmagan akademik topshiriqlarni ko'rsatadi. Tugatilgan va muddati o'tgan topshiriqlar chiqarilmaydi. Muddat vaqti bo'lmasa, faqat sana ko'rsatiladi; ichki hisobda shu kunning 23:59:59 vaqti ishlatiladi. 24 soatdan kam qolganda "Tezis rejasini tayyorlash" tugmasi chiqadi. Tugmani bosishda ega, topshiriq holati va 24 soatlik chegara qayta tekshiriladi. Eslatma ommaviy bot foydalanuvchilariga yuborilmaydi. `.env` qiymatini o'zgartirgandan so'ng botni qayta ishga tushiring va yangi vaqt uchun Windows vazifasini qayta o'rnating.

Xabarni Telegram'ga yubormasdan tayyorlash uchun PowerShell'da quyidagini ishga tushiring:

```powershell
python daily_reminder.py --dry-run
```

Quruq sinov xabar matni va ko'rinadigan tugmalarni chiqaradi. Token talab qilinmaydi; Telegram'ga yuborish, `reminder_log` ga yozish va kunlik yuborish urinishini band qilish bajarilmaydi. Shu sabab sinovni bir kunda bir necha marta takrorlash mumkin.

Har kuni belgilangan vaqtda ishga tushishi uchun `.venv` va `.env` tayyor bo'lgach PowerShell'da bir marta bajaring:

```powershell
.\install_reminder_task.ps1
```

Windows Task Scheduler vazifasi `StartWhenAvailable` bilan sozlanadi. Kompyuter belgilangan paytda o'chiq bo'lsa, Windows qayta ishga tushib, egasi tizimga kirgach, bugungi eslatma vaqti o'tgan bo'lsa vazifa ishga tushadi. Bir kun uchun birinchi yuborish urinishi `reminder_log` jadvaliga xabar yuborishdan oldin yoziladi. Shu sabab vazifa takror ishga tushsa ham qayta xabar yuborilmaydi. Telegram yuborish xatosi yuz bersa, shu kunning urinishi qayta yuborilmaydi; bu noaniq ulanish xatosidan dublikat xabar yuborishning oldini oladi. Vazifa holatlari va xato turlari `data/reminder_scheduler.log` faylida qayd etiladi; maxfiy token yoki foydalanuvchi ID si yozilmaydi.

## Zaxiralash va tiklash

`backup_database.py` SQLite ning barqaror nusxa olish amalidan foydalanib, har ishga tushganda `data/backups/lifeos_YYYY-MM-DD.db` faylini yaratadi. Eski zaxira nusxalaridan faqat oxirgi 14 kalendar kun ichidagilari saqlanadi. Baza fayllari va `data/backups/` GitHub ga yuklanmaydi.

Har kuni soat 23:00 da avtomatik zaxira qilish uchun `.venv` yaratilgach, PowerShell oynasida loyiha papkasidan quyidagini bir marta bajaring:

```powershell
.\install_backup_task.ps1
```

Vazifa foydalanuvchi tizimga kirganida ishga tushadi. Belgilangan vaqtda tizimga kirmagan bo'lsangiz, o'tkazib yuborilgan ish keyingi kirishda boshlanadi. Yashirin ishga tushirgich natijalarni `data/backups/backup.log` fayliga yozadi.

Zaxirani alohida sinov fayliga tiklash:

```powershell
$zaxira = Get-ChildItem .\data\backups\lifeos_*.db | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$tiklash = Join-Path (Get-Location) ("data\lifeos_restore_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".db")
python backup_database.py --restore $zaxira.FullName --to $tiklash
```

Tiklash buyrug'i asosiy `data/lifeos.db` faylini bevosita almashtirishga ruxsat bermaydi. Tiklangan nusxani tekshirib bo'lgach, sinov faylini qo'lda olib tashlash mumkin. Asosiy bazani tiklash zarur bo'lsa, avval xizmatni to'xtatib, sinov nusxasini tekshiring va keyin alohida qo'lda ko'chiring.

2026-12-08 kuni amalda bajarilgan tiklash buyrug'i:

```powershell
python backup_database.py --restore "C:\Users\Baxtiyor\OneDrive\Desktop\LifeOS\data\backups\lifeos_2026-12-08.db" --to "C:\Users\Baxtiyor\OneDrive\Desktop\LifeOS\data\lifeos_restore_test_20261208.db"
```

Tiklangan nusxadagi dars va muddatlarni tekshirish uchun nusxani vaqtincha `LIFEOS_DB_PATH` sifatida tanlang, botni ishga tushiring va `/schedule`, `/deadlines` buyruqlarini yuboring. So'ng sozlamani olib tashlab, asosiy bazaga qayting.

W05-L07 tekshiruv sanasi, sinov natijalari va tashqi ulanishlar holati [v1.2 reliz qaydida](docs/release_v1_2.md) yuritiladi. Egasining jonli Telegram oqimi yakunlanmaguncha reliz qaydi yakuniy deb belgilanmaydi.


## 5-hafta yo'nalishi

Tanlangan ustuvor yo'nalish: universitet dars jadvali va HEMIS kuzatuvi. Avval darslarni LifeOS ga qo'lda yoki foydalanuvchi taqdim etgan jadval faylidan kiritish, so'ng `/today` va eslatmalar bilan birlashtirish rejalashtiriladi. HEMIS ma'lumotini ulash faqat o'qish uchun va rasmiy ruxsat etilgan usul bo'lsa qo'shiladi; parol yoki sessiya kaliti bazada saqlanmaydi.

HEMIS rasmiy sayti talabalar uchun dars jadvali va tegishli o'quv ma'lumotlarini ko'rsatadi. Talaba kirish portali sifatida [my.hemis.uz](https://my.hemis.uz/) tekshirildi. `my.hemis.com` manzili audit vaqtida ochilmadi.

## Muammolarni bartaraf etish

- `TELEGRAM_BOT_TOKEN` sozlanmagan bo'lsa, `.env` fayliga BotFather bergan tokenni kiriting va botni qayta ishga tushiring. Tokenni suhbatga yoki jurnalga ko'chirmang.
- `LLM_API_KEY` topilmasa, Gemini kalitini `.env` fayliga kiriting. Kalit xatosi haqida xabar qiymatning o'zini ko'rsatmaydi.
- `owner` rejimida `ALLOWED_USER_ID` bo'sh yoki noto'g'ri bo'lsa, egasining musbat Telegram ID raqamini kiriting. `public` rejimida bot buyruqlari ochiq bo'lsa ham `/reminder` faqat ID si sozlangan egaga ishlaydi.
- `/plan` yoki `/review` kutish vaqtini aytsa, xabardagi soniya tugashini kuting. Parallel Gemini so'rovi ishlayotgan bo'lsa, u tugagach qayta urinib ko'ring.
- Telegram `/` menyusi ko'rinmasa, botni qayta ishga tushiring. Menyu yangilanish xatosi botning qolgan buyruqlarini to'xtatmaydi.
- Kunlik eslatma sozlamasi xato bo'lsa, `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_ID`, `REMINDER_TIME` va `TIMEZONE` qiymatlarini tekshiring.
- Xatoni yuborishda `.env` faylini, API kalitini, tokenni yoki shaxsiy qayd matnini ulashmang.

## W06-L04 matn va ovozli qaydlarni Google Docs ga saqlash

Bu oqim faqat ALLOWED_USER_ID egasining shaxsiy chatida ishlaydi. Egasi botga oddiy matn yuborsa yoki ikki daqiqadan qisqa, 10 megabaytdan kichik ovozli xabar jo'natsa, LifeOS tahrirlanadigan qoralama tayyorlaydi. Ovoz transkripsiyasi Gemini API orqali bajariladi; audio baytlari vaqtincha xotirada ishlatiladi va loyiha fayllariga yozilmaydi. Transkripsiyada eshitilishi noaniq bo'laklar alohida ko'rsatiladi.

Qoralama SQLite bazasida manba chat ID si, asl Telegram xabar ID si va qayd matni bilan saqlanadi. Tahrirlash tugmasi yangi matn so'raydi. Saqlash tugmasi bosilmaguncha Google hujjatiga yozilmaydi. Bekor qilish hujjatni o'zgartirmaydi.

### Google hisobini sozlash

1. Google Cloud loyihasida Google Docs API ni yoqing.
2. OAuth mijoz sozlamasida Desktop ilova turini tanlang va mijoz JSON faylini loyiha papkasiga credentials.json nomi bilan joylang.
3. .env faylida bitta hujjat ID si va OAuth fayl yo'llarini belgilang:

    LIFEOS_GOOGLE_DOC_ID=tanlangan_hujjat_id_si
    GOOGLE_OAUTH_CLIENT_FILE=credentials.json
    GOOGLE_OAUTH_TOKEN_FILE=.secrets/google_docs_token.json

4. Talab qilingan kutubxonalarni o'rnating:

    pip install -r requirements.txt

5. Google hisobingiz hujjatga tahrirlash huquqiga ega ekanini tekshiring va OAuth ruxsatini oling:

    python google_docs_auth.py

6. Telegram botni qayta ishga tushiring. Botning shaxsiy chatida /docnote yuborib, sozlama holatini tekshiring. Hujjat ID si chatga chiqarilmaydi.

OAuth mijoz fayli va token maxfiy hisob ma'lumotidir. credentials.json, .secrets va .env Git orqali ulashilmaydi. Bot ishlayotgan kompyuterda Google hisobiga ruxsat berish bir marta talab qilinadi. Token yaroqsiz bo'lib qolsa, google_docs_auth.py ni qayta ishga tushiring.

### Qaydni qabul qilish va tasdiqlash

- Matnli qaydni egasining shaxsiy chatiga oddiy matn qilib yuboring. Yangi /docnote buyrug'i matn kiritishni boshlamaydi; buyruq sozlash yo'riqnomasini ko'rsatadi.
- Ovozli qaydni to'g'ridan-to'g'ri shu chatga yuboring. LifeOS uni so'zma-so'z ko'chirishga urinadi, tarjima qilmaydi va noaniq joylarni alohida belgilaydi.
- Qoralamada manba Telegram xabar ID si va ichki yozuv raqamini tekshiring.
- Tahrirlash tugmasi orqali qoralama matnini almashtiring. Tahrirlash jarayonida /cancel qoralamani bekor qiladi; odatiy qoralamani inline Bekor qilish tugmasi bilan bekor qiling.
- Faqat Saqlash tugmasi tasdiqlangandan keyin qayd sanasi va manba ID si bilan tanlangan Google hujjatining oxiriga qo'shiladi.

Google Docs API mavjud matnni almashtirmaydi; yozuvni hujjat tanasining oxiriga qo'shadi. Hujjatda bir nechta tab bo'lsa, Google API ning standart tanloviga ko'ra birinchi tab ishlatiladi. Takroriy tasdiqda LifeOS avval SQLite dagi holatni tekshiradi. Ulanish uzilib, natija noma'lum qolsa, keyingi tasdiq oldidan hujjatdan noyob yozuv raqamini qidiradi. Hujjatni tekshirib bo'lmasa, tizim qaydni ikkinchi marta qo'shishga urinmaydi; tugmani keyinroq qayta bosing.

### W06-L04 sinov holati

W06-L04 sinovlari docs/w06_l04_test_natijalari.md faylida ikki alohida bo'limda yuritiladi: soxta Google Docs xizmatida o'tadigan avtomatik taqlid sinovlari hamda egasining tanlangan Google hujjatida qo'lda bajariladigan jonli sinov. Taqlid sinovlari hech qanday Google hujjatini o'zgartirmaydi. Jonli sinov uchun Google OAuth fayllari va LIFEOS_GOOGLE_DOC_ID sozlangan bo'lishi shart.

## W06-L05 rasm, PDF va videodan manbali konspekt

`/ingest` buyrug'i faqat ALLOWED_USER_ID egasining shaxsiy chatida yoki ALLOWED_FORUM_CHAT_ID ichidagi oldindan fanga bog'langan forum topigida ishlaydi. Buyruqni `/ingest Fizika` shaklida fan nomi bilan yuborish mumkin; forumda topikning bog'langan fan nomi olinadi. Forumdagi fayl va tahlil natijasi guruhga qaytarilmaydi: tasdiq oynasi egasining shaxsiy chatiga yuboriladi. Shaxsiy chatda egasi `/ingest` deb yuborib, keyingi xabarda bitta fayl yoki vaqt belgili transkript beradi.

Qabul chegaralari: JPEG, PNG yoki WebP rasm 10 megabaytgacha; PDF 20 megabaytgacha va 30 sahifagacha; MP4 video 20 megabaytgacha va 10 daqiqagacha; matnli transkript 12000 belgigacha hamda `HH:MM:SS` vaqt belgili bo'lishi kerak. Telegram Bot API dan fayl olish chegarasi 20 megabayt bo'lgani uchun bu qiymatdan katta faylni yubormang. PDF sahifalari pypdf bilan avval tekshiriladi. MP4 davomiyligi Telegram xabari ma'lumotidan olinadi.

Gemini qoralamasi asosiy fikr, misol, takrorlash savoli, o'qilgan matn, noaniq bo'laklar va manba dalillarini ko'rsatadi. PDF dalili sahifa raqami, video yoki transkript dalili mavjud vaqt belgisi bilan bog'lanadi; dalil o'qilgan matnda topilmasa qoralama rad etiladi. Rasm, PDF va video Gemini ga tahlil uchun yuboriladi. Video Gemini Files API ga yuklanib, `ACTIVE` holatiga kelgach tahlil qilinadi; ishlovdan so'ng kod faylni o'chirishga urinadi. O'chirish so'rovi bajarilmasa, bu holat maxfiy kalitsiz jurnallanadi, lekin tashqi xizmatdagi o'chirishni kafolatlab bo'lmaydi. Video uchun ishlov vaqti media tekshiruvidan Gemini tahlili va o'chirish urinishigacha o'lchanadi; Telegram dan faylni yuklab olish vaqti kirmaydi. Qiymat millisekundlarda SQLite dagi `media_ingestions.processing_ms` ustuniga yozilib, qoralamada soniyada ko'rsatiladi. Files API yuklash, holatni tekshirish va o'chirish usullari Google ning [Files API hujjatida](https://ai.google.dev/api/files), video yuklash tartibi esa [video tahlili qo'llanmasida](https://ai.google.dev/gemini-api/docs/video-understanding) berilgan.

Asl media fayli vaqtinchalik operatsion tizim papkasiga yozilib, muvaffaqiyatli yoki xatoli yakunda o'chiriladi. Asl fayl bazaga yoki GitHub ga yozilmaydi. SQLite da qoralama, manba ma'lumotlari, o'qilgan matn, dalillar va tasdiqlash holati qoladi. Google Docs qoralamasi `.env` dagi `LIFEOS_GOOGLE_DOC_ID` bilan bog'lanadi. Tasdiq oynasida Google Docs hujjat ID si, ishlatilayotgan SQLite fayli va `knowledge_nodes` jadvali, shuningdek `data/brain_vault/<yozuv-raqami>.md` manzili ko'rsatiladi. Qoralama holatida faqat tahrirlash, manzil tanlash yoki bekor qilish mumkin; manzillarga yozish faqat `Saqlash` bosilgandan keyin boshlanadi. Bekor qilish tanlangan manzillarning hech biriga yozmaydi. Qayta bosishlar yozuv raqami bilan tekshiriladi.

Sinovlar va tashqi xizmat holatlari [W06-L05 sinov qaydida](docs/w06_l05_test_natijalari.md) alohida yuritiladi. Sinov bazasi hamda soxta Gemini va Google Docs javoblari jonli xizmat ulanishini tasdiqlamaydi. Haqiqiy rasm, ikki sahifali PDF, video ishlov vaqti, Telegram topigi va Google hujjat yozuvi egasining jonli tekshiruviga qadar tasdiqlanmagan deb hisoblanadi.

## W08-L01 Demo va backtest savdo o'quv jurnali

`trade_journal` jadvali faqat ta'lim, tarixiy backtest va demo mashqlarini saqlaydi. `mode` qiymati `demo` yoki `backtest` bo'lishi kerak; real savdo turi mavjud emas. Jurnal faqat `ALLOWED_USER_ID` egasining shaxsiy chatida ochiladi, hatto `BOT_ACCESS_MODE=public` bo'lsa ham.

Yozuv kiritish shakli:

```text
/trade_log demo | instrument | sessiya | usul | kirish sababi | risk foizi | foyda-risk nisbati | natija R | intizom ha/yoq | risk qoidasi ha/yoq/- | xatolar
```

Masalan:

```text
/trade_log demo | ES | Nyu-York | Order Flow | Hajm tasdig'i | 0,5 | 2 | +2 | ha | ha | kech kirish, shoshilish
```

Backtest yozuvi uchun birinchi maydonda `backtest` yoziladi. Risk qoidasi noma'lum bo'lsa yangi shaklda `-` kiriting. Eski o'nta maydonli shakl ham qabul qilinadi, lekin unda risk qoidasi belgisi noma'lum qoladi va `/live_check` bu mezonda ma'lumot yetarli emasligini ko'rsatadi. Xato belgisi bo'lmasa oxirgi maydonda `yo'q` yuboring. Risk foizi va foyda-risk nisbati noldan katta bo'lishi, natija R esa manfiy, nol yoki musbat bo'lishi mumkin. Har bir mashq uchun yangi doimiy ID beriladi.

`/trade_stats` barcha o'quv yozuvlarini hisoblaydi; `/trade_stats demo` va `/trade_stats backtest` alohida ko'rinish beradi. `izoh` qo'shilsa, masalan `/trade_stats demo izoh`, Gemini faqat yig'ma sonlar va eng ko'p uchragan 30 tagacha egasi belgilagan xato teglaridan qisqa kuzatuv tayyorlaydi. AI chaqiruvi ixtiyoriy, kamida 20 soniyalik umumiy AI chekloviga bo'ysunadi va ikkilamchi provayderga o'tmaydi. AI xulosasi savdo bo'yicha tavsiya emas.

Hisoblashda `result_r > 0` yutuq, `result_r < 0` zarar, `result_r = 0` teng natija hisoblanadi. Yutuqlar ulushi yutuqlar sonini barcha yozuvlar soniga bo'lish orqali topiladi. Foyda omili foydali R yig'indisini zararli R modullari yig'indisiga bo'ladi. Zararli R bo'lmasa bo'luvchi nol bo'lgani uchun foyda omili ko'rsatkichi sabab bilan ko'rsatiladi. Jurnal bo'sh bo'lsa hisoblab bo'lmaydigan maydonlar ham sababi bilan ko'rsatiladi. Masalan, `+2R, -1R, -1R` natijalari 33,3 foiz yutuq, 1 foyda omili va 2 ta eng uzun ketma-ket zarar beradi.

W08-L01 avtomatik sinovlari va jonli Telegram/Gemini holati [sinov qaydida](docs/w08_l01_test_natijalari.md) alohida ko'rsatilgan.

## W08-L02 Demo va backtest intizomini baholash

`/live_check sozla` buyrug'i egasidan strategiya hujjati manbasini, backtest mashqlari eng kam sonini, demo davri va foyda omili chegaralarini, risk qoidalariga rioya hamda intizom foizlarini va kuzatuv oynasini so'raydi. Barcha qiymatlar qoralama ko'rinishida chiqadi; egasi `Mezonlarni tasdiqlash` tugmasini bosmaguncha yangi sozlama faollashmaydi. Ixtiyoriy chegara yoki hujjat manbasi uchun `-` kiriting. Belgilanmagan mezon `Chegara belgilanmagan` holatida qoladi va bajarilgan deb hisoblanmaydi. Demo davri chegarasi kuzatuv oynasidan uzun bo'lmasligi kerak.

Namuna:

```text
/live_check sozla | data/strategy_notes.docx | 30 | 14 | 1,2 | 95 | 90 | 60
```

`/live_check` tasdiqlangan chegaralar va oxirgi kuzatuv oynasidagi jurnalni solishtiradi. Strategiya hujjati mezoni egasining manba va tasdig'iga asoslanadi; fayl mazmuni mustaqil tekshirilmaydi. Backtest soni, demo davri va foyda omili, risk qoidasi belgilarining to'liqligi hamda intizom foizi `trade_journal` ID raqamlari bilan ko'rsatiladi. Risk qoidasi belgisi bo'lmagan eski yozuv mezonni `Ma'lumot yetarli emas` qiladi. Sana oralig'i Asia/Tashkent bo'yicha hisoblanadi. Har mezonda chegara, kuzatilgan qiymat, manba va holat chiqadi; natija SQLite dagi o'quv hisobotiga saqlanadi.

Holatlar: `Bajarildi`, `Chegaradan past`, `Ma'lumot yetarli emas` va `Chegara belgilanmagan`. Hatto beshala mezon bajarilsa ham natija faqat o'quv hisobotidir. LifeOS brokerga ulanmaydi, buyurtma yubormaydi va AI savdo signali bermaydi. W08-L02 sinov natijasi [sinov qaydida](docs/w08_l02_test_natijalari.md) yuritiladi.

## W08-L03 Til mashqlari, IELTS va lug'at kartalari

`/lang en`, `/lang de` va `/lang ru` tanlangan tilning mashg'ulotlari hamda kartalarini ko'rsatadi. Buyruq faqat egasining shaxsiy chatida ishlaydi. Mashq qaydida til, ko'nikma, Asia/Tashkent bo'yicha sana, daqiqa va qisqa izoh saqlanadi. Ko'nikmalarni `yozish`, `gapirish`, `oqish`, `tinglash`, `grammatika` yoki `lugat` deb kiriting.

Nemis tili mashqi namunasi:

```text
/lang mashq de | gapirish | 25 | Perfekt mavzusida savollar
```

Ruxsatli maqoladan aynan beshta noyob karta kiriting. Har bir karta `so'z=ma'no` shaklida, kartalar esa nuqtali vergul bilan ajratiladi. HTTPS havola va foydalanish ruxsati manbasining qisqa qaydi shart. LifeOS maqolani yuklab olmaydi yoki qayta tarqatmaydi. Bir maqolani qayta import qilish ikkinchi nusxalarni yaratmaydi. Yangi kartaning dastlabki takrorlash sanasi keyingi kun qilib qo'yiladi.

```text
/lang kartalar en | Maqola sarlavhasi | https://manba.example/maqola | Ruxsat yoki litsenziya qaydi | word=ma'no;word=ma'no;word=ma'no;word=ma'no;word=ma'no
```

IELTS mashq bahosi AI bergan natijani alohida yozadi; rasmiy sertifikat esa sana, umumiy band va to'rtta ko'nikma bandi bilan mustaqil turda saqlanadi. Baholar o'zaro qo'shilmaydi va AI mashq bahosi rasmiy ko'rsatkich o'rniga o'tmaydi. Ingliz tili hisobotida 7,0 maqsadi faqat eng so'nggi rasmiy umumiy band bilan solishtiriladi. Quyidagi buyruq AI bergan bahoni qayd etadi, AI xizmatiga matn yubormaydi:

```text
/lang ielts_ai | yozish | 6,5 | baholash javobining manbasi
/lang ielts_rasmiy | YYYY-MM-DD | umumiy | tinglash | oqish | yozish | gapirish | sertifikat manbasi
```

IELTS bandlari 0 dan 9 gacha, 0,5 qadamda kiritiladi. Til mashqlari faqat tanlangan til hisobotida chiqadi; masalan, `/lang de` inglizcha qaydlarni ko'rsatmaydi. Sxema 17-migratsiyada qo'shilgan. W08-L03 sinov natijalari [sinov qaydida](docs/w08_l03_test_natijalari.md) yuritiladi.

## W08-L04 Germaniya Work and Travel 2027

`/wat` faqat Germaniya 2027 Work and Travel dasturining navbatdagi ochiq bosqichini ko'rsatadi. Bosqichlar imkoniyatni tekshirish, ish beruvchidan javob va hujjatlardir. Dastur talabi `Tekshirish kerak` holatida boshlanadi. Bot huquqiy talablarni yoki havolaning rasmiyligini o'zi tasdiqlamaydi.

Bosqichni qo'shish uchun talab matni, rasmiy manba nomi va HTTPS havolasini kiriting. Hali manba topilmagan bo'lsa manba maydonlariga `-` yozing. Visalab izohi alohida qo'shimcha sifatida saqlanadi va rasmiy talab deb ko'rsatilmaydi:

```text
/wat_add imkoniyat | 2027 dasturiga moslikni tekshirish | - | - | - | - | Rasmiy shartlarni manbadan tekshirish | Visalab izohi bo'lsa kiriting yoki - | -
```

Rasmiy sahifani egasi tekshirgach `/wat_tekshir ID | manba nomi | HTTPS havola | YYYY-MM-DD` buyrug'i bilan qayd etadi. Bu egasining tekshiruv qaydi; bot havolani ochib tekshirmaydi. Tekshirilmagan bosqichni `/wat_yop ID` bilan yopib bo'lmaydi. Yopilgach `/wat` navbatdagi ochiq bosqichni ko'rsatadi.

Ish beruvchiga xat matnini `/wat_xat ID | qabul qiluvchi | mavzu | matn` bilan saqlang. `/wat_xat ID` oxirgi qoralamani ko'rsatadi. Bot xatni yubormaydi; egasi matnni ko'rib, o'zi yuboradi. Dastur bosqichlari va xat qoralamalari 19-migratsiyada saqlanadi. W08-L04 jonli viza tekshiruvi emas; hech qanday talab yoki ruxsat maqomi oldindan tasdiqlanmagan.

## W08-L05 Logistika va YHQ tayyorgarligi

`/logistics` SRC-13 `Trucking courses` yo'nalishidagi ikki modulni, tugash sanalarini va bajarilish progressini ko'rsatadi. Har bir modul uchun buyruqni alohida kiriting:

```text
/logistics_add Yuk hujjatlari | 2027-02-01 | SRC-13 mahalliy kurs materiali
/logistics_add Dispetcherlik asoslari | 2027-03-01 | SRC-13 mahalliy kurs materiali
/logistics_done ID
```

Ikki modul rejasi bo'yicha bir modul tugaganda progress `1/2` bo'ladi. Bir xil modul qayta kiritilsa dublikat ochilmaydi. Terminlarni avval W08-L03 dagi `/lang kartalar en ...` yoki `/lang kartalar de ...` bilan mavjud `vocab_cards` jadvaliga kiriting, keyin modulga bog'lang:

```text
/logistics_terms 1 | en | 3,4,5
/logistics_terms 2 | de | 6,7
```

`/yhq_quiz` yoki `/yhq_quiz 10` ko'pi bilan o'nta savoldan iborat sinovni boshlaydi. Savollar O'zbekiston Respublikasi Vazirlar Mahkamasining 2022-yil 12-apreldagi 172-son qarori bilan tasdiqlangan Yo'l harakati qoidalariga asoslangan; bank 2026-12-14 sanasida tekshirildi. Har javobdan so'ng izoh, qoida bandi va LexUZ havolasi ko'rsatiladi. Tugma takror bosilsa javob qayta hisoblanmaydi. Sinov ta'lim uchun mo'ljallangan; rasmiy imtihon savollari to'plami yoki huquqiy maslahat emas. Qoidalar yangilansa, savol banki qayta tekshirilib migratsiya bilan yangilanishi kerak.

W08-L05 ma'lumotlari 20-migratsiyada saqlanadi. Avtomatik sinov va tashqi hujjat tekshiruvi holatlari [sinov qaydida](docs/w08_l05_test_natijalari.md) yuritiladi.

## W08-L06 Mutolaa, sport va tiklanish qaydlari

Mutolaa uchun `/mutolaa Kitob nomi | sahifa yoki daqiqa | miqdor | YYYY-MM-DD ixtiyoriy` buyrug'idan foydalaning. `/read` ham qisqa nom sifatida ishlaydi. Masalan:

```text
/mutolaa Atom odatlar | sahifa | 12 | 2026-12-14
/mutolaa Odatlar kuchi | sahifa | 8 | 2026-12-14
```

`/mutolaa` matnsiz yuborilsa, oxirgi 7 kunning sahifa va mutolaa daqiqalari yig'indisini ko'rsatadi. Sahifa va daqiqa alohida hisoblanadi.

Kunlik sport va tiklanish qaydi quyidagicha kiritiladi:

```text
/salomatlik 30 | 4 | - | 2026-12-14
```

Bu misolda 30 daqiqalik sport va foydalanuvchi kiritgan 4/5 charchoq bahosi saqlanadi. Ekran vaqti `-` bo'lsa, u `NULL` bo'lib qoladi va hisobotda `kiritilmagan` deb chiqadi; kiritilgan daqiqalargina jamlanadi. Bir sanada qayd qayta yuborilsa, sport va charchoq qiymati yangilanadi, avval kiritilgan ekran vaqti esa yangi qiymat berilmaguncha saqlanadi.

`/sport` ham shu qayd uchun qisqa buyruq sifatida ishlaydi.

`/note` salomatlik qaydi bor bo'lsa sport, charchoq va ekran vaqtini kun yakuni matniga qo'shadi. Charchoq 4 yoki 5 deb kiritilganida qayd avval saqlanadi, keyin qisqa sayrni ixtiyoriy vazifa sifatida qo'shish taklif qilinadi. Rad etish qarori qaydga ta'sir qilmaydi; qabul qilingandagina bitta sayr vazifasi yaratiladi.

`/review` boshlanishida haftalik mutolaa sahifalari va daqiqalari, sport daqiqalari va kunlari ko'rsatiladi. AI tahliliga shu haftalik yig'indilar boradi; kitob nomlari, kunlik salomatlik yozuvlari, charchoq baholari va ekran vaqti Gemini ga yuborilmaydi. Yakuniy hisobotda charchoq baholari va faqat kiritilgan ekran vaqti egasiga ko'rsatiladi. Bu ma'lumotlar tibbiy xulosa bermaydi. W08-L06 jadvallari 21-migratsiyada yaratiladi; sinov tafsilotlari [W08-L06 sinov qaydida](docs/w08_l06_test_natijalari.md) keltiriladi.

## W08-L07 Shaxsiy sohalar haftalik tahlilga qo'shildi

`/review` haftaning tegishli jadvallaridan faktlarni o'qib, har bir sohani mustaqil hisoblaydi. Manba va sana qoidalari:

| Hisobot bo'limi | Manba jadvali | Hisoblash qoidasi |
| --- | --- | --- |
| Bajarilgan va qolgan vazifalar | `tasks` | Bajarilganlar `completed_at` ning Toshkent sanasi bilan, qolganlar joriy `pending` holati bilan olinadi. |
| Kunlik reja va qayd | `daily_plans`, `daily_notes` | `plan_date` va `note_date` haftalik sana oralig'ida bo'lishi kerak. |
| Demo va backtest | `trade_journal` | `created_at` Toshkent sanasiga o'tkaziladi; faqat son, yutuq/zarar va R yig'indilari hisobotga kiradi. Real savdo turi yo'q. |
| Til mashqlari | `language_tracker` | Faqat `activity_type='practice'`; `practice_date`, `language` va daqiqa bo'yicha `en`, `de`, `ru` alohida sanaladi. IELTS AI bahosi va rasmiy natija mashq hisobiga qo'shilmaydi. |
| Germaniya Work and Travel 2027 | `program_milestones` | `DE`, `Germaniya Work and Travel`, 2027 va egasining `created_by` yozuvlari; yangi, ochiq va shu haftada tugatilgan bosqichlar ajratiladi. |
| YHQ javoblari | `yhq_quiz_attempts`, `yhq_quiz_items` | Faqat egasining `user_id` qiymati. Sinov va javob vaqti Toshkent sanasiga o'tkaziladi; faqat javoblar soni, to'g'ri va xato miqdori olinadi. Savol va tanlov matni AI ga yuborilmaydi. |
| Mutolaa va sport | `reading_log`, `wellness_log` | O'qilgan sahifa/daqiqa, sport daqiqasi, charchoq va ixtiyoriy ekran vaqti alohida hisoblanadi. |

Ma'lumot bo'lmagan bo'lim hisobotda `qayd yo'q` deb ko'rinadi. U boshqa bo'limlarning yig'indisiga ta'sir qilmaydi. AI ga shaxsiy soha jadvallarining xom qatorlari emas, tekshirilgan haftalik yig'indilari yuboriladi. `/review` oldin tasdiqlangan haftani qayta ochsa, saqlangan arxiv matnini ko'rsatadi; tasdiqlangan yozuvni qayta hisoblamaydi.

Tekshiruv qaydi: [W08-L07 integratsion sinovi va v1.5](docs/w08_l07_test_natijalari.md). Natija demo +2R, ingliz tili 25 daqiqa, Germaniya 2027 bo'yicha bitta ochiq bosqich, YHQ 2 javobdan 1 to'g'ri/1 xato hamda sport 30 daqiqa sinov yozuvlari bilan taqqoslandi. Nemis tili bo'sh qoldirilgan ikkinchi sinovda `qayd yo'q` chiqdi, qolgan raqamlar o'zgarmagan. Bu avtomatik, vaqtinchalik baza va soxta Telegram bilan o'tkazilgan sinov; jonli Telegram, Gemini yoki tashqi manba aloqasini tasdiqlamaydi.

## W09-L01 Kontent navbati va egasi tasdig'i

Nashr qoralamalari `content_queue` jadvalida egasining shaxsiy chatidan boshqariladi. Hozircha quyidagi to'rtta brend tanlanadi: `Hisobot`, `Dominant FX`, `Bayzak0f` va `Fiscaluxe`. Platforma turi, aniq kanal yoki manzil va vaqt mintaqasi ko'rsatilgan nashr vaqti majburiy.

```text
/post_draft Hisobot | telegram | @hisobot_kanali | 2027-01-15T19:00:00+05:00 | Haftalik xulosa | Tasdiqlangan ommaviy matn
/post_queue
/post_edit ID | @yangi_manzil | 2027-01-16T19:00:00+05:00 | Yangi sarlavha | Yangi matn
```

Qoralama oldindan ko'rinishida brend, platforma, kanal, Toshkent vaqtidagi reja va yakuniy matn ko'rsatiladi. Ommaviy maydonlar `title`, `body`, `hashtags` va `source_urls` bilan cheklanadi. Noma'lum maydonlar, jumladan sinovdagi maxfiy maydon, saqlanmaydi va ko'rinmaydi. Xuddi shu brend, platforma, manzil, matn va vaqtdagi faol qoralama takror yaratilmaydi.

`Tasdiqlash` faqat egasi oldindan ko'rgan ayni versiyani tasdiqlaydi. Matn, manzil yoki vaqt tahrirlanganda versiya oshadi va oldingi tugma yaroqsiz bo'ladi. `Rad etish` e'lon qilish huquqini bermaydi. W09-L01 da tashqi nashr adapteri ulanmagan edi; W09-L02 da faqat Telegram sinov kanali uchun adapter qo'shildi. Jadval va o'tish qoidalari [ma'lumotlar sxemasi hujjatida](docs/database_schema.md) yozilgan.

Sinov tafsilotlari [W09-L01 sinov qaydida](docs/w09_l01_test_natijalari.md) berilgan.

## W09-L02 Hisobot kanaliga tasdiqli nashr

`.env` fayliga `HISOBOT_TEST_CHANNEL_ID` qiymatini qo'shing. Qiymat `@kanal_nomi` yoki Telegram kanalining manfiy ID raqami bo'lishi mumkin. Botni sinov kanaliga post yozish huquqi bilan qo'shing; sozlama bo'lmasa qoralama tayyorlash va nashr qilish yopiq qoladi. Kanal manzili qoralamada ko'rsatiladi va tasdiqlashda o'sha sozlamaga tengligi tekshiriladi.

```text
/hisobot_kunlik Birinchi yutuq | Ikkinchi yutuq | Uchinchi yutuq
/hisobot_haftalik
/post_queue
```

Kunlik qoralama Toshkent sanasidagi `done` vazifalar sonini umumiy vazifalar jadvalidan oladi va faqat buyruqda egasi kiritgan 1–3 yutuqni qo'shadi. Vazifalar jadvalida hozircha muallif ID si yo'q; shu sabab son umumiy jadval uchun, faqat egasining vazifalari uchun emas. `daily_notes` yoki boshqa xom shaxsiy qaydlar o'qilmaydi. Haftalik qoralama faqat oxirgi tasdiqlangan `/review` yozuvidagi AI xulosasini oladi; javoblar JSON va kunlik qaydlar postga qo'shilmaydi. Qoralamada manba va sana ham ko'rsatiladi.

Qoralama egasining shaxsiy chatida yakuniy matn va sinov kanali bilan chiqadi. `Tahrirlash` eski tasdiqni darhol bekor qiladi; yangi matnni `/post_edit ID | manzil | ISO vaqt | sarlavha | matn` bilan kiriting. `Bekor qilish` qoralamani nashrga yaroqsiz qiladi. `Tasdiqlash` tugmasi belgilangan vaqti kelgan qoralamani faqat `HISOBOT_TEST_CHANNEL_ID` kanaliga bir marta yuboradi. Telegram qaytargan `message_id` `content_queue.external_message_id` maydonida saqlanadi va `/post_queue` da ko'rinadi.

Takroriy kunlik buyruq va bir xil haftalik tahlil manba kaliti bilan dublikat bo'lmaydi. Har bir post uchun alohida nashr urinishi saqlanadi; javob noaniq bo'lsa bot qayta yubormaydi va egaga kanalni qo'lda tekshirishni aytadi. Kelajak vaqtli qoralamani vaqti kelmaguncha tasdiqlab bo'lmaydi; avtomatik rejalashtirilgan yuborish bu bosqichga kirmaydi. Jonli sinov uchun bot sinov kanalida post yozish huquqiga ega bo'lishi, keyin egasi post qoralamasini ko'rib tasdiqlashi kerak.

W09-L02 sinovlari va ochiq tashqi talablar: [sinov qaydi](docs/w09_l02_test_natijalari.md).

## W09-L03 Dominant FX demo va VIP obunalar

`.env` faylingizga alohida `DOMINANT_FX_OPEN_TEST_CHANNEL_ID` va `DOMINANT_FX_VIP_TEST_CHANNEL_ID` manzillarini kiriting. Ular `@kanal_nomi` yoki Telegram kanalining manfiy ID raqami bo'lishi mumkin; qiymatlar bir-biridan farq qilishi shart. Bot ikkala test kanalida xabar yuborish huquqiga ega bo'lsin. Ushbu bo'lim uchun haqiqiy `.env` faylini tahrirlamang va kalitlarni chatga yubormang.

```text
/dfx_demo vip | EURUSD | hajm tahlili | 2026-12-16T18:30:00+05:00 | demo grafik | Hajm oshganini kuzatdim | Hajm va narxni solishtirishni o'rgandim | - | -
/dfx_demo ochiq | EURUSD | hajm tahlili | 2026-12-16T18:30:00+05:00 | demo grafik | Hajm oshganini kuzatdim | Hajm va narxni solishtirishni o'rgandim | 1.05 | yuqoriga
```

Maydonlar tartibi: kanal turi, bozor vositasi, tahlil turi, muallif qayd etgan vaqt, manba, kuzatuv, o'quv izohi, ixtiyoriy kirish narxi va ixtiyoriy yo'nalish. Narx yoki yo'nalish berilmasa `-` kiriting; bu qatorlar qoralama va AI so'roviga qo'shilmaydi. AI faqat kuzatuv va o'quv izohini tahrirlaydi, yangi fakt, raqam, narx, yo'nalish, prognoz yoki tavsiya qo'shmaydi. Har bir post faqat demo o'quv kuzatuvi bo'lib qoladi. Oldindan ko'rishda kanal turi va manzili ko'rsatiladi. Egasi tasdiqlagandan keyin post aynan mos ochiq yoki VIP test kanaliga bir marta yuboriladi; Telegram xabar ID si navbatda saqlanadi.

VIP yozuvlari alohida jadvalda turadi va egasining shaxsiy chatidan boshqariladi:

```text
/vip_add Obunachi belgisi | YYYY-MM-DD
/vip_list
/vip_update ID | YYYY-MM-DD | faol/to'xtat/bekor
```

Obunachi ismi o'rniga maxfiy bo'lmagan ichki belgi kiriting. `/vip_list` va yaqin tugash eslatmalari faqat egaga ko'rinadi; obunachi ma'lumoti ommaviy postga, AI so'roviga yoki jurnalga qo'shilmaydi. `VIP_EXPIRY_WARNING_DAYS` standart holatda 7 kun. `daily_reminder.py` egasiga ertalabki shaxsiy eslatmada shu oynaga tushgan faol obunalarni ko'rsatadi. Sinovlar soxta Telegram va vaqtinchalik SQLite bazasi bilan bajariladi; jonli nashr uchun `.env` sozlamalari, kanalga bot qo'shish va egasining tasdig'i talab qilinadi.

W09-L03 tekshiruv natijalari: [sinov qaydi](docs/w09_l03_test_natijalari.md).

## W09-L04 Bayzak0f ovoz kartasi va shaxsiy post qoralamasi

Ovoz kartasini tuzish uchun muallifning o'zi yozgan uchta postni bittadan shaxsiy chatda yuboring:

```text
/uslub_namuna Birinchi o'zingiz yozgan post matni...
/uslub_namuna Ikkinchi o'zingiz yozgan post matni...
/uslub_namuna Uchinchi o'zingiz yozgan post matni...
/uslub
/post bayzak0f Bugun birinchi botimni sinadim
```

Namunalar faqat uchalasi kelguncha bot xotirasida vaqtincha turadi. Ular bazaga yozilmaydi va AI provayderiga yuborilmaydi. Bazada faqat murojaat shakli, ruxsat etilgan odatiy uslubiy iboralar, jumla uzunligi hamda savol/undov ishlatilgani kabi umumiy belgilar saqlanadi. Uslubiy iboralar xavfsiz ro'yxat bilan cheklangan; shu sabab namunalardagi ism, joy, sana, g'oya va boshqa shaxsiy tafsilotlar kartaga o'tmaydi. `/uslub_tozalash` saqlangan kartani hamda kutayotgan namunalarni o'chiradi.

`/post` uchun AI ga faqat yangi g'oya va umumlashtirilgan ovoz kartasi yuboriladi. So'rov `sensitive` deb belgilanadi va boshqa provayderga o'tishga ruxsat bermaydi. Qoralama bitta jumla, o'zbek lotin yozuvi, berilgan g'oyadagi mazmun va kiritilgan raqamlar bo'yicha tekshiriladi; yangi voqea yoki fakt aniqlansa qoralama navbatga tushmaydi. Egasi oldindan ko'rinishdagi `Tahrirlash`, `Tasdiqlash` yoki `Bekor qilish` tugmalaridan foydalanadi. Tahrirlangan Bayzak0f matnini `/post_edit ID | yangi matn` bilan yuboring. Har tahrir yangi versiya yaratib, eski tugmani yaroqsiz qiladi. Tasdiqdan so'ng matn faqat `content_queue` ichki arxivida `approved` bo'ladi; hech bir kanalga yuborilmaydi. Boshqa nashr adapterlari ichki platformani qabul qilmaydi.

Bayzak0f buyruqlari faqat egasining shaxsiy chatida ishlaydi. Bot sinovi vaqtinchalik SQLite bazasi va soxta Telegram bilan avtomatlashtiriladi; jonli Telegram oqimi bu qayd bilan tasdiqlanmaydi.

W09-L04 tekshiruv natijalari: [sinov qaydi](docs/w09_l04_test_natijalari.md).

## W09-L05 Fiscaluxe uchun uch platformali media qoralamalari

`/media` egasining W07-L03 dagi ruxsati tasdiqlangan `news` dayjest yozuvlarini ko'rsatadi. Manbada asl havola, nashr sanasi, mazmunli xulosa va alohida `Tekshirilgan raqamlar: ...` qatori bo'lishi kerak. Ushbu qatorga faqat egasi asl manbadan tekshirgan raqamlarni kiriting. Ruxsat manbasi yo'q yoki bekor bo'lgan yozuv ishlatilmaydi.

```text
/media
/media 14 | karusel | shorts | 2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | 2026-12-20T21:00:00+05:00
/media_holat 3
/post_edit 41 | Muallif tahrir qilgan yangi matn
```

`/media` buyrug'idagi `14` ruxsatli manba ID si. Instagram uchun `karusel` yoki `reels`, YouTube uchun `shorts` yoki `video5` tanlanadi. Uch vaqt har platforma uchun mustaqil va vaqt mintaqasi bilan ISO shaklida beriladi. Dastur uchta alohida `content_queue` yozuvini va ularni bog'laydigan bitta kampaniya yozuvini yagona tranzaksiyada yaratadi. Har qoralamada manba havolasi va nashr sanasi saqlanadi. AI faqat W07 xulosasidagi tekshirilgan raqamlarni ishlata oladi; javobdagi yangi raqam rad etilib, qoralama saqlanmaydi.

Karusel 5–7 slayddan iborat. Reels taxminan 45 soniyaga mo'ljallanib 350–850 belgi oralig'ida bo'ladi; YouTube Shorts 900 belgidan oshmaydi, besh daqiqalik ssenariy 2400–2700 belgi bo'ladi. Har uch matnda kamida bitta aynan bir xil tekshirilgan raqam bo'lishi shart. Avtomatik qo'shilgan slayd tartib raqamlari fakt raqami hisoblanmaydi.

Telegram, Instagram va YouTube oldindan ko'rinishlari alohida xabarlarda chiqadi. Har birining `Tahrirlash`, `Tasdiqlash` va `Bekor qilish` tugmasi faqat o'sha platforma yozuviga ta'sir qiladi. Tasdiqdan oldin manba ruxsati yana tekshiriladi. Platforma ulanishlari bu darsda sozlanmagan: tasdiq faqat `approved` holatini qayd etadi va hech qanday kanalga post yubormaydi. Qoralamani tahrirlashda `/post_edit ID | yangi matn` manba havolasi va tekshirilgan raqamlar ro'yxatini saqlab qoladi.

W09-L05 tekshiruv natijalari: [sinov qaydi](docs/w09_l05_test_natijalari.md).

## W09-L06 Kontent kalendari va media vaqt byudjeti

`/content_calendar [YYYY-MM-DD]` Toshkent vaqti bo'yicha tanlangan haftadagi postlarni, kanal yoki platformani, nashr vaqtini, holatini va alohida rejalashtirilgan tayyorlov blokini ko'rsatadi. Sana berilmasa joriy hafta chiqadi. Tayyorlov bloki `data/lifeos.db` bazasidagi universitet darslari, qo'lda band vaqtlar, tasdiqlangan kunlik reja bloklari va boshqa media tayyorlovlari bilan birga band vaqt sifatida tekshiriladi.

Avval haftalik tayyorlov daqiqasi chegarasini dushanba sanasi bilan belgilang. So'ng post ID si, tayyorlash davomiyligi, xohlasangiz eng erta sana va kundalik bo'sh vaqt oralig'ini bering:

```text
/media_budget 2026-12-21 | 180
/media_prepare 41 | 30 | 2026-12-21 | 08:00-22:00
/content_calendar 2026-12-21
/content_move 41 | 2026-12-22T19:00:00+05:00
```

`/media_prepare` sana va vaqt oralig'i berilmasa bugundan boshlab, har kuni 08:00–22:00 oralig'idan nashr vaqtidan oldingi eng yaqin mos bo'sh intervalni tanlaydi. Dars yoki boshqa band vaqt kesishsa keyingi bo'sh interval ko'rib chiqiladi. Haftalik chegaradan oshadigan ajratish saqlanmaydi va oshish miqdori ko'rsatiladi. Media tayyorlov bloklari `/plan` bo'sh vaqt hisobiga ham qo'shiladi. Qoralama rad etilsa yoki bekor qilinsa uning kelajakdagi tayyorlov vaqti va byudjet bandi ozod qilinadi.

`/content_move` nashr vaqtini Asia/Tashkent vaqt mintaqasi qo'shilgan ISO shaklida oladi. Nashr tayyorlov tugashidan oldinga qo'yilmaydi. Vaqt o'zgarsa yangi nusxa yaratiladi va oldingi tasdiq bekor bo'ladi; nashrdan oldin yangi ko'rinish qayta tasdiqlanadi. Kalendar haftasi nashr yoki tayyorlov sanasi shu haftaga tushgan postlarni ko'rsatadi.

W09-L06 tekshiruv natijalari: [sinov qaydi](docs/w09_l06_test_natijalari.md).

## W09-L07 v1.6 nashr navbati, noaniq natijani tekshirish va tiklash

Nashrga ruxsat berilgan Telegram postlari uchun SQLite navbatida bitta jarayon yuborish urinishini egallaydi. Qayta bosilgan yoki eskirgan tasdiq eski qoralamani yubormaydi. Yuborish vaqtidagi aloqa uzilishi, Telegram xatosi yoki dastur jarayoni to'xtashi natijani noaniq qoldirishi mumkin. Bunday holat `/post_queue` da `tekshirish kerak` deb ko'rsatiladi va LifeOS o'zi qayta yubormaydi.

Egasining shaxsiy chatida ko'rsatilgan manzilni ochib, post bor-yo'qligini tekshiring:

```text
/post_check 41
/post_check 41 | 1 | yuborildi | 154
/post_check 41 | 1 | yuborilmadi
/post_retry 41
```

Post topilsa `/post_check ID | urinish | yuborildi | Telegram_xabar_ID` shaklida haqiqiy xabar ID sini kiriting. LifeOS xabar ID si, urinish raqami, natija, tekshirgan egani va qoralama ID hamda versiyasini bog'lab saqlaydi; navbat `e'lon qilingan` holatiga o'tadi. Post topilmasa `/post_check ID | urinish | yuborilmadi` deb qayd qiling. Bu amal postni yubormaydi; u egasining qarorini tarixga yozadi va keyingi yuborishga yo'l ochadi. Faqat kanalni yana tekshirib, ongli ravishda tanlaganingizdan so'ng `/post_retry ID` ni yuboring. Har bir yangi urinish yangi raqam oladi. Eskirgan urinish raqami bilan berilgan qaror rad etiladi.

Qayta tiklash tartibi:

1. Yangi sxemani ishga tushirishdan oldin `python backup_database.py` buyrug'i bilan bazani zaxiralang.
2. LifeOS yoki rejalashtirilgan vazifalarni vaqtincha to'xtating. Kerakli zaxira faylini alohida tekshiruv bazasiga tiklang:

```powershell
python backup_database.py --restore .\data\backups\lifeos_2026-12-18.db --to .\data\lifeos_restore_check.db
python -c "import sqlite3; c=sqlite3.connect(r'data/lifeos_restore_check.db'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"
```

3. Natija `ok` bo'lsa, LifeOS'ni shu alohida faylga yo'naltirib ishga tushiring va `content_queue` hamda `content_publication_attempts` yozuvlarini tekshiring. Tiklash kerak deb topilsa, xizmatni to'xtatib turing va hozirgi `data/lifeos.db` faylini boshqa nom bilan saqlang. So'ng faqat tekshirilgan zaxira faylini asosiy manzilga ko'chiring. `LIFEOS_DB_PATH` boshqa manzilni ko'rsatsa, o'sha manzildan foydalaning. `backup_database.py --restore` asosiy bazani to'g'ridan-to'g'ri almashtirmaydi.

Hisobot va Dominant FX nashri faqat sozlangan Telegram sinov manzillariga boradi. Dominant FX ochiq va VIP manzillari alohida bo'lishi shart. Bayzak0f tasdig'i ichki arxiv uchun, Fiscaluxe tasdig'i esa platformalar bo'yicha alohida holat qaydi uchun ishlaydi; ular Telegram, Instagram yoki YouTube ga yubormaydi. Ushbu relizda haqiqiy Telegram kanaliga yuborish va Instagram/YouTube ulanishi jonli tekshirilmadi.

v1.6 integratsion natijalari va ochiq ulanishlar: [reliz qaydi](docs/v1.6_release_notes.md).
W09-L07 sinov dalillari: [integratsion sinov qaydi](docs/w09_l07_test_natijalari.md).
