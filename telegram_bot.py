import logging
import os
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from telebot.apihelper import ApiTelegramException
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database
from ai_planner import kunlik_reja_tuzish

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID", "").strip()
BOT_ACCESS_MODE = os.getenv("BOT_ACCESS_MODE", "public").strip().lower()

if not BOT_TOKEN:
    raise ValueError("Xato: .env faylida TELEGRAM_BOT_TOKEN topilmadi!")
if BOT_ACCESS_MODE not in {"public", "owner"}:
    raise ValueError("Xato: BOT_ACCESS_MODE qiymati public yoki owner bo'lishi kerak!")
if BOT_ACCESS_MODE == "owner" and not ALLOWED_USER_ID.isdigit():
    raise ValueError("Xato: .env faylidagi ALLOWED_USER_ID faqat raqamlardan iborat bo'lishi kerak!")

bot = telebot.TeleBot(BOT_TOKEN)
logger = logging.getLogger("lifeos.telegram_bot")
TELEGRAM_XABAR_ENG_KATTA = 3800


def baza_xatosini_qayd_et(xato, amal):
    logger.warning("Baza amali bajarilmadi: amal=%s, xato_turi=%s", amal, type(xato).__name__)


def ruxsat_bormi(user_id):
    if BOT_ACCESS_MODE == "public":
        return True
    return str(user_id) == ALLOWED_USER_ID


def ruxsat_yoq(message):
    bot.reply_to(message, "Ruxsat yo'q")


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


def rejani_telegramga_chiqarish(message, kutish_xabari, reja):
    bolaklar = telegram_matnni_bolaklash(reja)
    try:
        bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=kutish_xabari.message_id,
            text=bolaklar[0],
        )
    except ApiTelegramException as xato:
        if "message is not modified" in str(xato).lower():
            return
        telegramdagi_reja_xatosini_qayd_et(xato, "kutish_xabarini_tahrirlash")
        try:
            bot.send_message(
                message.chat.id,
                "Rejani Telegramga yuborib bo'lmadi. Birozdan keyin /plan buyrug'ini qayta yuboring.",
            )
        except ApiTelegramException as yuborish_xatosi:
            telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "xato_xabarini_yuborish")
        return

    for bolak in bolaklar[1:]:
        try:
            bot.send_message(message.chat.id, bolak)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "reja_bolagini_yuborish")
            try:
                bot.send_message(
                    message.chat.id,
                    "Rejaning qolgan qismini yuborib bo'lmadi. Birozdan keyin /plan buyrug'ini qayta yuboring.",
                )
            except ApiTelegramException as yuborish_xatosi:
                telegramdagi_reja_xatosini_qayd_et(yuborish_xatosi, "xato_xabarini_yuborish")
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
        qatorlar.append(f"#{task_id} {holat} [{v['domain']}] {v['title']}")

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
        "/add Soha | Vazifa nomi — Yangi vazifa qo'shish\n"
        "/edit 14 Soha | Yangi nom — ID bo'yicha tahrirlash (yoki /edit 14 Yangi nom)\n"
        "/del 14 — ID bo'yicha o'chirish\n"
        "/done 14 — ID bo'yicha bajarildi deb belgilash\n"
        "/plan — sun'iy intellekt yordamida bugungi reja tuzish"
    )
    bot.reply_to(message, matn)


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
    qism = message.text.replace("/add", "", 1).strip()
    if "|" not in qism:
        bot.reply_to(
            message,
            "Format xato. Quyidagicha yozing:\n/add Soha | Vazifa nomi\nMisol: /add IELTS | Reading test ishlash",
        )
        return

    soha, nom = [x.strip() for x in qism.split("|", 1)]
    if not soha or not nom:
        bot.reply_to(message, "Soha va vazifa nomi bo'sh bo'lmasligi kerak.")
        return

    try:
        database.add_task(nom, soha)
        bot.reply_to(message, f"✅ Saqlandi: [{soha}] {nom}")
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "vazifa_qoshish")
        bot.reply_to(message, str(xato))


@bot.message_handler(commands=["edit"])
def vazifa_tahrirlash_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    qism = message.text.replace("/edit", "", 1).strip()
    bolaklar = qism.split(" ", 1)
    if len(bolaklar) < 2 or not bolaklar[0].isdigit():
        bot.reply_to(
            message,
            "Format xato. Quyidagicha yozing:\n"
            "/edit 14 Savdo | Narx hajmi tahlilini o'rganish\n"
            "yoki sohani o'zgartirmasdan:\n"
            "/edit 14 Volume Profile o'rganish",
        )
        return

    task_id = int(bolaklar[0])
    if task_id < 1:
        bot.reply_to(message, "Vazifa ID raqami 1 yoki undan katta bo'lishi kerak.")
        return
    yangi_qism = bolaklar[1].strip()

    if "|" in yangi_qism:
        yangi_soha, yangi_nom = [x.strip() for x in yangi_qism.split("|", 1)]
    else:
        yangi_soha, yangi_nom = None, yangi_qism

    if not yangi_nom:
        bot.reply_to(message, "Yangi vazifa nomi bo'sh bo'lmasligi kerak.")
        return

    try:
        joriy = database.get_task(task_id)
        if joriy is None:
            bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
            return
        yangilangan = database.update_task(
            task_id, title=yangi_nom, domain=yangi_soha or None
        )
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "vazifani_tahrirlash")
        bot.reply_to(message, str(xato))
        return
    if not yangilangan:
        bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
        return

    bot.reply_to(
        message,
        f"✏️ Tahrirlandi (#{task_id}): [{yangilangan['domain']}] {yangilangan['title']}",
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


@bot.callback_query_handler(func=lambda call: True)
def tugma_bosilganda(call):
    if not ruxsat_bormi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return

    if not isinstance(call.data, str) or "_" not in call.data:
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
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

    if "|" in matn:
        yangi_soha, yangi_nom = [x.strip() for x in matn.split("|", 1)]
    else:
        yangi_soha, yangi_nom = None, matn

    if not yangi_nom:
        bot.reply_to(message, "Vazifa nomi bo'sh bo'lmasligi kerak. Qaytadan urinib ko'ring.")
        return

    try:
        yangilangan = database.update_task(task_id, title=yangi_nom, domain=yangi_soha or None)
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
        f"✅ Tahrirlandi: [{yangilangan['domain']}] {yangilangan['title']}\n\n{royxat_matn}",
        reply_markup=klaviatura,
    )


@bot.message_handler(commands=["plan"])
def ai_reja_tg(message):
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return
    kutish_xabari = bot.reply_to(message, "⏳ LifeOS sun'iy intellekti vazifalarni tahlil qilmoqda...")
    try:
        reja = kunlik_reja_tuzish()
    except Exception as xato:
        logger.warning("AI reja funksiyasi xato berdi: xato_turi=%s", type(xato).__name__)
        reja = "AI rejasini hozir tuzib bo'lmadi. Birozdan keyin /plan buyrug'ini qayta yuboring."
    rejani_telegramga_chiqarish(message, kutish_xabari, reja)


if __name__ == "__main__":
    try:
        database.initialize_database()
    except database.DatabaseError as xato:
        print(f"Baza tayyorlanmadi: {xato}")
        raise SystemExit(1) from xato
    print("LifeOS Telegram yordamchisi ishga tushdi. To'xtatish uchun Ctrl + C bosing.")
    bot.infinity_polling(skip_pending=True)
