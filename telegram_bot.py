import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, BotCommand, BotCommandScopeChat
from telebot.apihelper import ApiTelegramException
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database
import hemis_sync
import lab_report
from ai_planner import (
    AIPlannerError,
    ai_togaragi_konspektini_tuzish,
    haftalik_tahlil_tuzish,
    reja_vaqtlarini_qayta_hisoblash,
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
PENDING_HEMIS_IMPORTS = set()
PENDING_HEMIS_IMPORTS_LOCK = threading.Lock()
PENDING_LAB_REPORTS = {}
PENDING_LAB_REPORTS_LOCK = threading.Lock()
PENDING_AI_CLUB_NOTES = {}
PENDING_AI_CLUB_NOTES_LOCK = threading.Lock()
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


def akademik_egasiga_ruxsat_bormi(message):
    """Akademik shaxsiy ma'lumotlarni faqat egasining shaxsiy chatida ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Universitet jadvali va muddatlar faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def vaqt_oraligini_ajratish(qism):
    """/plan uchun soat oralig'i va ixtiyoriy daqiqa byudjetini o'qiydi."""
    if re.fullmatch(r"\d+", qism):
        daqiqa = int(qism)
        if not 15 <= daqiqa <= 1440:
            raise ValueError("Bo'sh vaqt byudjeti 15 dan 1440 daqiqagacha bo'lishi kerak.")
        return "08:00", "22:00", daqiqa
    moslik = re.fullmatch(
        r"((?:[01]\d|2[0-3]):[0-5]\d)-((?:[01]\d|2[0-3]):[0-5]\d)(?:\s+(\d{1,4}))?",
        qism,
    )
    if not moslik:
        raise ValueError("Vaqtni HH:MM-HH:MM shaklida kiriting. Misol: /plan 08:00-18:00 240")
    boshlanish, tugash, daqiqa_matni = moslik.groups()
    if boshlanish >= tugash:
        raise ValueError("Vaqt oralig'i tugashi boshlanishidan keyin bo'lishi kerak.")
    daqiqa = int(daqiqa_matni) if daqiqa_matni else None
    if daqiqa is not None and not 15 <= daqiqa <= 1440:
        raise ValueError("Bo'sh vaqt byudjeti 15 dan 1440 daqiqagacha bo'lishi kerak.")
    return boshlanish, tugash, daqiqa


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
    try:
        manba_holati = _oxirgi_sinxronlashni_formatlash()
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "reja_manbasi_holati")
        manba_holati = "HEMIS holati olinmadi; reja mahalliy jadval yozuvlari bilan tuzildi."
    eslatmalar = [
        "\n\nTasdiqlasangiz, ko'rsatilgan vaqt bloklari bugungi rejaga qo'shiladi. "
        "Tasdiqlashda dars va band vaqtlar yana tekshiriladi.\n\n"
        f"{manba_holati}"
    ]
    matn = taklif.content + "".join(eslatmalar)
    bolaklar = telegram_matnni_bolaklash(matn)
    token = uuid.uuid4().hex[:12]
    pending_key = (chat_id, user_id)
    with PENDING_PLANS_LOCK:
        old_pending = PENDING_PLANS.get(pending_key)
        old_message_ids = list(old_pending.get("message_ids", [])) if old_pending else []
        PENDING_PLANS[pending_key] = {
            "token": token,
            "taklif": taklif,
            "holat": "tayyor",
            "message_ids": [],
        }

    for old_message_id in old_message_ids:
        if old_message_id == kutish_xabari.message_id:
            continue
        try:
            bot.delete_message(chat_id, old_message_id)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "eski_reja_bolagini_ochirish")

    klaviatura = reja_klaviaturasi(token)
    try:
        bot.edit_message_text(
            chat_id=chat_id,
            message_id=kutish_xabari.message_id,
            text=bolaklar[0],
            reply_markup=klaviatura if len(bolaklar) == 1 else None,
        )
        birinchi_bolak_yuborildi = True
        xabar_idlari = [kutish_xabari.message_id]
    except ApiTelegramException as xato:
        if "message is not modified" in str(xato).lower():
            birinchi_bolak_yuborildi = True
            xabar_idlari = [kutish_xabari.message_id]
        else:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklif_xabarini_tahrirlash")
            birinchi_bolak_yuborildi = False

    if not birinchi_bolak_yuborildi:
        try:
            yuborilgan = bot.send_message(
                chat_id,
                bolaklar[0],
                reply_markup=klaviatura if len(bolaklar) == 1 else None,
            )
            xabar_idlari = [yuborilgan.message_id] if hasattr(yuborilgan, "message_id") else []
            try:
                bot.delete_message(chat_id, kutish_xabari.message_id)
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "kutish_xabarini_ochirish")
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklifni_yuborish")
            with PENDING_PLANS_LOCK:
                PENDING_PLANS.pop(pending_key, None)
            return

    for index, bolak in enumerate(bolaklar[1:], start=1):
        try:
            yuborilgan = bot.send_message(
                chat_id,
                bolak,
                reply_markup=klaviatura if index == len(bolaklar) - 1 else None,
            )
            if hasattr(yuborilgan, "message_id"):
                xabar_idlari.append(yuborilgan.message_id)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "taklif_bolagini_yuborish")
            with PENDING_PLANS_LOCK:
                PENDING_PLANS.pop(pending_key, None)
            return

    with PENDING_PLANS_LOCK:
        joriy = PENDING_PLANS.get(pending_key)
        if joriy and joriy["token"] == token:
            joriy["message_ids"] = xabar_idlari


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

    akademik_yordam = ""
    if eslatma_egasimi(message.from_user.id) and getattr(message.chat, "type", "private") == "private":
        akademik_yordam = (
            "\n4. Universitet jadvali va akademik muddatlar (egaga xos)\n"
            "/schedule — bugungi jadval; /schedule hafta — kelasi 7 kun\n"
            "/busy — bugungi darslar va band vaqtlar\n"
            "/addbusy YYYY-MM-DD | HH:MM-HH:MM | Nomi\n"
            "/delbusy ID — qo'lda kiritilgan band vaqtni o'chirish\n"
            "/plan HH:MM-HH:MM [daqiqalik_byudjet] — jadvalga mos reja\n"
        "/today — vaqt bloklari bilan tasdiqlangan reja\n"
            "/addclass 1 | 09:00-10:20 | Matematika | Ma'ruza | 204\n"
            "/editclass ID | kun | boshlanish-tugash | fan | tur | xona\n"
            "/delclass ID — darsni o'chirish\n"
            "/deadlines — ochiq akademik muddatlar\n"
            "/hemis_sync — JSON fayldan jadval va topshiriq importi\n"
            "/adddeadline Fan | Topshiriq | YYYY-MM-DD 18:00\n"
            "/editdeadline ID | Fan | Topshiriq | YYYY-MM-DD 18:00\n"
            "/donedeadline ID va /deldeadline ID\n"
            "/exam — imtihonga tayyorgarlik mavzulari; /addexam bilan qo'shing\n"
            "/exams — yaqin imtihon va o'zlashtirishi 70 foizdan past mavzular\n"
            "/addexam Fan | YYYY-MM-DD | Mavzu | foiz — tayyorgarlikni qayd etish\n"
            "/editexam ID bilan sana, mavzu yoki foizni o'zgartirish\n"
            "/doneexam ID va /delexam ID\n"
            "/tasks AI_Togaragi — shu sohaga tegishli vazifalarni filtrlash\n"
            "/aitogaragi Mavzu — konspekt qoralamasini olish va tasdiqlab saqlash\n"
            "/labreport Fan | Mavzu — amaliy ish hisobotini qoralama qilish\n"
            "/labset maqsad | Matn — qoralama bo'limini to'ldirish; kod, natija, xulosa ham ishlaydi\n"
            "Suratni qoralama vaqtida yuboring; tasdiqlashdan keyin Word fayli yuboriladi.\n"
            "Hafta kuni: 1 dushanba, 7 yakshanba. Kiritilgan manba yozuvda saqlanadi.\n"
        )

    matn = (
        f"Salom, {message.from_user.first_name}! LifeOS v1.2 {yordamchi_turi} tayyor.\n"
        f"{progress_matni}\n\n"
        f"{umumiy_royxat_eslatmasi}"
        "Mavjud buyruqlar: \n\n"
        "1. Vazifalar\n"
        "/tasks [soha] — vazifalar ro'yxati yoki soha bo'yicha filtr\n"
        "/add Soha | Vazifa nomi | Ustuvorlik | Muddat — vazifa qo'shish\n"
        "/done 14 — vazifani bajarildi deb belgilash\n"
        "/edit 14 Yangi nom — vazifani tahrirlash\n"
        "/del 14 — vazifani o'chirish\n"
        "/progress — bajarilgan va jami vazifalar nisbati\n\n"
        "2. Kunlik reja va eslatma\n"
        "/plan 08:00-18:00 — dars va band vaqtlarni hisobga olgan reja (faqat egaga)\n"
        "/today — vaqt bloklari bilan tasdiqlangan reja (faqat egaga)\n"
        "/reminder on, /reminder off yoki /reminder — egaga tonggi dars va yaqin muddat eslatmasi\n\n"
        "3. Kun yakuni va haftalik tahlil\n"
        "/note — kun yakuni qaydi (faqat egasining shaxsiy chatida)\n"
        "/review — haftalik tahlil (faqat egasining shaxsiy chatida)\n"
        "/cancel — joriy muloqotni bekor qilish\n\n"
        "AI so'rovlari orasida kamida 20 soniya kuting.\n"
        f"{akademik_yordam}"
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
    with PENDING_HEMIS_IMPORTS_LOCK:
        hemis_import_kutilmoqda = pending_key in PENDING_HEMIS_IMPORTS
        PENDING_HEMIS_IMPORTS.discard(pending_key)
    if hemis_import_kutilmoqda:
        bot.reply_to(message, "HEMIS fayl importi bekor qilindi.")
        return
    with PENDING_AI_CLUB_NOTES_LOCK:
        ai_qoralama = PENDING_AI_CLUB_NOTES.get(pending_key)
        if ai_qoralama and ai_qoralama.get("holat") == "yaratilmoqda":
            ai_qoralama["bekor_qilish_so'raldi"] = True
            bot.reply_to(message, "AI to'garagi so'rovi bekor qilinadi. Yakunlangan qoralama saqlanmaydi.")
            return
        if ai_qoralama and ai_qoralama.get("holat") == "saqlanmoqda":
            bot.reply_to(message, "Konspekt saqlanmoqda. Biroz kuting.")
            return
        if ai_qoralama:
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
            ai_xabar_id = ai_qoralama.get("preview_message_id")
        else:
            ai_xabar_id = None
    if ai_qoralama:
        if ai_xabar_id is not None:
            try:
                bot.edit_message_reply_markup(
                    chat_id=message.chat.id, message_id=ai_xabar_id, reply_markup=None
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "ai_togaragi_tugmalarini_olib_tashlash")
        bot.reply_to(message, "AI to'garagi konspekti bekor qilindi. U saqlanmadi.")
        return
    with PENDING_LAB_REPORTS_LOCK:
        lab_qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if lab_qoralama and lab_qoralama.get("holat") == "tasdiqlanmoqda":
            bot.reply_to(message, "Hisobot tasdiqlanmoqda. Biroz kuting.")
            return
        if lab_qoralama:
            PENDING_LAB_REPORTS.pop(pending_key, None)
            lab_xabar_id = lab_qoralama.get("preview_message_id")
        else:
            lab_xabar_id = None
    if lab_qoralama:
        if lab_xabar_id is not None:
            try:
                bot.edit_message_reply_markup(
                    chat_id=message.chat.id, message_id=lab_xabar_id, reply_markup=None
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "hisobot_qoralama_tugmalarini_olib_tashlash")
        bot.reply_to(message, "Amaliy ish hisoboti qoralamasi bekor qilindi. Word fayli yaratilmagan.")
        return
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
        soha_filtri = (message.text or "").partition(" ")[2].strip()
        if soha_filtri:
            vazifalar = database.get_tasks(domain=soha_filtri)
            if vazifalar:
                qatorlar = [f"{soha_filtri} sohasidagi vazifalar:"]
                qatorlar.extend(
                    f"#{v['id']} {'✅' if v['status'] == 'done' else '⏳'} "
                    f"{v['title']} | {v['priority']}-ustuvorlik | "
                    f"Muddat: {v['deadline'] or 'belgilanmagan'}"
                    for v in vazifalar
                )
                qatorlar.append("Boshqarish: /done ID, /edit ID, /del ID")
                bot.reply_to(message, "\n".join(qatorlar))
            else:
                bot.reply_to(message, f"{soha_filtri} sohasida vazifa topilmadi.")
            return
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
    if not eslatma_egasimi(call.from_user.id) or getattr(call.message.chat, "type", "private") != "private":
        bot.answer_callback_query(call.id, "Bu reja faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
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
            yangi_taklif = reja_vaqtlarini_qayta_hisoblash(taklif)
        except (AIPlannerError, database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "rejani_tasdiqlashdan_oldin_qayta_tekshirish")
            with PENDING_PLANS_LOCK:
                hozirgi = PENDING_PLANS.get(pending_key)
                if hozirgi and hozirgi["token"] == token:
                    hozirgi["holat"] = "tayyor"
            bot.answer_callback_query(call.id, "Jadvalni tekshirib bo'lmadi. Reja saqlanmadi.", show_alert=True)
            return

        if yangi_taklif is None:
            sigmagan = ", ".join(
                f"#{item['task_id']} {item['task_title']}" for item in taklif.task_details
            )
            with PENDING_PLANS_LOCK:
                hozirgi = PENDING_PLANS.get(pending_key)
                if hozirgi and hozirgi["token"] == token:
                    PENDING_PLANS.pop(pending_key, None)
            bot.answer_callback_query(
                call.id, "Yangi jadvalda mos bo'sh vaqt qolmadi. Reja saqlanmadi.", show_alert=True
            )
            try:
                bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
                bot.send_message(
                    chat_id,
                    "Dars yoki band vaqt yangilangan. Reja saqlanmadi. "
                    f"Bo'sh oraliqqa sig'magan vazifalar: {sigmagan}.",
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "reja_sigmaganini_yuborish")
            return

        if yangi_taklif.task_blocks != taklif.task_blocks:
            bot.answer_callback_query(
                call.id, "Jadval o'zgargan. Yangilangan vaqtlarni ko'rib, qayta tasdiqlang."
            )
            _reja_taklifini_telegramga_chiqarish(chat_id, call.message, user_id, yangi_taklif)
            return

        try:
            database.save_daily_plan_with_blocks(
                yangi_taklif.content,
                model=yangi_taklif.model,
                plan_date=yangi_taklif.plan_date,
                blocks=list(yangi_taklif.task_blocks),
            )
        except database.ScheduleConflictError:
            try:
                yangilangan = reja_vaqtlarini_qayta_hisoblash(yangi_taklif)
            except (AIPlannerError, database.DatabaseError, ValueError) as xato:
                baza_xatosini_qayd_et(xato, "rejani_race_holatida_qayta_tekshirish")
                yangilangan = None
            if yangilangan is not None and yangilangan.task_blocks != yangi_taklif.task_blocks:
                bot.answer_callback_query(
                    call.id, "Jadval tasdiqlash vaqtida yangilandi. Yangi vaqtlarni ko'rib chiqing."
                )
                _reja_taklifini_telegramga_chiqarish(chat_id, call.message, user_id, yangilangan)
                return
            with PENDING_PLANS_LOCK:
                hozirgi = PENDING_PLANS.get(pending_key)
                if hozirgi and hozirgi["token"] == token:
                    PENDING_PLANS.pop(pending_key, None)
            bot.answer_callback_query(
                call.id, "Jadval yana o'zgardi. Reja saqlanmadi; /plan ni qayta yuboring.", show_alert=True
            )
            try:
                bot.edit_message_reply_markup(chat_id=chat_id, message_id=call.message.message_id, reply_markup=None)
                if yangilangan is None:
                    sigmagan = ", ".join(
                        f"#{item['task_id']} {item['task_title']}" for item in yangi_taklif.task_details
                    )
                    bot.send_message(
                        chat_id,
                        f"Bo'sh oraliqqa sig'magan vazifalar: {sigmagan}. Reja saqlanmadi.",
                    )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "eskirgan_reja_tugmalarini_olib_tashlash")
            return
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
                f"✅ {yangi_taklif.plan_date} uchun reja vaqt bloklari bilan tasdiqlandi va saqlandi.\n"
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
            available_from=taklif.available_from,
            available_until=taklif.available_until,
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

    if call.data.startswith("lr_"):
        _lab_hisobot_tugmasi(call)
        return

    if call.data.startswith("ac_"):
        _ai_togaragi_konspekt_tugmasi(call)
        return

    if call.data.startswith("th_"):
        kritik_muddat_tugmasi_bosilganda(call)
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


HAFTA_KUNLARI = {
    1: "Dushanba",
    2: "Seshanba",
    3: "Chorshanba",
    4: "Payshanba",
    5: "Juma",
    6: "Shanba",
    7: "Yakshanba",
}


def _akademik_xabarni_yuborish(message, matn):
    bolaklar = telegram_matnni_bolaklash(matn)
    bot.reply_to(message, bolaklar[0])
    for bolak in bolaklar[1:]:
        bot.send_message(message.chat.id, bolak)


def _jadval_qatorini_yozish(dars):
    xona = dars["room"] or "xona belgilanmagan"
    return (
        f"{dars['start_time']}–{dars['end_time']} | {dars['subject']} | "
        f"{dars['lesson_type']} | {xona} | ID {dars['id']} | Manba: {dars['source']}"
    )


def _akademik_xatoni_yuborish(message, xato, amal):
    if isinstance(xato, database.DatabaseError):
        baza_xatosini_qayd_et(xato, amal)
    bot.reply_to(message, str(xato))


LAB_MAYDON_ALIASLARI = {
    "maqsad": "goal",
    "goal": "goal",
    "bajarilgan_ish": "work_done",
    "bajarilgan ish": "work_done",
    "ish": "work_done",
    "natija": "result",
    "natijalar": "result",
    "kod": "code",
    "xulosa": "conclusion",
}
LAB_MAYDON_NOMLARI = {
    "goal": "Maqsad",
    "work_done": "Bajarilgan ish",
    "result": "Natijalar",
    "code": "Talaba kiritgan kod",
    "conclusion": "Xulosa",
}
LAB_RASMLAR_ENG_KOP = 5
LAB_RASM_ENG_KATTA_HAJM = 5 * 1024 * 1024


def _lab_hisobot_matni(qoralama):
    qatorlar = [
        "Amaliy ish hisoboti qoralamasi",
        f"Fan: {qoralama['fan']}",
        f"Mavzu: {qoralama['mavzu']}",
        f"Talaba: {lab_report.TALABA_TOLDIRADI}",
        "",
    ]
    for kalit, sarlavha in LAB_MAYDON_NOMLARI.items():
        qatorlar.extend([f"{sarlavha}:", qoralama.get(kalit) or lab_report.TALABA_TOLDIRADI, ""])
    qatorlar.extend([
        "Rasmlar va dalillar:",
        f"{len(qoralama['images'])} ta surat qo'shilgan." if qoralama["images"] else lab_report.TALABA_TOLDIRADI,
        "",
        "Maydonni to'ldirish: /labset maqsad | Matn",
        "Boshqa maydonlar: bajarilgan_ish, natija, kod, xulosa.",
        "Qoralamani bekor qilish: /cancel",
    ])
    return "\n".join(qatorlar)


def _lab_klaviatura(token):
    klaviatura = InlineKeyboardMarkup()
    klaviatura.row(
        InlineKeyboardButton("✅ Tasdiqlab Word faylini olish", callback_data=f"lr_ok_{token}"),
        InlineKeyboardButton("Bekor qilish", callback_data=f"lr_cancel_{token}"),
    )
    return klaviatura


def _lab_qoralamani_korsatish(message, pending_key):
    with PENDING_LAB_REPORTS_LOCK:
        qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if not qoralama:
            bot.reply_to(message, "Faol hisobot qoralamasi topilmadi. /labreport yuboring.")
            return
        if qoralama.get("holat") in {"ko'rib_chiqilmoqda", "tasdiqlanmoqda"}:
            bot.reply_to(message, "Hisobot oynasi yangilanmoqda. Birozdan keyin qayta urinib ko'ring.")
            return
        old_xabar_id = qoralama.get("preview_message_id")
        token = uuid.uuid4().hex[:12]
        qoralama.update({"token": token, "holat": "ko'rib_chiqilmoqda", "preview_message_id": None})
        matn = _lab_hisobot_matni(qoralama)

    if old_xabar_id is not None:
        try:
            bot.edit_message_reply_markup(
                chat_id=message.chat.id, message_id=old_xabar_id, reply_markup=None
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "eski_hisobot_tugmalarini_olib_tashlash")

    bolaklar = telegram_matnni_bolaklash(matn)
    yuborilgan = None
    try:
        for indeks, bolak in enumerate(bolaklar):
            tugma = _lab_klaviatura(token) if indeks == len(bolaklar) - 1 else None
            if indeks == 0:
                yuborilgan = bot.reply_to(message, bolak, reply_markup=tugma)
            else:
                yuborilgan = bot.send_message(message.chat.id, bolak, reply_markup=tugma)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "hisobot_qoralamasini_yuborish")
        with PENDING_LAB_REPORTS_LOCK:
            joriy = PENDING_LAB_REPORTS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        return

    with PENDING_LAB_REPORTS_LOCK:
        joriy = PENDING_LAB_REPORTS.get(pending_key)
        if joriy and joriy.get("token") == token:
            joriy["preview_message_id"] = getattr(yuborilgan, "message_id", None)
            joriy["holat"] = "tayyor"


@bot.message_handler(commands=["labreport"])
def amaliy_hisobotni_boshlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    argument = (message.text or "").partition(" ")[2].strip()
    if "|" not in argument:
        bot.reply_to(message, "Foydalanish: /labreport Fan | Amaliy ish mavzusi")
        return
    fan, mavzu = (qism.strip() for qism in argument.split("|", 1))
    if not fan or not mavzu:
        bot.reply_to(message, "Fan va amaliy ish mavzusini alohida kiriting.")
        return
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_LAB_REPORTS_LOCK:
        if pending_key in PENDING_LAB_REPORTS:
            bot.reply_to(message, "Avvalgi qoralama mavjud. Uni to'ldiring yoki /cancel bilan bekor qiling.")
            return
        PENDING_LAB_REPORTS[pending_key] = {
            "fan": fan,
            "mavzu": mavzu,
            "goal": "",
            "work_done": "",
            "result": "",
            "code": "",
            "conclusion": "",
            "images": [],
            "token": None,
            "holat": "tayyorlash",
            "preview_message_id": None,
            "file_path": None,
        }
    _lab_qoralamani_korsatish(message, pending_key)


@bot.message_handler(commands=["labset"])
def amaliy_hisobot_maydonini_toldirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    argument = (message.text or "").partition(" ")[2].strip()
    if "|" not in argument:
        bot.reply_to(message, "Foydalanish: /labset maydon | Matn. Masalan: /labset natija | 2.4 sekund")
        return
    maydon, qiymat = (qism.strip() for qism in argument.split("|", 1))
    kalit = LAB_MAYDON_ALIASLARI.get(maydon.casefold())
    if kalit is None:
        bot.reply_to(message, "Maydonlar: maqsad, bajarilgan_ish, natija, kod yoki xulosa.")
        return
    if len(qiymat) > 20000:
        bot.reply_to(message, "Maydon matni 20000 belgidan oshmasligi kerak.")
        return
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_LAB_REPORTS_LOCK:
        qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if not qoralama:
            bot.reply_to(message, "Avval /labreport Fan | Mavzu yuboring.")
            return
        if qoralama.get("holat") != "tayyor":
            bot.reply_to(message, "Hisobot oynasi yangilanmoqda. Birozdan keyin qayta urinib ko'ring.")
            return
        qoralama[kalit] = "" if qiymat.casefold() in {"-", "/skip", "talaba to'ldiradi"} else qiymat
        qoralama["file_path"] = None
    _lab_qoralamani_korsatish(message, pending_key)


@bot.message_handler(content_types=["photo"])
def amaliy_hisobotga_surat_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_LAB_REPORTS_LOCK:
        qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if not qoralama:
            bot.reply_to(message, "Suratni qoralamaga qo'shish uchun avval /labreport yuboring.")
            return
        if qoralama.get("holat") != "tayyor":
            bot.reply_to(message, "Hisobot oynasi yangilanmoqda. Birozdan keyin qayta urinib ko'ring.")
            return
        if len(qoralama["images"]) >= LAB_RASMLAR_ENG_KOP:
            bot.reply_to(message, f"Hisobotga ko'pi bilan {LAB_RASMLAR_ENG_KOP} ta surat qo'shish mumkin.")
            return

    suratlar = getattr(message, "photo", None) or []
    surat = suratlar[-1] if suratlar else None
    hajm = getattr(surat, "file_size", None)
    if not surat or (hajm is not None and hajm > LAB_RASM_ENG_KATTA_HAJM):
        bot.reply_to(message, "Surat topilmadi yoki 5 MB dan katta.")
        return
    try:
        fayl = bot.get_file(surat.file_id)
        baytlar = bot.download_file(fayl.file_path)
        if not baytlar or len(baytlar) > LAB_RASM_ENG_KATTA_HAJM:
            raise ValueError("Surat bo'sh yoki 5 MB dan katta.")
    except Exception as xato:
        logger.warning("Hisobot surati olinmadi: xato_turi=%s", type(xato).__name__)
        bot.reply_to(message, "Suratni hozir qabul qilib bo'lmadi. Qayta yuboring.")
        return
    with PENDING_LAB_REPORTS_LOCK:
        qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if not qoralama or qoralama.get("holat") != "tayyor":
            bot.reply_to(message, "Qoralama o'zgargan yoki tasdiqlanmoqda. Surat qo'shilmadi.")
            return
        if len(qoralama["images"]) >= LAB_RASMLAR_ENG_KOP:
            bot.reply_to(message, f"Hisobotga ko'pi bilan {LAB_RASMLAR_ENG_KOP} ta surat qo'shish mumkin.")
            return
        qoralama["images"].append(baytlar)
        qoralama["file_path"] = None
    _lab_qoralamani_korsatish(message, pending_key)


def _lab_hisobot_tugmasi(call):
    if not eslatma_egasimi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return
    xabar = getattr(call, "message", None)
    if not xabar or getattr(xabar.chat, "type", "") != "private" or xabar.chat.id != call.from_user.id:
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"ok", "cancel"}:
        bot.answer_callback_query(call.id, "Hisobot tugmasi noto'g'ri.", show_alert=True)
        return
    amal, token = qismlar[1], qismlar[2]
    pending_key = (xabar.chat.id, call.from_user.id)
    with PENDING_LAB_REPORTS_LOCK:
        qoralama = PENDING_LAB_REPORTS.get(pending_key)
        if not qoralama or qoralama.get("token") != token:
            bot.answer_callback_query(call.id, "Bu qoralama eskirgan. Yangisini ko'rib chiqing.", show_alert=True)
            return
        if qoralama.get("holat") == "tasdiqlanmoqda":
            bot.answer_callback_query(call.id, "Hisobot tayyorlanmoqda.")
            return
        if qoralama.get("holat") != "tayyor":
            bot.answer_callback_query(call.id, "Qoralama hali to'liq ko'rsatilmagan. Biroz kuting.", show_alert=True)
            return
        if amal == "cancel":
            PENDING_LAB_REPORTS.pop(pending_key, None)
            bekor_qilish = True
        else:
            qoralama["holat"] = "tasdiqlanmoqda"
            bekor_qilish = False
            nusxa = dict(qoralama)
            nusxa["images"] = list(qoralama["images"])

    if bekor_qilish:
        try:
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "hisobotni_bekor_qilish")
        bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
        bot.send_message(xabar.chat.id, "Amaliy ish hisoboti bekor qilindi. Word fayli yaratilmagan.")
        return

    try:
        yoli = nusxa.get("file_path")
        if not yoli:
            shablon = os.getenv("LIFEOS_LAB_REPORT_TEMPLATE", "").strip() or None
            yoli = lab_report.create_lab_report(
                nusxa["fan"], nusxa["mavzu"],
                goal=nusxa["goal"], work_done=nusxa["work_done"],
                result=nusxa["result"], code=nusxa["code"],
                conclusion=nusxa["conclusion"], images=nusxa["images"],
                template_path=shablon,
            )
            with PENDING_LAB_REPORTS_LOCK:
                joriy = PENDING_LAB_REPORTS.get(pending_key)
                if joriy and joriy.get("token") == token:
                    joriy["file_path"] = str(yoli)
        with open(yoli, "rb") as oqim:
            bot.send_document(
                xabar.chat.id,
                oqim,
                caption=f"{nusxa['fan']} — {nusxa['mavzu']} amaliy ish hisoboti.",
            )
    except Exception as xato:
        logger.warning("Amaliy hisobot tayyorlanmadi yoki yuborilmadi: xato_turi=%s", type(xato).__name__)
        with PENDING_LAB_REPORTS_LOCK:
            joriy = PENDING_LAB_REPORTS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        bot.answer_callback_query(call.id, "Hisobot yuborilmadi. Qoralama saqlandi; tugmani qayta bosing.", show_alert=True)
        return

    with PENDING_LAB_REPORTS_LOCK:
        joriy = PENDING_LAB_REPORTS.get(pending_key)
        if joriy and joriy.get("token") == token:
            PENDING_LAB_REPORTS.pop(pending_key, None)
    try:
        bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "hisobot_tasdiqlash_tugmalarini_olib_tashlash")
    bot.answer_callback_query(call.id, "Hisobot tasdiqlandi va yuborildi.")


def _oxirgi_sinxronlashni_formatlash():
    holat = database.get_latest_academic_sync()
    if holat is None:
        return (
            "Ma'lumotlar LifeOS mahalliy bazasidan olinadi. HEMIS fayl importi hali bajarilmagan."
        )
    vaqt = datetime.fromisoformat(
        holat["last_success_at"].replace("Z", "+00:00")
    ).astimezone(ZoneInfo("Asia/Tashkent"))
    jonli_holat = {
        "not_tested": "o'tkazilmagan",
        "verified": "oxirgi tekshiruvda ulangan",
        "failed": "uzilgan; mahalliy nusxa ishlatilmoqda",
    }.get(holat["live_check_status"], "noma'lum")
    return (
        f"Ma'lumotlar LifeOS mahalliy bazasidan olinadi. Oxirgi HEMIS importi: "
        f"{vaqt:%Y-%m-%d %H:%M} Toshkent vaqti ({holat['source_name']}).\n"
        f"Jonli HEMIS tekshiruvi: {jonli_holat}."
    )


@bot.message_handler(commands=["hemis_sync"])
def hemis_importni_boshlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    kalit = (message.chat.id, message.from_user.id)
    with PENDING_HEMIS_IMPORTS_LOCK:
        PENDING_HEMIS_IMPORTS.add(kalit)
    bot.reply_to(
        message,
        "LifeOS HEMIS JSON faylini keyingi xabar sifatida yuboring. "
        "Fayl 2 MB dan kichik bo'lsin. Bekor qilish uchun /cancel yuboring. "
        "Namuna: data/samples/hemis_export_sample.json. "
        "Namuna importi jonli HEMIS ulanishini tasdiqlamaydi.",
    )


@bot.message_handler(content_types=["document"])
def hemis_json_faylini_import_qilish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    kalit = (message.chat.id, message.from_user.id)
    with PENDING_HEMIS_IMPORTS_LOCK:
        if kalit not in PENDING_HEMIS_IMPORTS:
            bot.reply_to(message, "Avval /hemis_sync buyrug'ini yuboring.")
            return

    hujjat = getattr(message, "document", None)
    fayl_nomi = getattr(hujjat, "file_name", "") if hujjat else ""
    fayl_hajmi = getattr(hujjat, "file_size", None) if hujjat else None
    if not fayl_nomi.lower().endswith(".json"):
        bot.reply_to(message, "Faqat .json fayl yuboring. Import hali bekor qilinmadi.")
        return
    if (
        isinstance(fayl_hajmi, bool)
        or not isinstance(fayl_hajmi, int)
        or not 1 <= fayl_hajmi <= hemis_sync.BAKS_ENG_KATTA
    ):
        bot.reply_to(message, "Fayl hajmi 1 baytdan 2 MB gacha bo'lishi kerak.")
        return
    with PENDING_HEMIS_IMPORTS_LOCK:
        if kalit not in PENDING_HEMIS_IMPORTS:
            bot.reply_to(message, "HEMIS fayl importi bekor qilingan yoki yakunlangan.")
            return
        PENDING_HEMIS_IMPORTS.discard(kalit)

    try:
        malumot = bot.get_file(hujjat.file_id)
        fayl_baytlari = bot.download_file(malumot.file_path)
        if len(fayl_baytlari) != fayl_hajmi:
            raise hemis_sync.HemisImportError("Yuklangan fayl hajmi kutilgan qiymatga mos kelmadi.")
        natija = hemis_sync.import_payload(fayl_baytlari)
    except (hemis_sync.HemisImportError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "hemis_fayl_importi")
        bot.reply_to(message, f"Import bajarilmadi: {xato}")
        return
    except Exception as xato:
        logger.warning("HEMIS fayl importi to'xtadi: xato_turi=%s", type(xato).__name__)
        bot.reply_to(message, "Faylni import qilib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    bot.reply_to(message, hemis_sync.natijani_formatlash(natija))


@bot.message_handler(commands=["schedule"])
def universitet_jadvalini_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip().casefold()
    if qism not in ("", "hafta"):
        bot.reply_to(message, "Foydalanish: /schedule yoki /schedule hafta")
        return
    bugun = datetime.now(ZoneInfo("Asia/Tashkent")).date()
    try:
        if qism == "hafta":
            qatorlar = []
            for siljish in range(7):
                sana = bugun + timedelta(days=siljish)
                darslar = database.get_class_schedule(
                    weekday=sana.isoweekday(), on_date=sana.isoformat()
                )
                if darslar:
                    qatorlar.append(f"{HAFTA_KUNLARI[sana.isoweekday()]} {sana.isoformat()}")
                    qatorlar.extend(_jadval_qatorini_yozish(dars) for dars in darslar)
                    qatorlar.append("")
            matn = "Keyingi 7 kunlik universitet jadvali:\n\n" + ("\n".join(qatorlar).strip() or "Bu davrda dars kiritilmagan.")
        else:
            darslar = database.get_class_schedule(
                weekday=bugun.isoweekday(), on_date=bugun.isoformat()
            )
            qatorlar = [_jadval_qatorini_yozish(dars) for dars in darslar]
            matn = (
                f"Bugungi jadval — {HAFTA_KUNLARI[bugun.isoweekday()]}, {bugun.isoformat()}:\n\n"
                + ("\n".join(qatorlar) if qatorlar else "Bugun uchun dars kiritilmagan.")
            )
        matn += "\n\n" + _oxirgi_sinxronlashni_formatlash()
        _akademik_xabarni_yuborish(message, matn)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "universitet_jadvali")


@bot.message_handler(commands=["addclass"])
def dars_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 5 <= len(maydonlar) <= 8:
        bot.reply_to(
            message,
            "Format: /addclass kun | HH:MM-HH:MM | Fan | Dars turi | Xona "
            "| amal boshlanish sanasi | amal tugash sanasi | manba",
        )
        return
    try:
        if "-" not in maydonlar[1]:
            raise ValueError("Vaqt oralig'i HH:MM-HH:MM shaklida bo'lishi kerak.")
        boshlanish, tugash = (q.strip() for q in maydonlar[1].split("-", 1))
        kun = int(maydonlar[0])
        valid_from = maydonlar[5] if len(maydonlar) > 5 and maydonlar[5] else None
        valid_until = maydonlar[6] if len(maydonlar) > 6 and maydonlar[6] not in ("", "-") else None
        source = maydonlar[7] if len(maydonlar) > 7 and maydonlar[7] else "manual"
        dars = database.add_class_schedule(
            kun, boshlanish, tugash, maydonlar[2], maydonlar[3],
            None if maydonlar[4] in ("", "-") else maydonlar[4],
            valid_from, valid_until, source,
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "universitet_darsi_qoshish")
        return
    bot.reply_to(message, f"Dars qo'shildi. ID: {dars['id']}. Manba: {dars['source']}.")


@bot.message_handler(commands=["editclass"])
def darsni_tahrirlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 6 <= len(maydonlar) <= 9 or not maydonlar[0].isdigit():
        bot.reply_to(
            message,
            "Format: /editclass ID | kun | HH:MM-HH:MM | Fan | Dars turi | Xona "
            "| amal boshlanish sanasi | amal tugash sanasi | manba",
        )
        return
    try:
        if "-" not in maydonlar[2]:
            raise ValueError("Vaqt oralig'i HH:MM-HH:MM shaklida bo'lishi kerak.")
        boshlanish, tugash = (q.strip() for q in maydonlar[2].split("-", 1))
        qiymatlar = {
            "weekday": int(maydonlar[1]),
            "start_time": boshlanish,
            "end_time": tugash,
            "subject": maydonlar[3],
            "lesson_type": maydonlar[4],
            "room": None if maydonlar[5] in ("", "-") else maydonlar[5],
        }
        if len(maydonlar) > 6 and maydonlar[6]:
            qiymatlar["valid_from"] = maydonlar[6]
        if len(maydonlar) > 7:
            qiymatlar["valid_until"] = None if maydonlar[7] in ("", "-") else maydonlar[7]
        if len(maydonlar) > 8 and maydonlar[8]:
            qiymatlar["source"] = maydonlar[8]
        dars = database.update_class_schedule(int(maydonlar[0]), **qiymatlar)
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "universitet_darsini_tahrirlash")
        return
    if dars is None:
        bot.reply_to(message, "Bunday ID li dars topilmadi.")
        return
    bot.reply_to(message, f"Dars yangilandi: ID {dars['id']} | {_jadval_qatorini_yozish(dars)}")


@bot.message_handler(commands=["delclass"])
def darsni_ochirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit():
        bot.reply_to(message, "Dars ID raqamini kiriting. Misol: /delclass 12")
        return
    try:
        dars = database.delete_class_schedule(int(qism))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "universitet_darsini_ochirish")
        return
    bot.reply_to(message, "Dars o'chirildi." if dars else "Bunday ID li dars topilmadi.")


def _muddat_sana_va_vaqtini_ajratish(matn):
    qism = matn.split(maxsplit=1)
    sana = qism[0] if qism else ""
    vaqt = qism[1] if len(qism) > 1 else None
    return sana, vaqt


def kritik_muddat_tugmasi_bosilganda(call):
    """Ega va muddat holatini qayta tekshirib, tezkor tezis tuzilmasini yuboradi."""
    if call.message is None:
        bot.answer_callback_query(call.id, "Bu tugma yaroqsiz.", show_alert=True)
        return
    if not eslatma_egasimi(call.from_user.id) or getattr(call.message.chat, "type", "private") != "private":
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qism = call.data.partition("_")[2]
    if not qism.isdigit() or int(qism) < 1:
        bot.answer_callback_query(call.id, "Muddat raqami yaroqsiz.", show_alert=True)
        return

    try:
        muddat = database.get_academic_deadline(int(qism))
        if muddat is None:
            bot.answer_callback_query(call.id, "Bu muddat topilmadi yoki o'chirilgan.", show_alert=True)
            return
        if muddat["status"] != "pending":
            bot.answer_callback_query(call.id, "Bu topshiriq allaqachon bajarilgan.", show_alert=True)
            return
        hudud = ZoneInfo(REMINDER_TIMEZONE)
        hozir = datetime.now(hudud)
        soat = muddat["due_time"] or "23:59:59"
        tugash = datetime.fromisoformat(f"{muddat['due_date']}T{soat}").replace(tzinfo=hudud)
        qolgan = tugash - hozir
        if qolgan < timedelta(0):
            bot.answer_callback_query(call.id, "Bu topshiriq muddati o'tib ketgan.", show_alert=True)
            return
        if qolgan >= timedelta(hours=24):
            bot.answer_callback_query(call.id, "Bu muddat endi 24 soatlik tezkor oynada emas.", show_alert=True)
            return
    except (database.DatabaseError, ValueError, ZoneInfoNotFoundError) as xato:
        baza_xatosini_qayd_et(xato, "kritik_muddatni_qayta_tekshirish")
        bot.answer_callback_query(call.id, "Muddatni qayta tekshirib bo'lmadi.", show_alert=True)
        return

    vaqt_matni = muddat["due_date"]
    if muddat["due_time"]:
        vaqt_matni += f" {muddat['due_time']}"
    matn = (
        f"📝 Tezis uchun tezkor tuzilma\n"
        f"Fan: {muddat['subject']}\n"
        f"Topshiriq: {muddat['title']}\n"
        f"Muddat: {vaqt_matni}\n\n"
        "1. Topshiriq shartini aniqlang: mavzu, hajm, format va baholash mezoni.\n"
        "2. Asosiy savolni bitta aniq jumlada yozing.\n"
        "3. O'z tezis fikringizni bir jumlada bayon qiling.\n"
        "4. Fikringizni asoslaydigan 2 yoki 3 ishonchli manbani tekshiring.\n"
        "5. Har bir dalilga manba va qisqa izoh qo'shing.\n"
        "6. Kirish, dalillar va xulosa qismlarini yozib, topshiriq shartiga mosligini tekshiring.\n\n"
        "Bu tuzilmani tekshirilgan manbalar va o'z fikringiz bilan to'ldiring."
    )
    bot.answer_callback_query(call.id, "Tezis tuzilmasi tayyor.")
    bolaklar = telegram_matnni_bolaklash(matn)
    try:
        for bolak in bolaklar:
            bot.send_message(call.message.chat.id, bolak)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "kritik_muddat_tezis_tuzilmasini_yuborish")


def _muddatlarni_formatlash(muddatlar):
    if not muddatlar:
        return "Hozircha ochiq akademik muddat yo'q."
    qatorlar = ["Ochiq akademik muddatlar:"]
    for muddat in muddatlar:
        vaqt = f" {muddat['due_time']}" if muddat["due_time"] else ""
        qatorlar.append(
            f"ID {muddat['id']} | {muddat['due_date']}{vaqt} | "
            f"{muddat['subject']} | {muddat['title']} | Manba: {muddat['source']}"
        )
    return "\n".join(qatorlar)


@bot.message_handler(commands=["deadlines"])
def akademik_muddatlarni_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    try:
        matn = _muddatlarni_formatlash(database.get_academic_deadlines())
        matn += "\n\n" + _oxirgi_sinxronlashni_formatlash()
        _akademik_xabarni_yuborish(message, matn)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "akademik_muddatlarni_olish")


@bot.message_handler(commands=["adddeadline"])
def akademik_muddat_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 3 <= len(maydonlar) <= 4:
        bot.reply_to(message, "Format: /adddeadline Fan | Topshiriq | YYYY-MM-DD [HH:MM] | manba")
        return
    try:
        sana, vaqt = _muddat_sana_va_vaqtini_ajratish(maydonlar[2])
        source = maydonlar[3] if len(maydonlar) == 4 and maydonlar[3] else "manual"
        muddat = database.add_academic_deadline(
            maydonlar[0], maydonlar[1], sana, vaqt, source
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "akademik_muddat_qoshish")
        return
    bot.reply_to(message, f"Muddat qo'shildi. ID: {muddat['id']}. Manba: {muddat['source']}.")


@bot.message_handler(commands=["editdeadline"])
def akademik_muddatni_tahrirlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 4 <= len(maydonlar) <= 5 or not maydonlar[0].isdigit():
        bot.reply_to(message, "Format: /editdeadline ID | Fan | Topshiriq | YYYY-MM-DD [HH:MM] | manba")
        return
    try:
        sana, vaqt = _muddat_sana_va_vaqtini_ajratish(maydonlar[3])
        qiymatlar = {"subject": maydonlar[1], "title": maydonlar[2], "due_date": sana, "due_time": vaqt}
        if len(maydonlar) == 5 and maydonlar[4]:
            qiymatlar["source"] = maydonlar[4]
        muddat = database.update_academic_deadline(int(maydonlar[0]), **qiymatlar)
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "akademik_muddatni_tahrirlash")
        return
    if muddat is None:
        bot.reply_to(message, "Bunday ID li muddat topilmadi.")
        return
    bot.reply_to(message, f"Akademik muddat yangilandi. ID: {muddat['id']}.")


@bot.message_handler(commands=["donedeadline"])
def akademik_muddatni_tugatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit():
        bot.reply_to(message, "Muddat ID raqamini kiriting. Misol: /donedeadline 12")
        return
    try:
        muddat = database.complete_academic_deadline(int(qism))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "akademik_muddatni_tugatish")
        return
    bot.reply_to(message, "Muddat bajarildi." if muddat else "Bunday ID li muddat topilmadi.")


@bot.message_handler(commands=["deldeadline"])
def akademik_muddatni_ochirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit():
        bot.reply_to(message, "Muddat ID raqamini kiriting. Misol: /deldeadline 12")
        return
    try:
        muddat = database.delete_academic_deadline(int(qism))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "akademik_muddatni_ochirish")
        return
    bot.reply_to(message, "Akademik muddat o'chirildi." if muddat else "Bunday ID li muddat topilmadi.")


def _imtihonlar_royxatini_tuzish(bandlar):
    bugun = _kun_sanasini_olish()
    kelgusi_sanalar = sorted(
        band["exam_date"] for band in bandlar
        if band.get("exam_date") and band["exam_date"] >= bugun
    )
    qatorlar = ["Semestr imtihonlari va tayyorgarlik holati:"]
    if kelgusi_sanalar:
        yaqin_sana = kelgusi_sanalar[0]
        yaqinlar = [band for band in bandlar if band.get("exam_date") == yaqin_sana]
        qatorlar.append(f"\nYaqin imtihon: {yaqin_sana}")
        for band in yaqinlar:
            qatorlar.append(
                f"- {band['subject']} | {band['topic']} | "
                f"O'zlashtirish: {band['mastery_score']} foiz"
            )
    else:
        qatorlar.append("\nYaqin sanali imtihon kiritilmagan.")

    kam_tayyor = [band for band in bandlar if band["mastery_score"] < 70]
    qatorlar.append("\nKam tayyorlangan mavzular (70 foizdan past):")
    if kam_tayyor:
        qatorlar.extend(
            f"- {band['subject']} | {band['topic']} | "
            f"{band['mastery_score']} foiz | Imtihon: {band['exam_date'] or 'sana kiritilmagan'}"
            for band in kam_tayyor
        )
    else:
        qatorlar.append("- Bunday mavzu yo'q.")
    qatorlar.append("\nTayyorgarlik mavzulari: /addexam bilan qo'shing, /editexam bilan yangilang.")
    return "\n".join(qatorlar)


@bot.message_handler(commands=["exam", "exams"])
def imtihonga_tayyorgarlikni_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    try:
        bandlar = database.get_exam_prep_items()
        if not bandlar:
            bot.reply_to(message, "Imtihon mavzulari kiritilmagan. /addexam bilan qo'shing.")
            return
        matn = _imtihonlar_royxatini_tuzish(bandlar)
        _akademik_xabarni_yuborish(message, matn)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "imtihonga_tayyorgarlikni_olish")


@bot.message_handler(commands=["addexam"])
def imtihon_mavzusi_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 4 <= len(maydonlar) <= 6:
        bot.reply_to(message, "Format: /addexam Fan | YYYY-MM-DD | Mavzu | O'zlashtirish foizi")
        return
    try:
        ikkinchi_sana = maydonlar[1] == "-" or bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", maydonlar[1]))
        uchinchi_sana = maydonlar[2] == "-" or bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", maydonlar[2]))
        if len(maydonlar) == 4 and ikkinchi_sana and maydonlar[3].isdigit():
            if maydonlar[1] == "-":
                raise ValueError("Imtihon sanasini YYYY-MM-DD shaklida kiriting.")
            item = database.add_exam_prep_item(
                maydonlar[0], maydonlar[2],
                exam_date=maydonlar[1], mastery_score=int(maydonlar[3]),
            )
        elif uchinchi_sana and maydonlar[3].isdigit():
            muddat_id = None if len(maydonlar) < 5 or maydonlar[4] in ("", "-") else int(maydonlar[4])
            izoh = maydonlar[5] if len(maydonlar) > 5 else None
            item = database.add_exam_prep_item(
                maydonlar[0], maydonlar[1],
                None if maydonlar[2] == "-" else maydonlar[2],
                int(maydonlar[3]), muddat_id, izoh,
            )
        else:
            raise ValueError("Format: /addexam Fan | YYYY-MM-DD | Mavzu | O'zlashtirish foizi")
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "imtihon_mavzusi_qoshish")
        return
    bot.reply_to(
        message,
        f"Tayyorgarlik mavzusi qo'shildi. ID {item['id']} | "
        f"Imtihon: {item['exam_date'] or 'sana kiritilmagan'} | "
        f"O'zlashtirish: {item['mastery_score']} foiz.",
    )


@bot.message_handler(commands=["editexam"])
def imtihon_mavzusini_tahrirlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if not 5 <= len(maydonlar) <= 7 or not maydonlar[0].isdigit():
        bot.reply_to(message, "Format: /editexam ID | Fan | YYYY-MM-DD | Mavzu | O'zlashtirish foizi")
        return
    try:
        if len(maydonlar) == 5 and (maydonlar[2] == "-" or re.fullmatch(r"\d{4}-\d{2}-\d{2}", maydonlar[2])):
            item = database.update_exam_prep_item(
                int(maydonlar[0]), subject=maydonlar[1], exam_date=None if maydonlar[2] == "-" else maydonlar[2],
                topic=maydonlar[3], mastery_score=int(maydonlar[4]),
            )
        else:
            target_date = None if maydonlar[3] in ("", "-") else maydonlar[3]
            deadline_id = None
            if len(maydonlar) > 5 and maydonlar[5] not in ("", "-"):
                deadline_id = int(maydonlar[5])
            izoh = maydonlar[6] if len(maydonlar) > 6 else None
            item = database.update_exam_prep_item(
                int(maydonlar[0]), subject=maydonlar[1], topic=maydonlar[2],
                target_date=target_date, planned_minutes=int(maydonlar[4]),
                academic_deadline_id=deadline_id, notes=izoh,
            )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "imtihon_mavzusini_tahrirlash")
        return
    bot.reply_to(
        message,
        f"Tayyorgarlik yangilandi. ID {item['id']} | "
        f"O'zlashtirish: {item['mastery_score']} foiz."
        if item else "Bunday ID li mavzu topilmadi.",
    )


@bot.message_handler(commands=["doneexam"])
def imtihon_mavzusini_tugatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit():
        bot.reply_to(message, "Mavzu ID raqamini kiriting. Misol: /doneexam 12")
        return
    try:
        item = database.complete_exam_prep_item(int(qism))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "imtihon_mavzusini_tugatish")
        return
    bot.reply_to(message, "Tayyorgarlik bajarildi." if item else "Bunday ID li mavzu topilmadi.")


@bot.message_handler(commands=["delexam"])
def imtihon_mavzusini_ochirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit():
        bot.reply_to(message, "Mavzu ID raqamini kiriting. Misol: /delexam 12")
        return
    try:
        item = database.delete_exam_prep_item(int(qism))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "imtihon_mavzusini_ochirish")
        return
    bot.reply_to(message, "Tayyorgarlik mavzusi o'chirildi." if item else "Bunday ID li mavzu topilmadi.")


def _ai_togaragi_klaviaturasi(token):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("✅ Tasdiqlab saqlash", callback_data=f"ac_save_{token}"),
        InlineKeyboardButton("Bekor qilish", callback_data=f"ac_cancel_{token}"),
    )
    return klaviatura


def _ai_togaragi_konspekt_tugmasi(call):
    if not eslatma_egasimi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return
    xabar = getattr(call, "message", None)
    if not xabar or getattr(xabar.chat, "type", "") != "private" or xabar.chat.id != call.from_user.id:
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"save", "cancel"}:
        bot.answer_callback_query(call.id, "Konspekt tugmasi yaroqsiz.", show_alert=True)
        return
    pending_key = (xabar.chat.id, call.from_user.id)
    amal, token = qismlar[1], qismlar[2]
    with PENDING_AI_CLUB_NOTES_LOCK:
        qoralama = PENDING_AI_CLUB_NOTES.get(pending_key)
        if not qoralama or qoralama.get("token") != token:
            bot.answer_callback_query(call.id, "Bu qoralama eskirgan. Yangisini so'rang.", show_alert=True)
            return
        if qoralama.get("holat") != "tayyor":
            bot.answer_callback_query(call.id, "Konspekt hali tayyor emas.", show_alert=True)
            return
        if amal == "cancel":
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
            konspekt = None
        else:
            qoralama["holat"] = "saqlanmoqda"
            konspekt = dict(qoralama)

    if amal == "cancel":
        try:
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "ai_togaragi_qoralamasini_bekor_qilish")
        bot.answer_callback_query(call.id, "Konspekt saqlanmadi.")
        bot.send_message(xabar.chat.id, "AI to'garagi konspekti bekor qilindi.")
        return

    try:
        yozuv = database.add_ai_club_note(konspekt["topic"], konspekt["content"])
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "ai_togaragi_konspektini_saqlash")
        with PENDING_AI_CLUB_NOTES_LOCK:
            joriy = PENDING_AI_CLUB_NOTES.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        bot.answer_callback_query(call.id, "Konspekt saqlanmadi. Qoralama saqlandi; qayta urinib ko'ring.", show_alert=True)
        return

    with PENDING_AI_CLUB_NOTES_LOCK:
        joriy = PENDING_AI_CLUB_NOTES.get(pending_key)
        if joriy and joriy.get("token") == token:
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
    try:
        bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "ai_togaragi_tasdiqlash_tugmalarini_olib_tashlash")
    bot.answer_callback_query(call.id, "Konspekt tasdiqlandi.")
    bot.send_message(xabar.chat.id, f"Konspekt saqlandi. Yozuv ID: {yozuv['id']}.")


@bot.message_handler(commands=["aitogaragi"])
def ai_togaragi_boshqarish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    mavzu = (message.text or "").partition(" ")[2].strip()
    if not mavzu:
        try:
            vazifalar = database.get_tasks(status="pending", domain="AI_Togaragi")
            konspektlar = database.get_ai_club_notes(limit=10)
        except (database.DatabaseError, ValueError) as xato:
            _akademik_xatoni_yuborish(message, xato, "ai_togaragi_royxati")
            return
        qatorlar = ["AI_Togaragi sohasidagi bajarilmagan vazifalar:"]
        qatorlar.extend(
            f"- #{v['id']} {v['title']} | ustuvorlik {v['priority']}"
            for v in vazifalar
        )
        if not vazifalar:
            qatorlar.append("- Vazifa topilmadi. /add AI_Togaragi | Vazifa nomi bilan qo'shing.")
        qatorlar.append("\nTasdiqlangan konspektlar:")
        qatorlar.extend(
            f"- ID {q['id']} | {q['topic']} | {q['created_at']}"
            for q in reversed(konspektlar)
        )
        if not konspektlar:
            qatorlar.append("- Hali saqlangan konspekt yo'q.")
        qatorlar.append("\nYangi konspekt qoralamasi: /aitogaragi Mavzu")
        _akademik_xabarni_yuborish(message, "\n".join(qatorlar))
        return
    if len(mavzu) > 300:
        bot.reply_to(message, "Mavzu 300 belgidan oshmasligi kerak.")
        return

    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_AI_CLUB_NOTES_LOCK:
        if pending_key in PENDING_AI_CLUB_NOTES:
            bot.reply_to(message, "Oldingi AI to'garagi qoralamasi bor. Uni tasdiqlang yoki /cancel yuboring.")
            return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return
    kutish_xabari = bot.reply_to(message, "AI to'garagi uchun konspekt tayyorlanmoqda...")
    with PENDING_AI_CLUB_NOTES_LOCK:
        PENDING_AI_CLUB_NOTES[pending_key] = {
            "topic": mavzu,
            "content": None,
            "token": None,
            "holat": "yaratilmoqda",
            "preview_message_id": None,
        }
    try:
        konspekt_matni = ai_togaragi_konspektini_tuzish(mavzu)
    except (AIPlannerError, ValueError) as xato:
        logger.warning("AI to'garagi konspekti tayyorlanmadi: xato_turi=%s", type(xato).__name__)
        with PENDING_AI_CLUB_NOTES_LOCK:
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
        try:
            bot.edit_message_text(
                chat_id=message.chat.id, message_id=kutish_xabari.message_id, text=str(xato)
            )
        except ApiTelegramException as telegram_xatosi:
            telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "ai_togaragi_xatosini_yuborish")
        return
    except Exception as xato:
        logger.warning("AI to'garagi ichki xato bilan to'xtadi: xato_turi=%s", type(xato).__name__)
        with PENDING_AI_CLUB_NOTES_LOCK:
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
        try:
            bot.edit_message_text(
                chat_id=message.chat.id, message_id=kutish_xabari.message_id,
                text="Konspektni hozir tayyorlab bo'lmadi. Keyinroq qayta urinib ko'ring.",
            )
        except ApiTelegramException as telegram_xatosi:
            telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "ai_togaragi_xatosini_yuborish")
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    with PENDING_AI_CLUB_NOTES_LOCK:
        joriy = PENDING_AI_CLUB_NOTES.get(pending_key)
        if not joriy or joriy.get("bekor_qilish_so'raldi"):
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
            bekor_qilingan = True
        else:
            bekor_qilingan = False
            token = uuid.uuid4().hex[:12]
            joriy.update({"content": konspekt_matni, "token": token, "holat": "ko'rsatilmoqda"})
    if bekor_qilingan:
        try:
            bot.edit_message_text(
                chat_id=message.chat.id, message_id=kutish_xabari.message_id,
                text="AI to'garagi so'rovi bekor qilindi. Konspekt saqlanmadi.",
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "bekor_qilingan_ai_togaragi_sorovi")
        return

    matn = (
        f"AI to'garagi konspekti qoralamasi\nMavzu: {mavzu}\n\n{konspekt_matni}\n\n"
        "Ko'rib chiqing. Saqlash faqat tasdiqlash tugmasi bosilganda bajariladi."
    )
    bolaklar = telegram_matnni_bolaklash(matn)
    yuborilgan = None
    try:
        bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=kutish_xabari.message_id,
            text=bolaklar[0],
            reply_markup=_ai_togaragi_klaviaturasi(token) if len(bolaklar) == 1 else None,
        )
        yuborilgan = kutish_xabari if len(bolaklar) == 1 else None
        for indeks, bolak in enumerate(bolaklar[1:], start=1):
            yuborilgan = bot.send_message(
                message.chat.id,
                bolak,
                reply_markup=_ai_togaragi_klaviaturasi(token) if indeks == len(bolaklar) - 1 else None,
            )
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "ai_togaragi_qoralamasini_yuborish")
        with PENDING_AI_CLUB_NOTES_LOCK:
            PENDING_AI_CLUB_NOTES.pop(pending_key, None)
        return
    with PENDING_AI_CLUB_NOTES_LOCK:
        joriy = PENDING_AI_CLUB_NOTES.get(pending_key)
        if joriy and joriy.get("token") == token:
            joriy.update({"preview_message_id": getattr(yuborilgan, "message_id", None), "holat": "tayyor"})


@bot.message_handler(commands=["busy"])
def band_vaqtlarni_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    sana = (message.text or "").partition(" ")[2].strip() or _kun_sanasini_olish()
    try:
        darslar = database.get_class_schedule(on_date=sana)
        bandlar = database.get_busy_intervals(busy_date=sana)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "band_vaqtlarni_olish")
        return
    qatorlar = [f"{sana} kuni band vaqtlar:"]
    qatorlar.extend(
        f"Dars: {d['start_time']}-{d['end_time']} | {d['subject']}"
        for d in darslar
    )
    qatorlar.extend(
        f"Band vaqt: {b['start_time']}-{b['end_time']} | {b['title']} | ID {b['id']}"
        for b in bandlar if b["busy_type"] == "busy"
    )
    qatorlar.extend(
        f"Reja: {b['start_time']}-{b['end_time']} | {b['title']}"
        for b in bandlar if b["busy_type"] == "plan"
    )
    bot.reply_to(message, "\n".join(qatorlar) if len(qatorlar) > 1 else f"{sana} kuni band vaqt yo'q.")


@bot.message_handler(commands=["addbusy"])
def band_vaqt_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    maydonlar = [q.strip() for q in (message.text or "").partition(" ")[2].split("|")]
    if len(maydonlar) != 3 or not maydonlar[1].count("-") == 1:
        bot.reply_to(message, "Format: /addbusy YYYY-MM-DD | HH:MM-HH:MM | Band vaqt nomi")
        return
    vaqtlar = [q.strip() for q in maydonlar[1].split("-", 1)]
    try:
        band = database.add_busy_interval(
            maydonlar[0], vaqtlar[0], vaqtlar[1], maydonlar[2]
        )
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "band_vaqt_qoshish")
        return
    bot.reply_to(
        message,
        f"Band vaqt qo'shildi. ID {band['id']}: {band['busy_date']} "
        f"{band['start_time']}-{band['end_time']} | {band['title']}",
    )


@bot.message_handler(commands=["delbusy"])
def band_vaqt_ochirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    qism = (message.text or "").partition(" ")[2].strip()
    if not qism.isdigit() or int(qism) < 1:
        bot.reply_to(message, "Band vaqt ID raqamini kiriting. Misol: /delbusy 4")
        return
    try:
        band = database.delete_busy_interval(int(qism))
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "band_vaqt_ochirish")
        return
    bot.reply_to(message, "Band vaqt o'chirildi." if band else "Bunday ID li band vaqt topilmadi.")


@bot.message_handler(commands=["today"])
def bugungi_rejani_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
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
    if not akademik_egasiga_ruxsat_bormi(message):
        return

    qism = (message.text or "").partition(" ")[2].strip()
    if not qism:
        bot.reply_to(
            message,
            "O'qish mumkin bo'lgan vaqtni kiriting. Misol: /plan 08:00-18:00 yoki /plan 08:00-18:00 180",
        )
        return
    try:
        available_from, available_until, available_minutes = vaqt_oraligini_ajratish(qism)
    except ValueError as xato:
        bot.reply_to(message, str(xato))
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return

    kutish_xabari = None
    try:
        kutish_xabari = bot.reply_to(message, "⏳ Top-3 reja taklifi tayyorlanmoqda...")
        taklif = reja_taklifini_tuzish(
            available_minutes=available_minutes,
            available_from=available_from,
            available_until=available_until,
        )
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
    umumiy_buyruqlar = [
        BotCommand("start", "Boshlash va buyruqlar guruhlari"),
        BotCommand("help", "Yordam va buyruqlar"),
        BotCommand("tasks", "Vazifalar: ro'yxat va soha filtri"),
        BotCommand("add", "Vazifalar: yangi vazifa"),
        BotCommand("done", "Vazifalar: bajarildi deb belgilash"),
        BotCommand("edit", "Vazifalar: tahrirlash"),
        BotCommand("del", "Vazifalar: o'chirish"),
        BotCommand("progress", "Vazifalar: joriy progress"),
        BotCommand("reminder", "Eslatma: holatni boshqarish"),
        BotCommand("note", "Kun yakuni: qayd yozish"),
        BotCommand("review", "Haftalik tahlil: boshlash"),
        BotCommand("cancel", "Joriy muloqotni bekor qilish"),
    ]
    egaga_xos_buyruqlar = umumiy_buyruqlar + [
        BotCommand("plan", "Jadvalga mos kunlik reja"),
        BotCommand("today", "Tasdiqlangan bugungi rejani ko'rish"),
        BotCommand("schedule", "Universitet jadvali"),
        BotCommand("busy", "Band vaqtlarni ko'rish"),
        BotCommand("addbusy", "Band vaqt qo'shish"),
        BotCommand("delbusy", "Band vaqtni o'chirish"),
        BotCommand("deadlines", "Akademik muddatlar"),
        BotCommand("hemis_sync", "HEMIS JSON faylini import qilish"),
        BotCommand("addclass", "Jadvalga dars qo'shish"),
        BotCommand("editclass", "Jadvaldagi darsni tahrirlash"),
        BotCommand("delclass", "Jadvaldan darsni o'chirish"),
        BotCommand("adddeadline", "Akademik muddat qo'shish"),
        BotCommand("editdeadline", "Akademik muddatni tahrirlash"),
        BotCommand("donedeadline", "Muddatni bajarildi deb belgilash"),
        BotCommand("deldeadline", "Akademik muddatni o'chirish"),
        BotCommand("exam", "Imtihonga tayyorgarlik"),
        BotCommand("addexam", "Tayyorgarlik mavzusi qo'shish"),
        BotCommand("editexam", "Tayyorgarlik mavzusini tahrirlash"),
        BotCommand("doneexam", "Tayyorgarlikni bajarildi deb belgilash"),
        BotCommand("delexam", "Tayyorgarlik mavzusini o'chirish"),
        BotCommand("exams", "Yaqin imtihon va past tayyorgarlik"),
        BotCommand("aitogaragi", "AI to'garagi: mavzu konspekti"),
        BotCommand("labreport", "Amaliy ish hisobotini tayyorlash"),
        BotCommand("labset", "Hisobot qoralama maydonini to'ldirish"),
    ]
    try:
        bot.set_my_commands(umumiy_buyruqlar)
    except Exception as xato:
        logger.warning("Telegram buyruqlar menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)
    try:
        bot.set_my_commands(umumiy_buyruqlar, language_code="uz")
    except Exception as xato:
        logger.warning("O'zbekcha Telegram menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)
    if not ALLOWED_USER_ID.isdigit() or int(ALLOWED_USER_ID) < 1:
        return
    egasi_menyusi = BotCommandScopeChat(chat_id=int(ALLOWED_USER_ID))
    try:
        bot.set_my_commands(egaga_xos_buyruqlar, scope=egasi_menyusi)
    except Exception as xato:
        logger.warning("Ega uchun Telegram menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)
    try:
        bot.set_my_commands(egaga_xos_buyruqlar, scope=egasi_menyusi, language_code="uz")
    except Exception as xato:
        logger.warning("Ega uchun o'zbekcha menyu yangilanmadi: xato_turi=%s", type(xato).__name__)


if __name__ == "__main__":
    try:
        database.initialize_database()
    except database.DatabaseError as xato:
        print(f"Baza tayyorlanmadi: {xato}")
        raise SystemExit(1) from xato
    _buyruqlar_menyusini_yangilash()
    print("LifeOS Telegram yordamchisi ishga tushdi. To'xtatish uchun Ctrl + C bosing.")
    bot.infinity_polling(skip_pending=True)
