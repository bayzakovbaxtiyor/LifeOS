import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, BotCommand
from telebot.apihelper import ApiTelegramException
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database
from ai_planner import (
    AIPlannerError,
    haftalik_tahlil_tuzish,
    reja_taklifini_tuzish,
    tekshir_ai_api_kaliti,
)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID", "").strip()
BOT_ACCESS_MODE = os.getenv("BOT_ACCESS_MODE", "public").strip().lower()
REMINDER_TIME = os.getenv("REMINDER_TIME", "08:00").strip()
REMINDER_TIMEZONE = os.getenv("TIMEZONE", "Asia/Tashkent").strip()

if not BOT_TOKEN:
    raise ValueError(".env faylida TELEGRAM_BOT_TOKEN sozlanmagan. Telegram bot tokenini shu faylga kiriting.")
if BOT_ACCESS_MODE not in {"public", "owner"}:
    raise ValueError("Xato: BOT_ACCESS_MODE qiymati public yoki owner bo'lishi kerak!")
if BOT_ACCESS_MODE == "owner" and (not ALLOWED_USER_ID.isdigit() or int(ALLOWED_USER_ID) <= 0):
    raise ValueError("Owner rejimida .env faylidagi ALLOWED_USER_ID musbat raqam bo'lishi kerak.")
try:
    tekshir_ai_api_kaliti()
except AIPlannerError as xato:
    raise ValueError(str(xato)) from None

bot = telebot.TeleBot(BOT_TOKEN)
logger = logging.getLogger("lifeos.telegram_bot")
TELEGRAM_XABAR_ENG_KATTA = 3800
PENDING_PLANS = {}
PENDING_PLANS_LOCK = threading.Lock()
PENDING_REVIEWS = {}
PENDING_REVIEWS_LOCK = threading.Lock()
AI_SOROV_COOLDOWN_SECONDS = 20
AI_SOROV_LOCK = threading.Lock()
AI_SOROVLAR_FAOL = set()
AI_OXIRGI_SOROV = {}
HAFTALIK_SAVOLLAR = (
    "Bu hafta qaysi 3 ta muhim natijaga erishdingiz?",
    "Nimalar bajarilmay qoldi va asosiy sababi nima?",
    "Vaqt va e'tiboringiz ko'proq qayerga ketdi, qaysi yo'nalishda o'sdingiz?",
    "Nimani davom ettirish, to'xtatish yoki o'zgartirish kerak?",
    "Kelasi haftadagi eng muhim 3 ta maqsadingiz nima?",
)

def ai_sorovga_ruxsat_olish(user_id):
    """Foydalanuvchi kutish vaqtini va umumiy parallel so'rovni boshqaradi."""
    hozir = time.monotonic()
    with AI_SOROV_LOCK:
        oxirgi = AI_OXIRGI_SOROV.get(user_id)
        if oxirgi is not None:
            qolgan = AI_SOROV_COOLDOWN_SECONDS - (hozir - oxirgi)
            if qolgan > 0:
                return False, max(1, int(qolgan + 0.999))
        if AI_SOROVLAR_FAOL:
            return False, AI_SOROV_COOLDOWN_SECONDS
        AI_SOROVLAR_FAOL.add(user_id)
        AI_OXIRGI_SOROV[user_id] = hozir
        if len(AI_OXIRGI_SOROV) > 256:
            chegara = hozir - AI_SOROV_COOLDOWN_SECONDS
            AI_OXIRGI_SOROV.update(
                {foydalanuvchi: vaqt for foydalanuvchi, vaqt in AI_OXIRGI_SOROV.items() if vaqt >= chegara}
            )
        return True, 0


def ai_sorov_yakunlandi(user_id):
    with AI_SOROV_LOCK:
        if user_id in AI_SOROVLAR_FAOL:
            AI_SOROVLAR_FAOL.discard(user_id)
            AI_OXIRGI_SOROV[user_id] = time.monotonic()


def ai_kutish_matni(soniya):
    return f"AI so'rovi chekloviga yetdingiz. {soniya} soniya kutib, qayta urinib ko'ring."



def baza_xatosini_qayd_et(xato, amal):
    logger.warning("Baza amali bajarilmadi: amal=%s, xato_turi=%s", amal, type(xato).__name__)


def ruxsat_bormi(user_id):
    if BOT_ACCESS_MODE == "public":
        return True
    return str(user_id) == ALLOWED_USER_ID


def ruxsat_yoq(message):
    bot.reply_to(message, "Ruxsat yo'q")


def eslatma_egasimi(user_id):
    return ALLOWED_USER_ID.isdigit() and str(user_id) == ALLOWED_USER_ID


def eslatma_vakti_togrimi():
    try:
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", REMINDER_TIME):
            return False
        ZoneInfo(REMINDER_TIMEZONE)
        return True
    except (ValueError, ZoneInfoNotFoundError):
        return False


def telegram_matnni_bolaklash(matn, limit=TELEGRAM_XABAR_ENG_KATTA):
    matn = (matn or "").strip()
    if not matn:
        return ["AI reja matni bo'sh qaytdi."]

    bolaklar = []
    boshlanish = 0
    while boshlanish < len(matn):
        oxiri = boshlanish
        oxirgi_qulay_joy = None
        birliklar = 0

        while oxiri < len(matn):
            belgi = matn[oxiri]
            belgi_birligi = 2 if ord(belgi) > 0xFFFF else 1
            if birliklar + belgi_birligi > limit:
                break
            birliklar += belgi_birligi
            oxiri += 1
            if belgi in ("\n", " ") and birliklar >= limit // 2:
                oxirgi_qulay_joy = oxiri

        if oxiri < len(matn) and oxirgi_qulay_joy:
            oxiri = oxirgi_qulay_joy
        if oxiri == boshlanish:
            oxiri += 1

        bolak = matn[boshlanish:oxiri]
        if bolak:
            bolaklar.append(bolak)
        boshlanish = oxiri

    return bolaklar


def telegramdagi_reja_xatosini_qayd_et(xato, amal):
    logger.warning(
        "Telegramga reja yuborilmadi: amal=%s, kod=%s, xato_turi=%s",
        amal,
        getattr(xato, "error_code", "noma'lum"),
        type(xato).__name__,
    )


def add_buyrug_maydonlarini_olish(qism):
    """/add uchun soha, nom, ustuvorlik va muddatni ajratadi."""
    bolaklar = [bolak.strip() for bolak in qism.split("|")]
    if not 2 <= len(bolaklar) <= 4:
        raise ValueError(
            "Format: /add Soha | Vazifa nomi | Ustuvorlik (1-3) | Muddat (YYYY-MM-DD)"
        )
    soha, nom = bolaklar[:2]
    if not soha or not nom:
        raise ValueError("Soha va vazifa nomi bo'sh bo'lmasligi kerak.")

    ustuvorlik = 2
    if len(bolaklar) >= 3 and bolaklar[2]:
        if not bolaklar[2].isdigit():
            raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")
        ustuvorlik = int(bolaklar[2])
    if ustuvorlik not in (1, 2, 3):
        raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")

    muddat = None
    if len(bolaklar) == 4 and bolaklar[3] and bolaklar[3] != "-":
        muddat = bolaklar[3]
    return soha, nom, ustuvorlik, muddat


def tahrir_maydonlarini_olish(qism):
    """/edit va inline tahrirlash uchun o'zgartiriladigan maydonlarni ajratadi."""
    bolaklar = [bolak.strip() for bolak in qism.split("|")]
    if not 1 <= len(bolaklar) <= 4:
        raise ValueError("Tahrirlash uchun ko'pi bilan to'rtta | bilan ajratilgan maydon kiriting.")

    if len(bolaklar) == 1:
        if not bolaklar[0]:
            raise ValueError("Yangi vazifa nomi bo'sh bo'lmasligi kerak.")
        return {"title": bolaklar[0]}

    yangilanishlar = {}
    if bolaklar[0]:
        yangilanishlar["domain"] = bolaklar[0]
    if bolaklar[1]:
        yangilanishlar["title"] = bolaklar[1]

    if len(bolaklar) >= 3 and bolaklar[2]:
        if not bolaklar[2].isdigit() or int(bolaklar[2]) not in (1, 2, 3):
            raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")
        yangilanishlar["priority"] = int(bolaklar[2])
    if len(bolaklar) == 4 and bolaklar[3]:
        yangilanishlar["deadline"] = None if bolaklar[3] == "-" else bolaklar[3]
    if not yangilanishlar:
        raise ValueError("Kamida bitta maydonni yangilang.")
    return yangilanishlar


