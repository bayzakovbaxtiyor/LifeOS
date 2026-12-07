import logging
import os
import re
import threading
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from telebot.apihelper import ApiTelegramException
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database
from ai_planner import AIPlannerError, reja_taklifini_tuzish

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID", "").strip()
BOT_ACCESS_MODE = os.getenv("BOT_ACCESS_MODE", "public").strip().lower()
REMINDER_TIME = os.getenv("REMINDER_TIME", "08:00").strip()
REMINDER_TIMEZONE = os.getenv("TIMEZONE", "Asia/Tashkent").strip()

if not BOT_TOKEN:
    raise ValueError("Xato: .env faylida TELEGRAM_BOT_TOKEN topilmadi!")
if BOT_ACCESS_MODE not in {"public", "owner"}:
    raise ValueError("Xato: BOT_ACCESS_MODE qiymati public yoki owner bo'lishi kerak!")
if BOT_ACCESS_MODE == "owner" and not ALLOWED_USER_ID.isdigit():
    raise ValueError("Xato: .env faylidagi ALLOWED_USER_ID faqat raqamlardan iborat bo'lishi kerak!")

bot = telebot.TeleBot(BOT_TOKEN)
logger = logging.getLogger("lifeos.telegram_bot")
TELEGRAM_XABAR_ENG_KATTA = 3800
PENDING_PLANS = {}
PENDING_PLANS_LOCK = threading.Lock()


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

    matn = (
        f"Salom, {message.from_user.first_name}! LifeOS v1.1 {yordamchi_turi} tayyor.\n"
        f"{umumiy_royxat_eslatmasi}"
        "Mavjud buyruqlar:\n"
        "/tasks — Vazifalar ro'yxati va boshqaruv tugmalari (✅ ✏️ 🗑)\n"
        "/add Soha | Vazifa nomi | Ustuvorlik (1-3) | Muddat (YYYY-MM-DD)\n"
        "   Misol: /add Universitet | Imtihonga tayyorlanish | 1 | 2026-12-15\n"
        "   Ustuvorlik: 1 eng yuqori, 3 pastroq. Muddatni o'tkazib yuborish uchun - yozing.\n"
        "/edit 14 Soha | Yangi nom | Ustuvorlik | Muddat — ID bo'yicha tahrirlash\n"
        "   Faqat nom: /edit 14 Yangi nom. Faqat ustuvorlik: /edit 14 | | 1\n"
        "/del 14 — ID bo'yicha o'chirish\n"
        "/done 14 — ID bo'yicha bajarildi deb belgilash\n"
        "/plan — standart bo'sh vaqt bilan kunlik reja taklifi\n"
        "/plan 180 — bugun 180 daqiqa bo'sh vaqt bilan taklif tuzish\n"
        "Reja Tasdiqlash bosilmaguncha bazaga yozilmaydi.\n"
        "/reminder on — egasining tonggi eslatmasini yoqish\n"
        "/reminder off — egasining tonggi eslatmasini o'chirish"
    )
    bot.reply_to(message, matn)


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

    bot.answer_callback_query(call.id, "Yangi variant tayyorlanmoqda...")
    try:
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
        return

    _reja_taklifini_telegramga_chiqarish(chat_id, kutish_xabari, user_id, yangi_taklif)


@bot.callback_query_handler(func=lambda call: True)
def tugma_bosilganda(call):
    if not ruxsat_bormi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return

    if not isinstance(call.data, str) or "_" not in call.data:
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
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

    kutish_xabari = bot.reply_to(message, "⏳ Top-3 reja taklifi tayyorlanmoqda...")
    try:
        taklif = reja_taklifini_tuzish(available_minutes=available_minutes)
    except (AIPlannerError, ValueError) as xato:
        logger.warning("AI reja taklifi tayyorlanmadi: xato_turi=%s", type(xato).__name__)
        try:
            bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=kutish_xabari.message_id,
                text=str(xato),
            )
        except ApiTelegramException as telegram_xatosi:
            telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "xato_xabarini_chiqarish")
        return

    _reja_taklifini_telegramga_chiqarish(
        message.chat.id,
        kutish_xabari,
        message.from_user.id,
        taklif,
    )


if __name__ == "__main__":
    try:
        database.initialize_database()
    except database.DatabaseError as xato:
        print(f"Baza tayyorlanmadi: {xato}")
        raise SystemExit(1) from xato
    print("LifeOS Telegram yordamchisi ishga tushdi. To'xtatish uchun Ctrl + C bosing.")
    bot.infinity_polling(skip_pending=True)