def reja_klaviaturasi(token):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"pc_{token}"),
        InlineKeyboardButton("🔄 Qayta tuzish", callback_data=f"pr_{token}"),
    )
    return klaviatura


def _reja_taklifini_telegramga_chiqarish(chat_id, kutish_xabari, user_id, taklif):
    eslatmalar = [
        "\n\nTasdiqlasangiz, taklif bugungi kunlik reja sifatida saqlanadi; oldingi reja bo'lsa yangilanadi."
    ]
    if BOT_ACCESS_MODE == "public":
        eslatmalar.append("\nOmmaviy sinovda tasdiqlangan kunlik reja umumiy bazada saqlanadi.")
    matn = taklif.content + "".join(eslatmalar)
    bolaklar = telegram_matnni_bolaklash(matn)
    token = uuid.uuid4().hex[:12]
    pending_key = (chat_id, user_id)
    with PENDING_PLANS_LOCK:
        PENDING_PLANS[pending_key] = {
            "token": token,
            "taklif": taklif,
            "holat": "tayyor",
        }

    klaviatura = reja_klaviaturasi(token)
    try:
        bot.edit_message_text(
            chat_id=chat_id,
            message_id=kutish_xabari.message_id,
            text=bolaklar[0],
            reply_markup=klaviatura if len(bolaklar) == 1 else None,
        )
        birinchi_bolak_yuborildi = True
    except ApiTelegramException as xato:
        if "message is not modified" in str(xato).lower():
            birinchi_bolak_yuborildi = True
        else:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklif_xabarini_tahrirlash")
            birinchi_bolak_yuborildi = False

    if not birinchi_bolak_yuborildi:
        try:
            bot.send_message(
                chat_id,
                bolaklar[0],
                reply_markup=klaviatura if len(bolaklar) == 1 else None,
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklifni_yuborish")
            with PENDING_PLANS_LOCK:
                PENDING_PLANS.pop(pending_key, None)
            return

    for index, bolak in enumerate(bolaklar[1:], start=1):
        try:
            bot.send_message(
                chat_id,
                bolak,
                reply_markup=klaviatura if index == len(bolaklar) - 1 else None,
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklif_bolagini_yuborish")
            with PENDING_PLANS_LOCK:
                PENDING_PLANS.pop(pending_key, None)
            return


@bot.message_handler(commands=["myid"])
def telegram_idni_korsat(message):
    # Ruxsat etilgan ID hali sozlanmagan paytda faqat yuboruvchining o'z ID-sini ko'rsatadi.
    if ALLOWED_USER_ID and not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    bot.reply_to(message, str(message.from_user.id))


def royxat_va_tugmalar():
    vazifalar = database.get_tasks()
    if not vazifalar:
        return "📭 Hozircha vazifalar ro'yxati bo'sh.\nYangi qo'shish: /add Soha | Vazifa nomi", None

    qatorlar = ["📋 LIFEOS VAZIFALAR RO'YXATI:\n"]
    klaviatura = InlineKeyboardMarkup(row_width=3)

    for v in vazifalar:
        bajarildi = v["status"] == "done"
        holat = "✅" if bajarildi else "⏳"
        task_id = v["id"]
        muddat = v["deadline"] or "belgilanmagan"
        qatorlar.append(
            f"#{task_id} {holat} [{v['domain']}] {v['title']} "
            f"| ustuvorlik {v['priority']} | muddat {muddat}"
        )

        holat_tugma = InlineKeyboardButton(
            text=f"#{task_id} {'↩️' if bajarildi else '✅'}",
            callback_data=f"toggle_{task_id}",
        )
        tahrir_tugma = InlineKeyboardButton(
            text=f"#{task_id} ✏️",
            callback_data=f"edit_{task_id}",
        )
        ochirish_tugma = InlineKeyboardButton(
            text=f"#{task_id} 🗑",
            callback_data=f"del_{task_id}",
        )
        klaviatura.add(holat_tugma, tahrir_tugma, ochirish_tugma)

    qatorlar.append("\n👇 Boshqarish uchun pastdagi tugmalarni bosing:")
    return "\n".join(qatorlar), klaviatura



def _progress_matnini_olish():
    progress = database.get_task_progress()
    if progress["total"] == 0:
        return "Joriy progress: hozircha vazifa yo'q."
    return (
        f"Joriy progress: {progress['done']}/{progress['total']} bajarildi "
        f"({progress['percent']:.1f} foiz); bajarilmagan: {progress['pending']} ta."
    )


def _kun_sanasini_olish():
    return datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()


def _qayd_maydonlarini_ajratish(matn):
    maydonlar = {"xulosa": [], "tosiklar": [], "goyalar": [], "bajarilmaganlar": []}
    faol_maydon = "xulosa"
    sarlavhalar = {
        "xulosa": "xulosa",
        "to'siqlar": "tosiklar",
        "tosiklar": "tosiklar",
        "g'oyalar": "goyalar",
        "goyalar": "goyalar",
        "bajarilmaganlar": "bajarilmaganlar",
    }

    for qator in (matn or "").splitlines():
        moslik = re.match(
            r"^\s*(xulosa|to['’‘]?siqlar|g['’‘]?oyalar|bajarilmaganlar)\s*:\s*(.*)$",
            qator,
            flags=re.IGNORECASE,
        )
        if moslik:
            nom = moslik.group(1).casefold().replace("’", "'").replace("‘", "'")
            faol_maydon = sarlavhalar[nom]
            qiymat = moslik.group(2).strip()
            if qiymat:
                maydonlar[faol_maydon].append(qiymat)
        else:
            qiymat = qator.strip()
            if qiymat:
                maydonlar[faol_maydon].append(qiymat)

    natija = {nom: "\n".join(qiymatlar).strip() for nom, qiymatlar in maydonlar.items()}
    if not natija["xulosa"]:
        raise ValueError("Xulosa bo'sh. Qaydga kamida kun yakuni xulosasini yozing.")
    return natija


def _vazifa_sabablarini_ajratish(matn, pending_by_id):
    matn = (matn or "").strip()
    meyorlashtirilgan = matn.casefold().replace("’", "'").replace("‘", "'")
    if not matn or meyorlashtirilgan in {"-", "yo'q", "yoq", "yo'q vazifa", "yo'q vazifalar"}:
        return {}

    sabablar = {}
    for qism in re.split(r"[;\n]+", matn):
        qism = qism.strip()
        if not qism:
            continue
        moslik = re.fullmatch(r"#?(\d+)\s*[-—–:]\s*(.{1,200})", qism)
        if not moslik:
            raise ValueError(
                "Bajarilmagan vazifa sababini '#14 - vaqt yetmadi' shaklida yozing. "
                "Bir necha sababni nuqtali vergul bilan ajrating."
            )
        task_id = int(moslik.group(1))
        sabab = moslik.group(2).strip()
        if task_id in sabablar:
            raise ValueError(f"#{task_id} vazifa sababi ikki marta kiritildi.")
        if task_id not in pending_by_id:
            raise ValueError(f"#{task_id} bajarilmagan vazifa topilmadi. /tasks orqali ID ni tekshiring.")
        if not sabab:
            raise ValueError(f"#{task_id} vazifa uchun qisqa sabab kiriting.")
        sabablar[task_id] = sabab
    return sabablar


def _kunlik_qayd_matnini_tuzish(matn, note_date):
    maydonlar = _qayd_maydonlarini_ajratish(matn)
    vazifalar = database.get_tasks()
    bajarilmaganlar = [vazifa for vazifa in vazifalar if vazifa["status"] == "pending"]
    bajarilmagan_by_id = {vazifa["id"]: vazifa for vazifa in bajarilmaganlar}
    sabablar = _vazifa_sabablarini_ajratish(maydonlar["bajarilmaganlar"], bajarilmagan_by_id)
    progress = database.get_task_progress()
    reja = database.get_daily_plan(note_date)

    bajarilgan_bugun = []
    for vazifa in vazifalar:
        if vazifa["status"] != "done" or not vazifa.get("completed_at"):
            continue
        try:
            tugash_vaqti = datetime.fromisoformat(vazifa["completed_at"].replace("Z", "+00:00"))
            if tugash_vaqti.astimezone(ZoneInfo("Asia/Tashkent")).date().isoformat() == note_date:
                bajarilgan_bugun.append(vazifa)
        except (ValueError, TypeError):
            continue

    tosiklar = maydonlar["tosiklar"] or "yo'q"
    goyalar = maydonlar["goyalar"] or "yo'q"
    tasdiqlangan_reja = "bor" if reja else "yo'q"
    qatorlar = [
        f"Qayd sanasi: {note_date}",
        f"Xulosa: {maydonlar['xulosa']}",
        f"To'siqlar: {tosiklar}",
        f"G'oyalar: {goyalar}",
        "",
        "Bugun bajarilgan vazifalar:",
    ]
    if bajarilgan_bugun:
        qatorlar.extend(
            f"- #{vazifa['id']} [{vazifa['domain']}] {vazifa['title']}"
            for vazifa in bajarilgan_bugun
        )
    else:
        qatorlar.append("- Yo'q")

    qatorlar.append("Bajarilmagan vazifalar va sabablar:")
    if bajarilmaganlar:
        for vazifa in bajarilmaganlar:
            sabab = sabablar.get(vazifa["id"], "sabab qayd etilmadi")
            qatorlar.append(
                f"- #{vazifa['id']} [{vazifa['domain']}] {vazifa['title']} — {sabab}"
            )
    else:
        qatorlar.append("- Yo'q")

    qatorlar.extend(
        [
            "",
            f"Qayd paytidagi umumiy progress: {progress['done']}/{progress['total']} "
            f"({progress['percent']:.1f} foiz).",
            f"Bugun uchun tasdiqlangan reja: {tasdiqlangan_reja}.",
        ]
    )
    return "\n".join(qatorlar)


def kun_yakuni_qaydini_saqlash(message, matn=None):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Kun yakuni qaydi faqat shaxsiy chatda saqlanadi.")
        return

    qayd_matni = (matn if matn is not None else message.text or "").strip()
    if qayd_matni.casefold().startswith("/cancel"):
        bot.reply_to(message, "Kun yakuni qaydi bekor qilindi.")
        return
    try:
        note_date = _kun_sanasini_olish()
        saqlanadigan_matn = _kunlik_qayd_matnini_tuzish(qayd_matni, note_date)
        database.save_daily_note(saqlanadigan_matn, note_date=note_date)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kun_yakuni_qaydini_saqlash")
        bot.reply_to(message, f"Qayd saqlanmadi: {xato}\nQayta boshlash uchun /note yuboring.")
        return

    bot.reply_to(
        message,
        f"Kun yakuni qaydi {note_date} sanasi uchun saqlandi. "
        "Shu sana uchun qayta yuborilsa, oldingi qayd yangilanadi.",
    )


@bot.message_handler(commands=["start", "help"])
def boshlash(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    umumiy_royxat_eslatmasi = ""
    yordamchi_turi = "shaxsiy yordamchisi"
    if BOT_ACCESS_MODE == "public":
        yordamchi_turi = "ochiq sinov yordamchisi"
        umumiy_royxat_eslatmasi = (
            "Ommaviy sinov: vazifalar ro'yxati barcha foydalanuvchilar uchun umumiy. "
            "Qo'shilgan, tahrirlangan yoki o'chirilgan vazifalarni boshqalar ham ko'radi.\n"
            "/plan buyrug'i bot egasining Gemini API kvotasidan foydalanadi.\n\n"
        )

    try:
        progress_matni = _progress_matnini_olish()
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "progressni_olish")
        progress_matni = "Joriy progressni hozir olib bo'lmadi."

    matn = (
        f"Salom, {message.from_user.first_name}! LifeOS v1.1 {yordamchi_turi} tayyor.\n"
        f"{progress_matni}\n\n"
        f"{umumiy_royxat_eslatmasi}"
        "Mavjud buyruqlar: \n\n"
        "1. Vazifalar\n"
        "/tasks — vazifalar ro'yxati\n"
        "/add Soha | Vazifa nomi | Ustuvorlik | Muddat — vazifa qo'shish\n"
        "/done 14 — vazifani bajarildi deb belgilash\n"
        "/edit 14 Yangi nom — vazifani tahrirlash\n"
        "/del 14 — vazifani o'chirish\n"
        "/progress — bajarilgan va jami vazifalar nisbati\n\n"
        "2. Kunlik reja va eslatma\n"
        "/plan yoki /plan 180 — kunlik reja taklifi\n"
        "/today — tasdiqlangan bugungi rejani ko'rish\n"
        "/reminder on, /reminder off yoki /reminder — tonggi eslatma\n\n"
        "3. Kun yakuni va haftalik tahlil\n"
        "/note — kun yakuni qaydi (faqat egasining shaxsiy chatida)\n"
        "/review — haftalik tahlil (faqat egasining shaxsiy chatida)\n"
        "/cancel — joriy muloqotni bekor qilish\n\n"
        "AI so'rovlari orasida kamida 20 soniya kuting.\n"
        "Buyruqni bosqichma-bosqich bajarish uchun /help yuboring."
    )
    bot.reply_to(message, matn)


@bot.message_handler(commands=["progress"])
def progressni_korsatish(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    try:
        bot.reply_to(message, _progress_matnini_olish())
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "progressni_olish")
        bot.reply_to(message, "Progressni hozir olib bo'lmadi. Bir ozdan keyin qayta urinib ko'ring.")


@bot.message_handler(commands=["note"])
def kun_yakuni_qaydi_boshlash(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Kun yakuni qaydi faqat shaxsiy chatda saqlanadi.")
        return

    matn = (message.text or "").partition(" ")[2].strip()
    if matn:
        kun_yakuni_qaydini_saqlash(message, matn)
        return

    sorov = bot.reply_to(
        message,
        "Bugungi qaydni yuboring. Bo'sh bo'limlarga yo'q deb yozishingiz mumkin.\n\n"
        "Xulosa: ...\n"
        "To'siqlar: ...\n"
        "G'oyalar: ...\n"
        "Bajarilmaganlar: #14 - vaqt yetmadi; #18 - kechiktirildi\n\n"
        "Bajarilmagan vazifalar sababini ID bilan yozing. Bekor qilish: /cancel",
    )
    bot.register_next_step_handler(sorov, kun_yakuni_qaydini_saqlash)



def haftalik_tahlil_klaviaturasi(token):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("✅ Tahlilni tasdiqlash", callback_data=f"wr_ok_{token}"),
        InlineKeyboardButton("🔄 Qayta yozish", callback_data=f"wr_rewrite_{token}"),
        InlineKeyboardButton("Bekor qilish", callback_data=f"wr_cancel_{token}"),
    )
    return klaviatura


def _haftalik_tahlil_matnini_yuborish(chat_id, kutish_xabari, token, matn):
    bolaklar = telegram_matnni_bolaklash(matn)
    klaviatura = haftalik_tahlil_klaviaturasi(token)
    oxirgi_xabar_id = None
    try:
        bot.edit_message_text(
            chat_id=chat_id,
            message_id=kutish_xabari.message_id,
            text=bolaklar[0],
            reply_markup=klaviatura if len(bolaklar) == 1 else None,
        )
        oxirgi_xabar_id = kutish_xabari.message_id
    except ApiTelegramException as xato:
        if "message is not modified" in str(xato).lower():
            oxirgi_xabar_id = kutish_xabari.message_id
        else:
            telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_tahlilni_tahrirlash")
            try:
                yuborilgan = bot.send_message(
                    chat_id,
                    bolaklar[0],
                    reply_markup=klaviatura if len(bolaklar) == 1 else None,
                )
                oxirgi_xabar_id = yuborilgan.message_id
            except ApiTelegramException as yuborish_xatosi:
                telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "haftalik_tahlilni_yuborish")
                return False, None

    for index, bolak in enumerate(bolaklar[1:], start=1):
        try:
            yuborilgan = bot.send_message(
                chat_id,
                bolak,
                reply_markup=klaviatura if index == len(bolaklar) - 1 else None,
            )
            oxirgi_xabar_id = yuborilgan.message_id
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_tahlil_bolagini_yuborish")
            return False, oxirgi_xabar_id
    return True, oxirgi_xabar_id



def _haftalik_xabarni_tahrirlash(chat_id, message_id, matn):
    try:
        bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=matn)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_xato_xabarini_tahrirlash")
        try:
            bot.send_message(chat_id, matn)
        except ApiTelegramException as yuborish_xatosi:
            telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "haftalik_xato_xabarini_yuborish")


def _haftalik_savolni_berish(message, raqam):
    matn = (
        f"{raqam}-savol: {HAFTALIK_SAVOLLAR[raqam - 1]}\n\n"
        "Javobingizni yuboring. Jarayonni bekor qilish uchun /cancel yozing."
    )
    sorov = bot.reply_to(message, matn)
    bot.register_next_step_handler(sorov, haftalik_javobni_qabul_qilish)


def _haftalik_tahlilni_tasdiqlanmagan_holda_tayyorlash(message, pending_key, kutish_xabari):
    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if not pending or pending["holat"] != "javoblar_tayyor":
            return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        _haftalik_xabarni_tahrirlash(
            message.chat.id,
            kutish_xabari.message_id,
            ai_kutish_matni(kutish_soni) + " Javoblar saqlandi; keyin /review yuboring.",
        )
        return

    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if not pending or pending["holat"] != "javoblar_tayyor":
            ai_sorov_yakunlandi(message.from_user.id)
            return
        pending["holat"] = "ai_tahlil"
        pending.pop("bekor_qilish_so'raldi", None)
        faktlar = pending["faktlar"]
        javoblar = dict(pending["javoblar"])

    yozuv = None
    try:
        tahlil = haftalik_tahlil_tuzish(faktlar, javoblar)
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if not joriy or joriy.get("bekor_qilish_so'raldi"):
                if joriy:
                    PENDING_REVIEWS.pop(pending_key, None)
                _haftalik_xabarni_tahrirlash(
                    message.chat.id, kutish_xabari.message_id,
                    "Haftalik tahlil bekor qilindi. Javoblar yakuniy arxivga yozilmadi.",
                )
                return

        yozuv = database.save_weekly_review_draft(
            tahlil.week_start,
            tahlil.week_end,
            javoblar,
            tahlil.content,
        )
    except (AIPlannerError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "haftalik_tahlil_qoralamasi")
        logger.warning("Haftalik tahlil tayyorlanmadi: xato_turi=%s", type(xato).__name__)
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("bekor_qilish_so'raldi"):
                PENDING_REVIEWS.pop(pending_key, None)
                xabar = "Haftalik tahlil bekor qilindi. Javoblar yakuniy arxivga yozilmadi."
            elif joriy:
                joriy["holat"] = "javoblar_tayyor"
                xabar = str(xato) + " Javoblaringiz saqlandi; keyin /review yuborib qayta urinib ko'ring."
            else:
                xabar = "Haftalik tahlil bekor qilindi."
        _haftalik_xabarni_tahrirlash(message.chat.id, kutish_xabari.message_id, xabar)
        return
    except Exception as xato:
        logger.warning("Haftalik tahlil ichki xatosi: xato_turi=%s", type(xato).__name__)
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("bekor_qilish_so'raldi"):
                PENDING_REVIEWS.pop(pending_key, None)
                xabar = "Haftalik tahlil bekor qilindi. Javoblar yakuniy arxivga yozilmadi."
            elif joriy:
                joriy["holat"] = "javoblar_tayyor"
                xabar = "Haftalik tahlilni hozir tayyorlab bo'lmadi. Javoblaringiz saqlandi; keyin /review bilan qayta urinib ko'ring."
            else:
                xabar = "Haftalik tahlil bekor qilindi."
        _haftalik_xabarni_tahrirlash(message.chat.id, kutish_xabari.message_id, xabar)
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    token = uuid.uuid4().hex[:12]
    with PENDING_REVIEWS_LOCK:
        hozirgi = PENDING_REVIEWS.get(pending_key)
        if hozirgi is None or hozirgi.get("bekor_qilish_so'raldi"):
            PENDING_REVIEWS.pop(pending_key, None)
            bekor_qilingan = True
        else:
            bekor_qilingan = False
            hozirgi.update(
                {
                    "holat": "natija_yuborilmoqda",
                    "token": token,
                    "review_id": yozuv["id"],
                    "tahlil": tahlil,
                }
            )
    if bekor_qilingan:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "bekor_qilingan_qoralamani_ochirish")
        _haftalik_xabarni_tahrirlash(
            message.chat.id, kutish_xabari.message_id,
            "Haftalik tahlil bekor qilindi. Javoblar yakuniy arxivga yozilmadi.",
        )
        return

    yuborildi, xabar_id = _haftalik_tahlil_matnini_yuborish(
        message.chat.id, kutish_xabari, token, tahlil.content
    )
    if not yuborildi:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "haftalik_qoralamani_ochirish")
        with PENDING_REVIEWS_LOCK:
            PENDING_REVIEWS.pop(pending_key, None)
        return
    with PENDING_REVIEWS_LOCK:
        joriy = PENDING_REVIEWS.get(pending_key)
        bekor_qilingan = bool(joriy and joriy.get("bekor_qilish_so'raldi"))
        if joriy and joriy.get("token") == token and not bekor_qilingan:
            joriy["preview_message_id"] = xabar_id
            joriy["holat"] = "tayyor"
        elif joriy and joriy.get("token") == token:
            PENDING_REVIEWS.pop(pending_key, None)
    if bekor_qilingan:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "yuborishdan_oldin_bekor_qilingan_qoralama")
        if xabar_id is not None:
            try:
                bot.edit_message_reply_markup(
                    chat_id=message.chat.id, message_id=xabar_id, reply_markup=None
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "bekor_qilingan_xulosa_tugmalarini_olib_tashlash")
        return



def haftalik_javobni_qabul_qilish(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Haftalik tahlil faqat egasining shaxsiy chatida ishlaydi.")
        return

    pending_key = (message.chat.id, message.from_user.id)
    javob = (message.text or "").strip()
    if javob.casefold() == "/cancel":
        with PENDING_REVIEWS_LOCK:
            PENDING_REVIEWS.pop(pending_key, None)
        bot.reply_to(message, "Haftalik savol-javob bekor qilindi. Joriy javoblar saqlanmadi.")
        return
    if not javob:
        with PENDING_REVIEWS_LOCK:
            pending = PENDING_REVIEWS.get(pending_key)
            raqam = pending["savol"] if pending else 1
        _haftalik_savolni_berish(message, raqam)
        return
    if len(javob) > 2000:
        bot.reply_to(message, "Javob 2000 belgidan oshmasin. Shu savolga qisqaroq javob yuboring.")
        with PENDING_REVIEWS_LOCK:
            pending = PENDING_REVIEWS.get(pending_key)
            raqam = pending["savol"] if pending else 1
        _haftalik_savolni_berish(message, raqam)
        return

    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if not pending or pending["holat"] != "javob_kutilmoqda":
            bot.reply_to(message, "Haftalik tahlil suhbati topilmadi. Yangidan boshlash uchun /review yuboring.")
            return
        raqam = pending["savol"]
        pending["javoblar"][str(raqam)] = javob
        if raqam < len(HAFTALIK_SAVOLLAR):
            pending["savol"] = raqam + 1
            keyingi_raqam = raqam + 1
        else:
            pending["holat"] = "javoblar_tayyor"
            keyingi_raqam = None

    if keyingi_raqam is not None:
        _haftalik_savolni_berish(message, keyingi_raqam)
        return

    kutish_xabari = bot.reply_to(message, "⏳ Hafta faktlari va javoblaringiz asosida tahlil tayyorlanmoqda...")
    _haftalik_tahlilni_tasdiqlanmagan_holda_tayyorlash(message, pending_key, kutish_xabari)


@bot.message_handler(commands=["review"])
def haftalik_tahlilni_boshlash(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Haftalik tahlil faqat egasining shaxsiy chatida ishlaydi.")
        return

    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_REVIEWS_LOCK:
        mavjud_suhbat = PENDING_REVIEWS.get(pending_key)
        holat = mavjud_suhbat.get("holat") if mavjud_suhbat else None

    if mavjud_suhbat:
        if holat == "javoblar_tayyor":
            kutish_xabari = bot.reply_to(
                message, "Saqlangan javoblaringiz asosida haftalik tahlil qayta tayyorlanmoqda..."
            )
            _haftalik_tahlilni_tasdiqlanmagan_holda_tayyorlash(
                message, pending_key, kutish_xabari
            )
            return
        if holat == "tayyor":
            matn = "Oldingi tahlil hali yakunlanmagan. Uni tasdiqlang, qayta yozing yoki bekor qiling."
        elif holat in {"ai_tahlil", "qayta_yozilmoqda"}:
            matn = "Haftalik tahlil hozir tayyorlanmoqda. Biroz kuting."
        else:
            matn = "Haftalik tahlil allaqachon boshlangan. Savollarga javob bering yoki /cancel yuboring."
        bot.reply_to(message, matn)
        return

    try:
        faktlar = database.get_weekly_review_data(days=7)
        oldingi = database.get_weekly_review(faktlar["week_start"], faktlar["week_end"])
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "haftalik_faktlarni_olish")
        bot.reply_to(message, "Haftalik ma'lumotlarni bazadan olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return

    if oldingi and oldingi["status"] == "confirmed":
        bot.reply_to(
            message,
            f"{faktlar['week_start']} — {faktlar['week_end']} davri uchun tahlil allaqachon tasdiqlangan.",
        )
        return

    with PENDING_REVIEWS_LOCK:
        PENDING_REVIEWS[pending_key] = {
            "holat": "javob_kutilmoqda",
            "savol": 1,
            "faktlar": faktlar,
            "javoblar": {},
        }
    boshlanish_matni = (
        f"Oxirgi 7 kun ({faktlar['week_start']} — {faktlar['week_end']}) bo'yicha qisqa statistika:\n"
        f"- Davrda bajarilgan vazifalar: {faktlar['completed_count']} ta.\n"
        f"- Hozir bajarilmagan vazifalar: {faktlar['pending_count']} ta.\n"
        f"- Kunlik rejalar: {faktlar['daily_plans_count']} ta.\n"
        f"- Kun yakuni qaydlari: {faktlar['daily_notes_count']} ta.\n\n"
        f"1-savol: {HAFTALIK_SAVOLLAR[0]}\n\n"
        "Javobingizni yuboring. Bekor qilish uchun /cancel yozing."
    )
    sorov = bot.reply_to(message, boshlanish_matni)
    bot.register_next_step_handler(sorov, haftalik_javobni_qabul_qilish)


@bot.message_handler(commands=["cancel"])
def muloqotni_bekor_qilish(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return

    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if pending is None:
            javob = "Hozir bekor qiladigan haftalik tahlil yo'q."
            holat = None
        else:
            holat = pending.get("holat")
            if holat in {"ai_tahlil", "qayta_yozilmoqda", "natija_yuborilmoqda"}:
                pending["bekor_qilish_so'raldi"] = True
                javob = "Bekor qilish belgilandi. AI amali tugagach, tahlil yakuniy arxivga yozilmaydi."
            elif holat in {"tasdiqlanmoqda", "bekor_qilinmoqda"}:
                javob = "Haftalik tahlil bilan boshqa amal bajarilmoqda. Biroz kuting."
            elif holat == "tayyor":
                pending["holat"] = "bekor_qilinmoqda"
                review_id = pending.get("review_id")
                preview_message_id = pending.get("preview_message_id")
                javob = None
            else:
                PENDING_REVIEWS.pop(pending_key, None)
                javob = "Haftalik savol-javob bekor qilindi. Javoblar qoralamaga yozilmadi."

    if javob is not None:
        bot.reply_to(message, javob)
        return

    try:
        database.delete_weekly_review_draft(review_id)
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "haftalik_qoralamani_ochirish")
        with PENDING_REVIEWS_LOCK:
            pending = PENDING_REVIEWS.get(pending_key)
            if pending and pending.get("holat") == "bekor_qilinmoqda":
                pending["holat"] = "tayyor"
        bot.reply_to(message, "Tahlil qoralamasini bekor qilib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return

    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if pending and pending.get("holat") == "bekor_qilinmoqda":
            PENDING_REVIEWS.pop(pending_key, None)
    if preview_message_id is not None:
        try:
            bot.edit_message_reply_markup(
                chat_id=message.chat.id, message_id=preview_message_id, reply_markup=None
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "bekor_tahlil_tugmalarini_olib_tashlash")
    bot.reply_to(message, "Haftalik tahlil qoralamasi bekor qilindi. Vazifalar o'zgartirilmadi.")


@bot.message_handler(commands=["reminder"])
def eslatmani_boshqarish(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return

    qismlar = (message.text or "").split(maxsplit=1)
    qism = qismlar[1].strip().lower() if len(qismlar) > 1 else ""
    if qism not in ("", "on", "off"):
        bot.reply_to(message, "Foydalanish: /reminder on yoki /reminder off")
        return

    try:
        egasi_id = int(ALLOWED_USER_ID)
        if qism == "":
            yoqilgan = database.is_reminder_enabled(egasi_id)
            holat = "yoqilgan" if yoqilgan else "o'chirilgan"
            bot.reply_to(
                message,
                f"Tonggi eslatma {holat}. Vaqt: {REMINDER_TIME} ({REMINDER_TIMEZONE}).",
            )
            return

        if qism == "on" and not eslatma_vakti_togrimi():
            bot.reply_to(
                message,
                "Eslatma vaqti yoki vaqt mintaqasi noto'g'ri. .env dagi "
                "REMINDER_TIME va TIMEZONE qiymatlarini tekshiring.",
            )
            return

        yoqilgan = qism == "on"
        database.set_reminder_enabled(egasi_id, yoqilgan)
        if yoqilgan:
            bot.reply_to(
                message,
                f"Tonggi eslatma yoqildi. Har kuni {REMINDER_TIME} da "
                f"({REMINDER_TIMEZONE}) faqat egasiga yuboriladi.",
            )
        else:
            bot.reply_to(message, "Tonggi eslatma o'chirildi.")
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "eslatma_sozlamasi")
        bot.reply_to(message, str(xato))
    except ValueError as xato:
        bot.reply_to(message, str(xato))


@bot.message_handler(commands=["tasks"])
def vazifalar_royxati(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    try:
        matn, klaviatura = royxat_va_tugmalar()
        bot.reply_to(message, matn, reply_markup=klaviatura)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vazifalarni_olish")
        bot.reply_to(message, str(xato))


@bot.message_handler(commands=["add"])
def vazifa_qoshish_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    qism = message.text.partition(" ")[2].strip()
    try:
        soha, nom, ustuvorlik, muddat = add_buyrug_maydonlarini_olish(qism)
    except ValueError as xato:
        bot.reply_to(
            message,
            f"{xato}\nMisol: /add IELTS | Reading test | 1 | 2026-12-15",
        )
        return

    try:
        vazifa = database.add_task(nom, soha, priority=ustuvorlik, deadline=muddat)
        muddat_matni = vazifa["deadline"] or "belgilanmagan"
        bot.reply_to(
            message,
            f"✅ Saqlandi: #{vazifa['id']} [{soha}] {nom}\n"
            f"Ustuvorlik: {ustuvorlik} | Muddat: {muddat_matni}",
        )
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "vazifa_qoshish")
        bot.reply_to(message, str(xato))


@bot.message_handler(commands=["edit"])
def vazifa_tahrirlash_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    qism = message.text.partition(" ")[2].strip()
    bolaklar = qism.split(" ", 1)
    if len(bolaklar) < 2 or not bolaklar[0].isdigit():
        bot.reply_to(
            message,
            "Format xato. Quyidagicha yozing:\n"
            "/edit 14 Savdo | Narx hajmi tahlilini o'rganish | 1 | 2026-12-15\n"
            "Yoki faqat nomni o'zgartirish uchun: /edit 14 Volume Profile o'rganish\n"
            "Ustuvorlik yoki muddatni yolg'iz o'zgartirish uchun bo'sh joy qoldiring: /edit 14 | | 1 | 2026-12-15",
        )
        return

    task_id = int(bolaklar[0])
    if task_id < 1:
        bot.reply_to(message, "Vazifa ID raqami 1 yoki undan katta bo'lishi kerak.")
        return
    yangi_qism = bolaklar[1].strip()
    try:
        yangilanishlar = tahrir_maydonlarini_olish(yangi_qism)
    except ValueError as xato:
        bot.reply_to(message, str(xato))
        return

    try:
        joriy = database.get_task(task_id)
        if joriy is None:
            bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
            return
        yangilangan = database.update_task(task_id, **yangilanishlar)
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "vazifani_tahrirlash")
        bot.reply_to(message, str(xato))
        return
    if not yangilangan:
        bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
        return

    bot.reply_to(
        message,
        f"✏️ Tahrirlandi (#{task_id}): [{yangilangan['domain']}] {yangilangan['title']}\n"
        f"Ustuvorlik: {yangilangan['priority']} | Muddat: {yangilangan['deadline'] or 'belgilanmagan'}",
    )


@bot.message_handler(commands=["del", "delete"])
def vazifa_ochirish_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    qism = message.text.split(" ", 1)
    if len(qism) < 2 or not qism[1].strip().isdigit():
        bot.reply_to(message, "Vazifa ID raqamini kiriting. Misol: /del 14")
        return

    task_id = int(qism[1].strip())
    if task_id < 1:
        bot.reply_to(message, "Vazifa ID raqami 1 yoki undan katta bo'lishi kerak.")
        return
    try:
        ochirilgan = database.delete_task(task_id)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vazifani_ochirish")
        bot.reply_to(message, str(xato))
        return
    if not ochirilgan:
        bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
        return

    bot.reply_to(message, f"🗑 O'chirildi: [{ochirilgan['domain']}] {ochirilgan['title']}")


@bot.message_handler(commands=["done"])
def vazifa_bajarildi_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    qism = message.text.replace("/done", "", 1).strip()
    if not qism.isdigit():
        bot.reply_to(message, "Vazifa ID raqamini kiriting. Misol: /done 14")
        return

    task_id = int(qism)
    if task_id < 1:
        bot.reply_to(message, "Vazifa ID raqami 1 yoki undan katta bo'lishi kerak.")
        return
    try:
        bajarilgan_vazifa = database.complete_task(task_id)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vazifani_bajarish")
        bot.reply_to(message, str(xato))
        return
    if bajarilgan_vazifa is None:
        bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
        return

    bot.reply_to(message, f"🎉 Bajarildi deb belgilandi: {bajarilgan_vazifa['title']}")


def reja_tugmasi_bosilganda(call):
    if call.message is None:
        bot.answer_callback_query(call.id, "Bu reja taklifi yaroqsiz.", show_alert=True)
        return

    turi, token = call.data.split("_", 1)
    pending_key = (call.message.chat.id, call.from_user.id)
    javob_berish = None
    with PENDING_PLANS_LOCK:
        pending = PENDING_PLANS.get(pending_key)
        if not pending or pending["token"] != token:
            javob_berish = ("Bu reja taklifi eskirgan. Yangi /plan yuboring.", True)
        elif pending["holat"] != "tayyor":
            javob_berish = ("Reja bilan boshqa amal bajarilmoqda.", False)
        else:
            pending["holat"] = "saqlanmoqda" if turi == "pc" else "qayta_tuzilmoqda"

    if javob_berish:
        bot.answer_callback_query(call.id, javob_berish[0], show_alert=javob_berish[1])
        return

    taklif = pending["taklif"]
    chat_id = call.message.chat.id
    user_id = call.from_user.id

    if turi == "pc":
        try:
            database.save_daily_plan(
                taklif.content,
                model=taklif.model,
                plan_date=taklif.plan_date,
            )
        except (database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "kunlik_rejani_tasdiqlash")
            with PENDING_PLANS_LOCK:
                hozirgi = PENDING_PLANS.get(pending_key)
                if hozirgi and hozirgi["token"] == token:
                    hozirgi["holat"] = "tayyor"
            bot.answer_callback_query(call.id, "Rejani saqlab bo'lmadi. Qayta urinib ko'ring.", show_alert=True)
            return

        with PENDING_PLANS_LOCK:
            hozirgi = PENDING_PLANS.get(pending_key)
            if hozirgi and hozirgi["token"] == token:
                PENDING_PLANS.pop(pending_key, None)
        bot.answer_callback_query(call.id, "Reja tasdiqlandi va saqlandi.")
        try:
            bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=call.message.message_id,
                reply_markup=None,
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "tasdiq_tugmalarini_olib_tashlash")
        try:
            bot.send_message(
                chat_id,
                f"✅ {taklif.plan_date} uchun reja tasdiqlandi va SQLite bazasiga saqlandi.\n"
                "Ommaviy sinovda bugungi reja barcha foydalanuvchilar uchun umumiy.",
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "tasdiq_xabarini_yuborish")
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(user_id)
    if not ruxsat:
        with PENDING_PLANS_LOCK:
            hozirgi = PENDING_PLANS.get(pending_key)
            if hozirgi and hozirgi["token"] == token:
                hozirgi["holat"] = "tayyor"
        bot.answer_callback_query(call.id, ai_kutish_matni(kutish_soni), show_alert=True)
        return

    try:
        bot.answer_callback_query(call.id, "Yangi variant tayyorlanmoqda...")
        bot.edit_message_reply_markup(
            chat_id=chat_id,
            message_id=call.message.message_id,
            reply_markup=None,
        )
        kutish_xabari = bot.send_message(chat_id, "⏳ Reja qayta tuzilmoqda...")
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "qayta_tuzish_xabari")
        with PENDING_PLANS_LOCK:
            hozirgi = PENDING_PLANS.get(pending_key)
            if hozirgi and hozirgi["token"] == token:
                hozirgi["holat"] = "tayyor"
        try:
            bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=call.message.message_id,
                reply_markup=reja_klaviaturasi(token),
            )
        except ApiTelegramException as qayta_xato:
            telegramdagi_reja_xatosini_qayd_et(qayta_xato, "qayta_tuzish_tugmalarini_qaytarish")
        ai_sorov_yakunlandi(user_id)
        return

    try:
        yangi_taklif = reja_taklifini_tuzish(
            available_minutes=taklif.available_minutes,
            previous_plan=taklif.content,
        )
    except (AIPlannerError, ValueError) as xato:
        with PENDING_PLANS_LOCK:
            hozirgi = PENDING_PLANS.get(pending_key)
            if hozirgi and hozirgi["token"] == token:
                hozirgi["holat"] = "tayyor"
        try:
            bot.send_message(
                chat_id,
                f"{xato}\nAvvalgi taklifni tasdiqlash uchun uning tugmalari saqlanib qoldi.",
            )
        except ApiTelegramException as yuborish_xatosi:
            telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "qayta_tuzish_xatosini_yuborish")
        try:
            bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=call.message.message_id,
                reply_markup=reja_klaviaturasi(token),
            )
        except ApiTelegramException as qayta_xato:
            telegramdagi_reja_xatosini_qayd_et(qayta_xato, "eski_tugmalarni_qaytarish")
        ai_sorov_yakunlandi(user_id)
        return
    except Exception as xato:
        logger.warning("Reja qayta tuzilmadi: xato_turi=%s", type(xato).__name__)
        with PENDING_PLANS_LOCK:
            hozirgi = PENDING_PLANS.get(pending_key)
            if hozirgi and hozirgi["token"] == token:
                hozirgi["holat"] = "tayyor"
        try:
            bot.send_message(chat_id, "Rejani qayta tuzib bo'lmadi. Avvalgi taklif saqlanib qoldi.")
            bot.edit_message_reply_markup(
                chat_id=chat_id, message_id=call.message.message_id,
                reply_markup=reja_klaviaturasi(token),
            )
        except ApiTelegramException as yuborish_xatosi:
            telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "qayta_tuzish_xatosini_yuborish")
        ai_sorov_yakunlandi(user_id)
        return

    ai_sorov_yakunlandi(user_id)
    _reja_taklifini_telegramga_chiqarish(chat_id, kutish_xabari, user_id, yangi_taklif)


def haftalik_tahlil_tugmasi(call):
    if call.message is None:
        bot.answer_callback_query(call.id, "Bu haftalik tahlil taklifi yaroqsiz.", show_alert=True)
        return
    if not eslatma_egasimi(call.from_user.id) or getattr(call.message.chat, "type", "private") != "private":
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return

    try:
        prefiks, amal, token = call.data.split("_", 2)
    except (AttributeError, ValueError):
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return
    if prefiks != "wr" or amal not in {"ok", "rewrite", "cancel"}:
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return

    pending_key = (call.message.chat.id, call.from_user.id)
    with PENDING_REVIEWS_LOCK:
        pending = PENDING_REVIEWS.get(pending_key)
        if not pending or pending.get("token") != token:
            holat_xabari = "Bu haftalik tahlil tugmasi eskirgan. /review bilan yangidan boshlang."
        elif pending.get("holat") != "tayyor":
            holat_xabari = "Haftalik tahlil bilan boshqa amal bajarilmoqda."
        else:
            pending["holat"] = {"ok": "tasdiqlanmoqda", "rewrite": "qayta_yozilmoqda", "cancel": "bekor_qilinmoqda"}[amal]
            pending_nusxa = dict(pending)
            holat_xabari = None
    if holat_xabari:
        bot.answer_callback_query(call.id, holat_xabari, show_alert=True)
        return

    chat_id = call.message.chat.id
    review_id = pending_nusxa["review_id"]
    if amal == "ok":
        try:
            yozuv = database.confirm_weekly_review(review_id)
        except (database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "haftalik_tahlilni_tasdiqlash")
            with PENDING_REVIEWS_LOCK:
                joriy = PENDING_REVIEWS.get(pending_key)
                if joriy and joriy.get("token") == token:
                    joriy["holat"] = "tayyor"
            bot.answer_callback_query(call.id, "Tahlilni saqlab bo'lmadi. Qayta urinib ko'ring.", show_alert=True)
            return
        if not yozuv or yozuv["status"] != "confirmed":
            with PENDING_REVIEWS_LOCK:
                joriy = PENDING_REVIEWS.get(pending_key)
                if joriy and joriy.get("token") == token:
                    joriy["holat"] = "tayyor"
            bot.answer_callback_query(call.id, "Tasdiqlanmagan tahlil topilmadi.", show_alert=True)
            return
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("token") == token:
                PENDING_REVIEWS.pop(pending_key, None)
        bot.answer_callback_query(call.id, "Haftalik tahlil tasdiqlandi.")
        try:
            bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_tasdiq_tugmasini_olib_tashlash")
        try:
            bot.send_message(
                chat_id,
                f"{yozuv['week_start']} — {yozuv['week_end']} haftalik tahlili tasdiqlandi va saqlandi.",
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_tasdiq_xabarini_yuborish")
        return

    if amal == "cancel":
        try:
            ochirildi = database.delete_weekly_review_draft(review_id)
        except (database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "haftalik_tahlil_qoralamasini_ochirish")
            with PENDING_REVIEWS_LOCK:
                joriy = PENDING_REVIEWS.get(pending_key)
                if joriy and joriy.get("token") == token:
                    joriy["holat"] = "tayyor"
            bot.answer_callback_query(call.id, "Tahlil qoralamasini o'chirib bo'lmadi.", show_alert=True)
            return
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("token") == token:
                PENDING_REVIEWS.pop(pending_key, None)
        bot.answer_callback_query(call.id, "Haftalik tahlil bekor qilindi.")
        try:
            bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
            bot.send_message(chat_id, "Haftalik tahlil bekor qilindi; vazifalar o'zgartirilmadi.")
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_bekor_qilish_xabari")
        if not ochirildi:
            logger.info("Haftalik tahlil qoralamasi topilmadi yoki avval tasdiqlangan.")
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(call.from_user.id)
    if not ruxsat:
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        bot.answer_callback_query(call.id, ai_kutish_matni(kutish_soni), show_alert=True)
        return

    try:
        bot.answer_callback_query(call.id, "Tahlil yangi shaklda yozilmoqda...")
        kutish = bot.send_message(chat_id, "⏳ Haftalik tahlil qayta yozilmoqda...")
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "haftalik_qayta_yozish_xabari")
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        ai_sorov_yakunlandi(call.from_user.id)
        return

    try:
        yangi_tahlil = haftalik_tahlil_tuzish(
            pending_nusxa["faktlar"],
            pending_nusxa["javoblar"],
            previous_summary=pending_nusxa["tahlil"].content,
        )
        yozuv = database.save_weekly_review_draft(
            yangi_tahlil.week_start,
            yangi_tahlil.week_end,
            pending_nusxa["javoblar"],
            yangi_tahlil.content,
        )
    except (AIPlannerError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "haftalik_tahlilni_qayta_yozish")
        logger.warning("Haftalik tahlil qayta yozilmadi: xato_turi=%s", type(xato).__name__)
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            bekor_qilingan = bool(joriy and joriy.get("bekor_qilish_so'raldi"))
            if bekor_qilingan:
                PENDING_REVIEWS.pop(pending_key, None)
            elif joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        if bekor_qilingan:
            try:
                database.delete_weekly_review_draft(review_id)
            except database.DatabaseError as db_xato:
                baza_xatosini_qayd_et(db_xato, "bekor_qilingan_qoralamani_ochirish")
            try:
                bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
            except ApiTelegramException as telegram_xatosi:
                telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "bekor_qilingan_tahlil_tugmalarini_olib_tashlash")
            _haftalik_xabarni_tahrirlash(
                chat_id, kutish.message_id,
                "Haftalik tahlil bekor qilindi. Qoralama yakuniy arxivda qolmadi.",
            )
        else:
            _haftalik_xabarni_tahrirlash(
                chat_id, kutish.message_id,
                "Haftalik tahlilni qayta yozib bo'lmadi. Avvalgi tahlil tugmasi faol qoladi.",
            )
        ai_sorov_yakunlandi(call.from_user.id)
        return
    except Exception as xato:
        logger.warning("Haftalik tahlilni qayta yozishda ichki xato: xato_turi=%s", type(xato).__name__)
        with PENDING_REVIEWS_LOCK:
            joriy = PENDING_REVIEWS.get(pending_key)
            bekor_qilingan = bool(joriy and joriy.get("bekor_qilish_so'raldi"))
            if bekor_qilingan:
                PENDING_REVIEWS.pop(pending_key, None)
            elif joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        if bekor_qilingan:
            try:
                database.delete_weekly_review_draft(review_id)
            except database.DatabaseError as db_xato:
                baza_xatosini_qayd_et(db_xato, "bekor_qilingan_qoralamani_ochirish")
            try:
                bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
            except ApiTelegramException as telegram_xatosi:
                telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "bekor_qilingan_tahlil_tugmalarini_olib_tashlash")
            _haftalik_xabarni_tahrirlash(
                chat_id, kutish.message_id,
                "Haftalik tahlil bekor qilindi. Qoralama yakuniy arxivda qolmadi.",
            )
        else:
            _haftalik_xabarni_tahrirlash(
                chat_id,
                kutish.message_id,
                "Tahlilni qayta yozib bo'lmadi. Avvalgi tahlil tugmasi faol qoladi.",
            )
        ai_sorov_yakunlandi(call.from_user.id)
        return

    ai_sorov_yakunlandi(call.from_user.id)
    yangi_token = uuid.uuid4().hex[:12]
    with PENDING_REVIEWS_LOCK:
        joriy = PENDING_REVIEWS.get(pending_key)
        bekor_qilingan = not joriy or joriy.get("token") != token or joriy.get("bekor_qilish_so'raldi")
        if bekor_qilingan:
            PENDING_REVIEWS.pop(pending_key, None)
        else:
            joriy.update({"token": yangi_token, "review_id": yozuv["id"], "tahlil": yangi_tahlil, "holat": "natija_yuborilmoqda"})
    if bekor_qilingan:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
            database.delete_weekly_review_draft(review_id)
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "bekor_qilingan_tahlillarni_ochirish")
        _haftalik_xabarni_tahrirlash(
            chat_id, kutish.message_id,
            "Haftalik tahlil bekor qilindi. Qoralamalar o'chirishga yuborildi.",
        )
        return
    try:
        bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "eski_haftalik_tugmalarni_olib_tashlash")
    yuborildi, xabar_id = _haftalik_tahlil_matnini_yuborish(
        chat_id, kutish, yangi_token, yangi_tahlil.content
    )
    if not yuborildi:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "haftalik_qoralamani_ochirish")
        with PENDING_REVIEWS_LOCK:
            PENDING_REVIEWS.pop(pending_key, None)
        return
    with PENDING_REVIEWS_LOCK:
        joriy = PENDING_REVIEWS.get(pending_key)
        bekor_qilingan = bool(joriy and joriy.get("bekor_qilish_so'raldi"))
        if joriy and joriy.get("token") == yangi_token and not bekor_qilingan:
            joriy["preview_message_id"] = xabar_id
            joriy["holat"] = "tayyor"
        elif joriy and joriy.get("token") == yangi_token:
            PENDING_REVIEWS.pop(pending_key, None)
    if bekor_qilingan:
        try:
            database.delete_weekly_review_draft(yozuv["id"])
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "qayta_yuborishdan_oldin_bekor_qilingan_qoralama")
        if xabar_id is not None:
            try:
                bot.edit_message_reply_markup(chat_id=chat_id, message_id=xabar_id, reply_markup=None)
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "qayta_bekor_qilingan_tahlil_tugmalarini_olib_tashlash")


@bot.callback_query_handler(func=lambda call: True)
def tugma_bosilganda(call):
    if not ruxsat_bormi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return

    if not isinstance(call.data, str) or "_" not in call.data:
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return

    if call.data.startswith("wr_"):
        haftalik_tahlil_tugmasi(call)
        return

    if call.data.startswith(("pc_", "pr_")):
        reja_tugmasi_bosilganda(call)
        return

    amal, task_id_str = call.data.split("_", 1)
    if amal not in {"toggle", "edit", "del"} or not task_id_str.isdigit():
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return
    task_id = int(task_id_str)
    if task_id < 1:
        bot.answer_callback_query(call.id, "Bu vazifa topilmadi yoki o'chirilgan.", show_alert=True)
        return

    try:
        joriy = database.get_task(task_id)
        if joriy is None:
            bot.answer_callback_query(call.id, "Bu vazifa topilmadi yoki o'chirilgan.", show_alert=True)
            return
        if amal == "toggle":
            yangilangan_vazifa = database.toggle_task_status(task_id)
            if yangilangan_vazifa is None:
                bot.answer_callback_query(call.id, "Bu vazifa topilmadi yoki o'chirilgan.", show_alert=True)
                return
            bot.answer_callback_query(call.id, "Holat yangilandi!")
        elif amal == "del":
            ochirilgan = database.delete_task(task_id)
            if ochirilgan is None:
                bot.answer_callback_query(call.id, "Bu vazifa topilmadi yoki o'chirilgan.", show_alert=True)
                return
            bot.answer_callback_query(call.id, f"O'chirildi: {ochirilgan['title']}")
        elif amal == "edit":
            bot.answer_callback_query(call.id)
            sorov = bot.send_message(
                call.message.chat.id,
                f"✏️ #{task_id} vazifani tahrirlash:\n"
                f"Hozirgi: [{joriy['domain']}] {joriy['title']}\n\n"
                "Yangi matnni yuboring (masalan: `Savdo | Tarixiy ma'lumotlarda sinash` yoki yangi nomning o'zi).\n"
                "Bekor qilish uchun /cancel yozing.",
                parse_mode="Markdown",
            )
            bot.register_next_step_handler(sorov, tahrirni_saqlash, task_id)
            return

        matn, klaviatura = royxat_va_tugmalar()
        try:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=matn,
                reply_markup=klaviatura,
            )
        except ApiTelegramException:
            pass
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, f"tugma_{amal}")
        bot.answer_callback_query(call.id, str(xato), show_alert=True)


def tahrirni_saqlash(message, task_id):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if not message.text:
        bot.reply_to(message, "Faqat matn yuboring. Tahrirlash bekor qilindi.")
        return

    matn = message.text.strip()
    if matn.lower() == "/cancel":
        bot.reply_to(message, "❌ Tahrirlash bekor qilindi.")
        return

    try:
        yangilanishlar = tahrir_maydonlarini_olish(matn)
    except ValueError as xato:
        bot.reply_to(message, f"{xato} Qaytadan urinib ko'ring.")
        return

    try:
        yangilangan = database.update_task(task_id, **yangilanishlar)
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "tugmadan_tahrirlash")
        bot.reply_to(message, str(xato))
        return
    if not yangilangan:
        bot.reply_to(message, "Vazifa topilmadi.")
        return

    royxat_matn, klaviatura = royxat_va_tugmalar()
    bot.send_message(
        message.chat.id,
        f"✅ Tahrirlandi: [{yangilangan['domain']}] {yangilangan['title']}\n"
        f"Ustuvorlik: {yangilangan['priority']} | Muddat: {yangilangan['deadline'] or 'belgilanmagan'}\n\n"
        f"{royxat_matn}",
        reply_markup=klaviatura,
    )


@bot.message_handler(commands=["today"])
def bugungi_rejani_korsatish(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    sana = _kun_sanasini_olish()
    try:
        reja = database.get_daily_plan(sana)
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "bugungi_rejani_olish")
        bot.reply_to(message, "Bugungi rejani bazadan olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    if not reja:
        bot.reply_to(message, "Bugun uchun tasdiqlangan reja topilmadi. Reja tuzish uchun /plan yuboring.")
        return
    matn = f"Bugungi tasdiqlangan reja ({sana}):\n\n{reja['content']}"
    bolaklar = telegram_matnni_bolaklash(matn)
    try:
        bot.reply_to(message, bolaklar[0])
        for bolak in bolaklar[1:]:
            bot.send_message(message.chat.id, bolak)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "bugungi_rejani_yuborish")


@bot.message_handler(commands=["plan"])
def ai_reja_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return

    qism = (message.text or "").partition(" ")[2].strip()
    if qism and not qism.isdigit():
        bot.reply_to(message, "Bo'sh vaqtni daqiqalarda kiriting. Misol: /plan 180")
        return
    available_minutes = int(qism) if qism else None
    if available_minutes is not None and not 15 <= available_minutes <= 1440:
        bot.reply_to(message, "Bo'sh vaqt 15 dan 1440 daqiqagacha bo'lishi kerak.")
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return

    kutish_xabari = None
    try:
        kutish_xabari = bot.reply_to(message, "⏳ Top-3 reja taklifi tayyorlanmoqda...")
        taklif = reja_taklifini_tuzish(available_minutes=available_minutes)
    except (AIPlannerError, ValueError) as xato:
        logger.warning("AI reja taklifi tayyorlanmadi: xato_turi=%s", type(xato).__name__)
        if kutish_xabari is not None:
            try:
                bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=kutish_xabari.message_id,
                    text=str(xato),
                )
            except ApiTelegramException as telegram_xatosi:
                telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "xato_xabarini_chiqarish")
        return
    except Exception as xato:
        logger.warning("AI reja taklifi ichki xato bilan to'xtadi: xato_turi=%s", type(xato).__name__)
        if kutish_xabari is not None:
            try:
                bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=kutish_xabari.message_id,
                    text="Reja taklifini hozir tayyorlab bo'lmadi. Keyinroq qayta urinib ko'ring.",
                )
            except ApiTelegramException as telegram_xatosi:
                telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "xato_xabarini_chiqarish")
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    _reja_taklifini_telegramga_chiqarish(
        message.chat.id,
        kutish_xabari,
        message.from_user.id,
        taklif,
    )


def _buyruqlar_menyusini_yangilash():
    buyruqlar = [
        BotCommand("start", "Boshlash va buyruqlar guruhlari"),
        BotCommand("help", "Yordam va buyruqlar"),
        BotCommand("tasks", "Vazifalar: ro'yxat"),
        BotCommand("add", "Vazifalar: yangi vazifa"),
        BotCommand("done", "Vazifalar: bajarildi deb belgilash"),
        BotCommand("edit", "Vazifalar: tahrirlash"),
        BotCommand("del", "Vazifalar: o'chirish"),
        BotCommand("progress", "Vazifalar: joriy progress"),
        BotCommand("plan", "Kunlik reja: AI taklifi"),
        BotCommand("today", "Kunlik reja: tasdiqlangan rejani ko'rish"),
        BotCommand("reminder", "Eslatma: holatni boshqarish"),
        BotCommand("note", "Kun yakuni: qayd yozish"),
        BotCommand("review", "Haftalik tahlil: boshlash"),
        BotCommand("cancel", "Joriy muloqotni bekor qilish"),
    ]
    try:
        bot.set_my_commands(buyruqlar)
    except Exception as xato:
        logger.warning("Telegram buyruqlar menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)
    try:
        bot.set_my_commands(buyruqlar, language_code="uz")
    except Exception as xato:
        logger.warning("O'zbekcha Telegram menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)


if __name__ == "__main__":
    try:
        database.initialize_database()
    except database.DatabaseError as xato:
        print(f"Baza tayyorlanmadi: {xato}")
        raise SystemExit(1) from xato
    _buyruqlar_menyusini_yangilash()
    print("LifeOS Telegram yordamchisi ishga tushdi. To'xtatish uchun Ctrl + C bosing.")
    bot.infinity_polling(skip_pending=True)
