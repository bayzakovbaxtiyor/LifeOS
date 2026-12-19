import logging
import json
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
import topic_manager
import ai_brain
import google_docs_notes
import media_ingest
import source_digest
import course_catalog
import trade_analytics
import live_check
import language_learning
import work_travel
import logistics_yhq
import content_queue
import publisher
import dominant_fx
import voice_card
import fiscaluxe_media
import media_calendar
from ai_planner import (
    AIPlannerError,
    ai_togaragi_konspektini_tuzish,
    haftalik_tahlil_tuzish,
    manbali_media_konspekt_tuzish,
    ovozli_qaydni_transkripsiya_qilish,
    reja_vaqtlarini_qayta_hisoblash,
    reja_taklifini_tuzish,
    tekshir_ai_api_kaliti,
)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID", "").strip()
ALLOWED_FORUM_CHAT_ID_TEXT = os.getenv("ALLOWED_FORUM_CHAT_ID", "").strip()
BOT_ACCESS_MODE = os.getenv("BOT_ACCESS_MODE", "public").strip().lower()
REMINDER_TIME = os.getenv("REMINDER_TIME", "08:00").strip()
REMINDER_TIMEZONE = os.getenv("TIMEZONE", "Asia/Tashkent").strip()

if not BOT_TOKEN:
    raise ValueError(".env faylida TELEGRAM_BOT_TOKEN sozlanmagan. Telegram bot tokenini shu faylga kiriting.")
if BOT_ACCESS_MODE not in {"public", "owner"}:
    raise ValueError("Xato: BOT_ACCESS_MODE qiymati public yoki owner bo'lishi kerak!")
if BOT_ACCESS_MODE == "owner" and (not ALLOWED_USER_ID.isdigit() or int(ALLOWED_USER_ID) <= 0):
    raise ValueError("Owner rejimida .env faylidagi ALLOWED_USER_ID musbat raqam bo'lishi kerak.")
if ALLOWED_FORUM_CHAT_ID_TEXT and (
    not re.fullmatch(r"-\d{1,20}", ALLOWED_FORUM_CHAT_ID_TEXT)
    or int(ALLOWED_FORUM_CHAT_ID_TEXT) >= 0
):
    raise ValueError("ALLOWED_FORUM_CHAT_ID manfiy Telegram guruh ID raqami bo'lishi kerak.")
if ALLOWED_FORUM_CHAT_ID_TEXT and (
    not ALLOWED_USER_ID.isdigit() or int(ALLOWED_USER_ID) <= 0
):
    raise ValueError("Forum topiklari uchun .env faylida ALLOWED_USER_ID ham sozlanishi kerak.")
ALLOWED_FORUM_CHAT_ID = int(ALLOWED_FORUM_CHAT_ID_TEXT) if ALLOWED_FORUM_CHAT_ID_TEXT else None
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
PENDING_SOURCE_IMPORTS = set()
PENDING_SOURCE_IMPORTS_LOCK = threading.Lock()
PENDING_LAB_REPORTS = {}
PENDING_LAB_REPORTS_LOCK = threading.Lock()
PENDING_AI_CLUB_NOTES = {}
PENDING_AI_CLUB_NOTES_LOCK = threading.Lock()
PENDING_BRAIN_DRAFTS = {}
PENDING_BRAIN_DRAFTS_LOCK = threading.Lock()
PENDING_VOICE_SAMPLES = {}
PENDING_VOICE_SAMPLES_LOCK = threading.Lock()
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


def shaxsiy_chat_ruxsati_bormi(message):
    """Shaxsiy ma'lumotli buyruqni avval foydalanuvchi, keyin chat turi bo'yicha tekshiradi."""
    if not ruxsat_bormi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Bu shaxsiy ma'lumotli buyruq faqat bot bilan shaxsiy chatda ishlaydi.")
        return False
    return True


def ruxsat_yoq(message):
    bot.reply_to(message, "Ruxsat yo'q")


def eslatma_egasimi(user_id):
    return ALLOWED_USER_ID.isdigit() and str(user_id) == ALLOWED_USER_ID


def kontent_egasiga_ruxsat_bormi(message):
    """Ommaviy nashr navbatini faqat egasining shaxsiy chatida ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if (
        getattr(message.chat, "type", None) != "private"
        or message.chat.id != message.from_user.id
    ):
        bot.reply_to(message, "Kontent navbati faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def _forum_thread_id(message):
    thread_id = getattr(message, "message_thread_id", None)
    if isinstance(thread_id, bool) or not isinstance(thread_id, int) or thread_id < 1:
        return None
    return thread_id


def _forum_xabar_yuborish(message, matn, **kwargs):
    thread_id = _forum_thread_id(message)
    return bot.send_message(
        chat_id=message.chat.id,
        text=matn,
        message_thread_id=thread_id,
        **kwargs,
    )


def _forum_topik_kontekstini_tekshirish(message, topik_boglangan_bolsin=False, javob_berilsin=True):
    """Ega, ruxsatli forum guruhi va zarur bo'lsa faol topik bog'lanishini tekshiradi."""
    if not eslatma_egasimi(message.from_user.id):
        if javob_berilsin:
            ruxsat_yoq(message)
        return None

    chat = getattr(message, "chat", None)
    thread_id = _forum_thread_id(message)
    if (
        chat is None
        or getattr(chat, "type", None) != "supergroup"
        or getattr(chat, "is_forum", False) is not True
        or thread_id is None
    ):
        if javob_berilsin:
            bot.reply_to(message, "Bu amal forum guruhidagi topik ichida bajarilishi kerak.")
        return None

    if ALLOWED_FORUM_CHAT_ID is None:
        if javob_berilsin:
            _forum_xabar_yuborish(
                message,
                "Forum hali sozlanmagan. /forumid bilan guruh ID sini olib, "
                ".env faylidagi ALLOWED_FORUM_CHAT_ID qiymatiga yozing va botni qayta ishga tushiring.",
            )
        return None
    if chat.id != ALLOWED_FORUM_CHAT_ID:
        if javob_berilsin:
            _forum_xabar_yuborish(message, "Bu forum guruhiga LifeOS ruxsat bermagan.")
        return None

    kontekst = {"chat_id": chat.id, "thread_id": thread_id}
    if not topik_boglangan_bolsin:
        return kontekst

    try:
        topik = database.get_telegram_topic(
            chat.id, thread_id, db_path=database.DB_PATH
        )
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "forum_topigini_tekshirish")
        if javob_berilsin:
            _forum_xabar_yuborish(message, "Topik bog'lanishini hozir tekshirib bo'lmadi. Keyinroq urinib ko'ring.")
        return None
    if topik is None:
        if javob_berilsin:
            _forum_xabar_yuborish(message, "Bu topik LifeOS ga bog'lanmagan.")
        return None
    kontekst["topic"] = topik
    return kontekst


def akademik_egasiga_ruxsat_bormi(message):
    """Akademik shaxsiy ma'lumotlarni faqat egasining shaxsiy chatida ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Universitet jadvali va muddatlar faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def _manbalar_egasiga_ruxsat_bormi(message):
    """Manbalar va dayjestni faqat egasining shaxsiy chatida ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", None) != "private":
        bot.reply_to(message, "Manbalar va dayjest faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def savdo_egasiga_ruxsat_bormi(message):
    """Savdo o'quv jurnalini ommaviy sinov rejimida ham faqat egaga ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", None) != "private":
        bot.reply_to(message, "Savdo o'quv jurnali faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def baholash_egasiga_ruxsat_bormi(message):
    """O'quv baholash hisobotini faqat egasining shaxsiy chatida ochadi."""
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if getattr(message.chat, "type", None) != "private":
        bot.reply_to(message, "O'quv baholash faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def _trade_sonini_ajratish(qiymat, nom):
    if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", qiymat.strip()):
        raise ValueError(f"{nom} oddiy son ko'rinishida bo'lishi kerak.")
    return float(qiymat.replace(",", "."))


@bot.message_handler(commands=["trade_log"])
def savdo_mashqini_jurnalga_kiritish(message):
    if not savdo_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(r"^/trade_log(?:@\w+)?\s*", "", message.text or "", count=1).strip()
    maydonlar = [maydon.strip() for maydon in qism.split("|")]
    if len(maydonlar) != 10:
        if len(maydonlar) != 11:
            bot.reply_to(
                message,
                "Kiritish tartibi:\n"
                "/trade_log demo | instrument | sessiya | usul | kirish sababi | "
                "risk foizi | rejalangan foyda-risk nisbati | natija R | intizom ha/yoq | "
                "risk qoidasi ha/yoq/- | xatolar\n"
                "Namuna: /trade_log demo | ES | Nyu-York | Order Flow | "
                "Hajm tasdig'i | 0,5 | 2 | +2 | ha | ha | kech kirish, shoshilish\n"
                "Eski o'nta maydonli shakl ham qabul qilinadi, unda risk qoidasi noma'lum qoladi. "
                "Backtest uchun demo o'rniga backtest yozing; xato bo'lmasa oxirgi maydonga yo'q yozing.",
            )
            return
    try:
        if len(maydonlar) == 10:
            (
                mode, instrument, session, method, reason, risk_text, ratio_text,
                result_text, discipline_text, tags_text,
            ) = maydonlar
            risk_rules_text = None
        else:
            (
                mode, instrument, session, method, reason, risk_text, ratio_text,
                result_text, discipline_text, risk_rules_text, tags_text,
            ) = maydonlar
        discipline_text = discipline_text.casefold()
        if discipline_text not in {"ha", "yoq", "yo'q", "yo‘q"}:
            raise ValueError("Intizom maydoni ha yoki yoq bo'lishi kerak.")
        if risk_rules_text is not None:
            risk_rules_text = risk_rules_text.casefold()
            if risk_rules_text not in {"ha", "yoq", "yo'q", "yo‘q", "-"}:
                raise ValueError("Risk qoidasi maydoni ha, yoq yoki - bo'lishi kerak.")
        if tags_text.casefold() in {"yoq", "yo'q", "yo‘q", "-"}:
            mistake_tags = []
        else:
            mistake_tags = [tag.strip() for tag in tags_text.split(",")]
        row = database.add_trade_journal_entry(
            mode=mode.casefold(),
            instrument=instrument,
            session=session,
            method=method,
            entry_reason=reason,
            planned_risk_pct=_trade_sonini_ajratish(risk_text, "Risk foizi"),
            planned_rr=_trade_sonini_ajratish(ratio_text, "Rejalangan nisbat"),
            result_r=_trade_sonini_ajratish(result_text, "Natija R"),
            discipline=discipline_text == "ha",
            risk_rules_followed=(
                risk_rules_text == "ha"
                if risk_rules_text not in {None, "-"}
                else None
            ),
            mistake_tags=mistake_tags,
            db_path=database.DB_PATH,
        )
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "savdo_mashqini_saqlash")
        bot.reply_to(message, f"Mashq saqlanmadi: {xato}")
        return
    bot.reply_to(
        message,
        f"{row['mode'].capitalize()} o'quv mashqi #{row['id']} jurnalga saqlandi. "
        "Bu qayd real pul bilan savdo amali emas.",
    )


@bot.message_handler(commands=["trade_stats"])
def savdo_jurnali_statistikasini_korsatish(message):
    if not savdo_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(r"^/trade_stats(?:@\w+)?\s*", "", message.text or "", count=1).strip()
    sozlar = qism.casefold().split()
    filtrlar = [soz for soz in sozlar if soz in {"demo", "backtest", "all"}]
    ai_izoh = "izoh" in sozlar
    if len(filtrlar) > 1 or any(soz not in {"demo", "backtest", "all", "izoh"} for soz in sozlar):
        bot.reply_to(message, "Foydalanish: /trade_stats [demo|backtest|all] [izoh]")
        return
    mode = filtrlar[0] if filtrlar else "all"
    try:
        entries = database.get_trade_journal_entries(mode=mode, db_path=database.DB_PATH)
        stats = trade_analytics.hisobla_trade_stats(entries, mode=mode)
        text = trade_analytics.format_trade_stats(stats)
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "savdo_jurnali_statistikasini_olish")
        bot.reply_to(message, f"Statistikani hozir ko'rsatib bo'lmadi: {xato}")
        return

    if ai_izoh and stats["total_entries"]:
        ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
        if not ruxsat:
            bot.reply_to(message, text + f"\n\nAI izohi uchun {kutish_soni} soniya kuting.")
            return
        try:
            from ai_planner import savdo_jurnali_izohini_tuzish

            izoh = savdo_jurnali_izohini_tuzish(stats)
            text += "\n\nAI kuzatuvi: " + izoh["summary"]
            if izoh["mistake_tags"]:
                text += "\nEgasi belgilagan xatolar: " + ", ".join(izoh["mistake_tags"])
        except AIPlannerError as xato:
            text += f"\n\nAI izohi tayyor bo'lmadi: {xato}"
        except Exception as xato:
            logger.warning("Savdo AI izohi ichki xato bilan to'xtadi: xato_turi=%s", type(xato).__name__)
            text += "\n\nAI izohi hozir tayyor bo'lmadi. Keyinroq qayta urinib ko'ring."
        finally:
            ai_sorov_yakunlandi(message.from_user.id)
    bot.reply_to(message, text)


def _live_check_sonini_ajratish(value, title, optional=False, integer=False):
    value = value.strip()
    if optional and value == "-":
        return None
    if integer:
        if not re.fullmatch(r"\d+", value):
            raise ValueError(f"{title} musbat butun son yoki - bo'lishi kerak.")
        return int(value)
    return _trade_sonini_ajratish(value, title)


def _live_check_sozlama_matni(config):
    def value(name):
        return "belgilanmagan" if config.get(name) is None else str(config[name])

    return (
        "Tasdiqlashdan oldin mezonlarni tekshiring. '-' bilan qoldirilgan chegara bajarildi deb hisoblanmaydi.\n\n"
        f"Strategiya hujjati: {value('strategy_document_source')}\n"
        f"Backtest mashqlari eng kami: {value('min_backtest_count')}\n"
        f"Demo davri eng kami, kun: {value('min_demo_period_days')}\n"
        f"Demo foyda omili eng kami: {value('min_demo_profit_factor')}\n"
        f"Risk qoidalariga rioya eng kami, foiz: {value('min_risk_compliance_percent')}\n"
        f"Intizom bahosi eng kami, foiz: {value('min_discipline_percent')}\n"
        f"Kuzatuv oynasi, kun: {value('observation_window_days')}\n\n"
        "Strategiya hujjati manbasi egasining tasdig'iga asoslanadi; fayl mazmuni mustaqil tekshirilmaydi."
    )


@bot.message_handler(commands=["live_check"])
def demo_backtest_oquv_baholash(message):
    if not baholash_egasiga_ruxsat_bormi(message):
        return
    command = re.sub(r"^/live_check(?:@\w+)?\s*", "", message.text or "", count=1).strip()
    parts = [part.strip() for part in command.split("|")]
    if parts[0].casefold() == "sozla":
        if len(parts) != 8:
            bot.reply_to(
                message,
                "Mezonlarni kiritish tartibi:\n"
                "/live_check sozla | strategiya hujjati manbasi | backtest soni eng kami | "
                "demo muddati kun eng kami | demo foyda omili eng kami | "
                "risk qoidasi foizi eng kami | intizom foizi eng kami | kuzatuv oynasi kun\n"
                "Ixtiyoriy mezon uchun '-' yozing. Kuzatuv oynasi ham belgilanmagan bo'lishi mumkin.\n"
                "Namuna: /live_check sozla | data/strategy_notes.docx | 30 | 14 | 1.2 | 95 | 90 | 60\n"
                "Chegaralar qoralama holatida turadi; hisoblashdan oldin tasdiqlash tugmasini bosing.",
            )
            return
        try:
            strategy_source = None if parts[1] == "-" else parts[1]
            config = {
                "strategy_document_source": strategy_source,
                "min_backtest_count": _live_check_sonini_ajratish(
                    parts[2], "Backtest soni", optional=True, integer=True
                ),
                "min_demo_period_days": _live_check_sonini_ajratish(
                    parts[3], "Demo muddati", optional=True, integer=True
                ),
                "min_demo_profit_factor": _live_check_sonini_ajratish(
                    parts[4], "Demo foyda omili", optional=True
                ),
                "min_risk_compliance_percent": _live_check_sonini_ajratish(
                    parts[5], "Risk qoidalariga rioya foizi", optional=True
                ),
                "min_discipline_percent": _live_check_sonini_ajratish(
                    parts[6], "Intizom foizi", optional=True
                ),
                "observation_window_days": _live_check_sonini_ajratish(
                    parts[7], "Kuzatuv oynasi", optional=True, integer=True
                ),
            }
            draft = database.create_live_check_draft(
                config,
                created_by=message.from_user.id,
                db_path=database.DB_PATH,
            )
        except (ValueError, database.DatabaseError) as xato:
            if isinstance(xato, database.DatabaseError):
                baza_xatosini_qayd_et(xato, "live_check_mezon_qoralamasi")
            bot.reply_to(message, f"Mezon qoralamasi yaratilmadi: {xato}")
            return
        keyboard = InlineKeyboardMarkup()
        keyboard.row(
            InlineKeyboardButton(
                "Mezonlarni tasdiqlash", callback_data=f"lc_yes_{draft['draft_id']}"
            ),
            InlineKeyboardButton(
                "Bekor qilish", callback_data=f"lc_no_{draft['draft_id']}"
            ),
        )
        bot.reply_to(message, _live_check_sozlama_matni(config), reply_markup=keyboard)
        return

    if command:
        bot.reply_to(message, "Foydalanish: /live_check yoki /live_check sozla | ...")
        return

    try:
        settings = database.get_live_check_settings("confirmed", db_path=database.DB_PATH)
        config = settings["config"] if settings and isinstance(settings.get("config"), dict) else None
        entries = database.get_trade_journal_entries("all", db_path=database.DB_PATH)
        report = live_check.hisobla_live_check(entries, config=config)
        stored = database.save_live_check_report(
            report,
            config_snapshot=config or live_check.KONFIGSIZ_MEZONLAR.copy(),
            created_by=message.from_user.id,
            settings_id=settings["id"] if settings else None,
            db_path=database.DB_PATH,
        )
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "live_check_hisobotini_saqlash")
        bot.reply_to(message, f"O'quv hisoboti hozir tayyor bo'lmadi: {xato}")
        return
    bot.reply_to(
        message,
        live_check.format_live_check_report(report)
        + f"\n\nHisobot bazaga saqlandi: {stored['report_id'][:8]}.",
    )


@bot.callback_query_handler(
    func=lambda call: bool(re.fullmatch(r"lc_(?:yes|no)_[0-9a-f]{32}", getattr(call, "data", "")))
)
def live_check_mezon_tasdigini_boshqarish(call):
    data = getattr(call, "data", "")
    match = re.fullmatch(r"lc_(yes|no)_([0-9a-f]{32})", data)
    if match is None:
        bot.answer_callback_query(call.id, "Mezon tugmasi noto'g'ri.", show_alert=True)
        return
    callback_message = getattr(call, "message", None)
    callback_chat = getattr(callback_message, "chat", None)
    if not eslatma_egasimi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return
    if (
        callback_message is None
        or getattr(callback_chat, "type", None) != "private"
        or getattr(callback_chat, "id", None) != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    draft_id = match.group(2)
    try:
        if match.group(1) == "yes":
            settings = database.confirm_live_check_draft(
                draft_id, call.from_user.id, db_path=database.DB_PATH
            )
            if settings is None:
                bot.answer_callback_query(call.id, "Qoralama eskirgan yoki bekor qilingan.", show_alert=True)
                return
            text = (
                "O'quv mezonlari tasdiqlandi. /live_check buyrug'i besh mezon bo'yicha "
                "manbali o'quv hisobotini tuzadi; bu real savdoga ruxsat bermaydi."
            )
            callback_text = "Mezonlar tasdiqlandi."
        else:
            settings = database.cancel_live_check_draft(
                draft_id, call.from_user.id, db_path=database.DB_PATH
            )
            if settings is None or settings["status"] != "cancelled":
                bot.answer_callback_query(call.id, "Qoralama bekor qilinmadi.", show_alert=True)
                return
            text = "Mezon qoralamasi bekor qilindi; yangi sozlamalar faollashmadi."
            callback_text = "Mezon qoralamasi bekor qilindi."
        bot.edit_message_text(
            text,
            chat_id=callback_chat.id,
            message_id=callback_message.message_id,
        )
        bot.answer_callback_query(call.id, callback_text)
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "live_check_mezon_tasdig_i")
        bot.answer_callback_query(call.id, "Mezon qarorini hozir saqlab bo'lmadi.", show_alert=True)


def _til_buyruq_yordami():
    return (
        "Til modulidan foydalanish:\n"
        "/lang en, /lang de yoki /lang ru — shu til hisoboti\n"
        "/lang mashq de | gapirish | 25 | Perfekt mavzusi — mashg'ulot qaydi\n"
        "/lang kartalar en | maqola sarlavhasi | https://manba | ruxsat asosi | "
        "word=ma'no;word=ma'no;word=ma'no;word=ma'no;word=ma'no\n"
        "/lang ielts_ai | yozish | 6,5 | baho bergan AI yoki qayd manbasi\n"
        "/lang ielts_rasmiy | YYYY-MM-DD | umumiy | tinglash | oqish | yozish | gapirish | natija manbasi\n"
        "Maqola havolasi avtomatik ochilmaydi; egasi ruxsat asosini qayd etadi."
    )


def _til_bahosini_ajratish(value):
    return language_learning.bahoni_ajratish(value)


@bot.message_handler(commands=["lang"])
def til_modulini_boshqarish(message):
    if not baholash_egasiga_ruxsat_bormi(message):
        return
    command = re.sub(r"^/lang(?:@\w+)?\s*", "", message.text or "", count=1).strip()
    if not command:
        bot.reply_to(message, _til_buyruq_yordami())
        return

    parts = [part.strip() for part in command.split("|")]
    head = parts[0].split()
    try:
        if len(head) == 1 and head[0].lower() in language_learning.TIL_NOMLARI:
            language = head[0].lower()
            entries = database.get_language_tracker_entries(
                language, limit=30, db_path=database.DB_PATH
            )
            cards = database.get_vocab_cards(language, limit=50, db_path=database.DB_PATH)
            bot.reply_to(
                message,
                language_learning.til_hisobotini_formatlash(language, entries, cards),
            )
            return

        if head and head[0].lower() == "mashq":
            if len(head) != 2 or len(parts) != 4:
                bot.reply_to(message, _til_buyruq_yordami())
                return
            language = head[1].lower()
            skill = language_learning.konikmani_ajratish(parts[1])
            if not re.fullmatch(r"\d+", parts[2]):
                raise ValueError("Mashq davomiyligini butun daqiqada kiriting.")
            details = None if parts[3] == "-" else parts[3]
            entry = database.record_language_practice(
                language=language,
                skill=skill,
                duration_minutes=int(parts[2]),
                details=details,
                db_path=database.DB_PATH,
            )
            bot.reply_to(
                message,
                f"{language_learning.TIL_NOMLARI[language]} mashqi saqlandi. "
                f"Qayd: #{entry['id']}; sana: {entry['practice_date']}; "
                f"ko'nikma: {language_learning.KONIKMA_NOMLARI[skill]}; "
                f"davomiylik: {entry['duration_minutes']} daqiqa.",
            )
            return

        if head and head[0].lower() == "kartalar":
            if len(head) != 2 or len(parts) != 5:
                bot.reply_to(message, _til_buyruq_yordami())
                return
            language = head[1].lower()
            cards = language_learning.lugat_kartalarini_ajratish(parts[4])
            result = database.add_vocab_cards_from_article(
                language=language,
                source_title=parts[1],
                source_url=parts[2],
                permission_evidence=parts[3],
                cards=cards,
                db_path=database.DB_PATH,
            )
            lines = [
                f"{language_learning.TIL_NOMLARI[language]} uchun maqola kartalari saqlandi.",
                f"Yangi: {result['inserted_count']}; avval bor: {result['existing_count']}; jami: {len(result['cards'])} ta.",
            ]
            lines.extend(
                f"#{card['id']} {card['word']} — {card['meaning']} | takrorlash: {card['next_review_date']}"
                for card in result["cards"]
            )
            bot.reply_to(message, "\n".join(lines))
            return

        if head and head[0].lower() == "ielts_ai":
            if len(parts) not in {4, 5}:
                bot.reply_to(message, _til_buyruq_yordami())
                return
            skill = language_learning.konikmani_ajratish(parts[1])
            score = _til_bahosini_ajratish(parts[2])
            details = parts[4] if len(parts) == 5 and parts[4] != "-" else None
            entry = database.record_ielts_ai_practice(
                skill=skill,
                score=score,
                source_note=parts[3],
                details=details,
                db_path=database.DB_PATH,
            )
            bot.reply_to(
                message,
                f"AI mashq bahosi alohida saqlandi: #{entry['id']}, "
                f"{language_learning.KONIKMA_NOMLARI[skill]}, {str(entry['score']).replace('.', ',')} band. "
                "Bu rasmiy IELTS natijasiga qo'shilmaydi.",
            )
            return

        if head and head[0].lower() == "ielts_rasmiy":
            if len(parts) != 8:
                bot.reply_to(message, _til_buyruq_yordami())
                return
            entry = database.record_official_ielts_result(
                exam_date=parts[1],
                overall=_til_bahosini_ajratish(parts[2]),
                listening=_til_bahosini_ajratish(parts[3]),
                reading=_til_bahosini_ajratish(parts[4]),
                writing=_til_bahosini_ajratish(parts[5]),
                speaking=_til_bahosini_ajratish(parts[6]),
                source_note=parts[7],
                db_path=database.DB_PATH,
            )
            bot.reply_to(
                message,
                f"Rasmiy IELTS natijasi alohida qayd etildi: #{entry['id']}, "
                f"umumiy {str(entry['score']).replace('.', ',')} band. "
                "AI mashq baholaridan alohida saqlanadi.",
            )
            return

        bot.reply_to(message, _til_buyruq_yordami())
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "til_moduli")
            bot.reply_to(message, "Til qaydini bazaga saqlab bo'lmadi. Keyinroq qayta urinib ko'ring.")
        else:
            bot.reply_to(message, f"Kiritma qabul qilinmadi: {xato}")


def _wat_bosqichini_ajratish(value):
    aliases = {
        "imkoniyat": "eligibility_check",
        "imkoniyatni tekshirish": "eligibility_check",
        "imkoniyatni_tekshirish": "eligibility_check",
        "ish beruvchidan javob": "employer_response",
        "ish_beruvchidan_javob": "employer_response",
        "ish beruvchi": "employer_response",
        "hujjatlar": "documents",
    }
    stage = aliases.get(value.strip().casefold())
    if stage is None:
        raise ValueError("Bosqich imkoniyat, ish beruvchidan javob yoki hujjatlar bo'lishi kerak.")
    return stage


def _wat_optional_field(value):
    return None if value == "-" else value


def _wat_id_ajratish(value):
    if not re.fullmatch(r"\d+", value.strip()):
        raise ValueError("Bosqich ID raqami musbat butun son bo'lishi kerak.")
    return int(value.strip())


def _logistics_id_ajratish(value):
    if not re.fullmatch(r"\d+", value.strip()) or int(value.strip()) < 1:
        raise ValueError("ID raqami musbat butun son bo'lishi kerak.")
    return int(value.strip())


@bot.message_handler(commands=["logistics"])
def logistika_modullarini_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    try:
        modules = database.get_logistics_modules(db_path=database.DB_PATH)
        progress = database.get_logistics_progress(db_path=database.DB_PATH)
        bot.reply_to(message, logistics_yhq.logistika_hisobotini_formatlash(modules, progress))
    except database.DatabaseError as xato:
        _akademik_xatoni_yuborish(message, xato, "logistika_modullarini_olish")


@bot.message_handler(commands=["logistics_add"])
def logistika_modulini_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    fields = [part.strip() for part in (message.text or "").partition(" ")[2].split("|")]
    if len(fields) != 3:
        bot.reply_to(
            message,
            "Format: /logistics_add Modul nomi | YYYY-MM-DD | kurs manbasi yoki SRC-13; "
            "manba noma'lum bo'lsa - yozing.",
        )
        return
    source_note = "Manba ko'rsatilmagan" if fields[2] == "-" else fields[2]
    try:
        module = database.add_logistics_module(
            fields[0], fields[1], source_note, message.from_user.id,
            db_path=database.DB_PATH,
        )
        progress = database.get_logistics_progress(db_path=database.DB_PATH)
        status = "Modul avval kiritilgan." if module["already_exists"] else "Modul saqlandi."
        bot.reply_to(
            message,
            f"{status}\n#{module['id']} {module['module_name']} | tugash sanasi: "
            f"{module['target_end_date']}\nProgress: {progress['done']}/{progress['total']}.",
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "logistika_modulini_qoshish")


@bot.message_handler(commands=["logistics_done"])
def logistika_modulini_tugatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    try:
        module = database.complete_logistics_module(
            _logistics_id_ajratish((message.text or "").partition(" ")[2]),
            message.from_user.id,
            db_path=database.DB_PATH,
        )
        if module is None:
            bot.reply_to(message, "Bu ID bilan logistika moduli topilmadi.")
            return
        progress = database.get_logistics_progress(db_path=database.DB_PATH)
        bot.reply_to(
            message,
            f"#{module['id']} {module['module_name']} tugallandi. "
            f"Progress: {progress['done']}/{progress['total']}.",
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "logistika_modulini_tugatish")


@bot.message_handler(commands=["logistics_terms"])
def logistika_terminlarini_boglash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    fields = [part.strip() for part in (message.text or "").partition(" ")[2].split("|")]
    if len(fields) != 3:
        bot.reply_to(
            message,
            "Format: /logistics_terms Modul_ID | en yoki de | karta_ID,karta_ID\n"
            "Avval /lang kartalar orqali W08-L03 lug'at kartalarini kiriting.",
        )
        return
    try:
        ids = [int(value.strip()) for value in fields[2].split(",")]
        cards = database.link_logistics_vocab_cards(
            _logistics_id_ajratish(fields[0]), ids, fields[1].lower(),
            message.from_user.id, db_path=database.DB_PATH,
        )
        if cards is None:
            bot.reply_to(message, "Bu ID bilan logistika moduli topilmadi.")
            return
        bot.reply_to(
            message,
            f"{len(cards)} ta mavjud lug'at kartasi logistika moduliga bog'landi.\n"
            + "\n".join(
                f"#{card['id']} {card['word']} — {card['meaning']} ({card['language']})"
                for card in cards
            ),
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "logistika_terminlarini_boglash")


def _yhq_savol_tugmalari(attempt_id, question):
    markup = InlineKeyboardMarkup(row_width=3)
    sequence_no = question["sequence_no"]
    for choice in ("A", "B", "C"):
        markup.add(
            InlineKeyboardButton(
                choice,
                callback_data=f"yhq_ans_{attempt_id}_{sequence_no}_{choice}",
            )
        )
    return markup


def _yhq_savolni_yuborish(chat_id, state):
    question = state["current_question"]
    if question is None:
        bot.send_message(chat_id, logistics_yhq.yhq_natijasini_formatlash(state["attempt"]))
        return
    text, _ = logistics_yhq.yhq_savolini_formatlash(
        question, question["sequence_no"], state["attempt"]["question_count"]
    )
    bot.send_message(
        chat_id,
        text,
        reply_markup=_yhq_savol_tugmalari(state["attempt"]["id"], question),
    )


@bot.message_handler(commands=["yhq_quiz"])
def yhq_sinovini_boshlash(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    argument = (message.text or "").partition(" ")[2].strip()
    if argument:
        if not re.fullmatch(r"\d+", argument) or not 1 <= int(argument) <= 10:
            bot.reply_to(message, "Savollar soni 1 dan 10 gacha bo'lishi kerak. Namuna: /yhq_quiz 10")
            return
        count = int(argument)
    else:
        count = 10
    try:
        state = database.start_yhq_quiz(
            message.from_user.id, count, db_path=database.DB_PATH
        )
        if state["answered_count"] == 0:
            bot.send_message(
                message.chat.id,
                "YHQ sinovi boshlandi. Tekshirilgan manba: Vazirlar Mahkamasining "
                "172-son qarori; tekshiruv sanasi 2026-12-14. Savollar ko'pi bilan 10 ta.\n"
                f"Manba: {logistics_yhq.YHQ_MANBA_URLI}",
            )
        _yhq_savolni_yuborish(message.chat.id, state)
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "yhq_sinovini_boshlash")


def _yhq_javob_tugmasi_bosilganda(call):
    if (
        call.message is None
        or getattr(call.message.chat, "type", None) != "private"
        or call.message.chat.id != call.from_user.id
        or not eslatma_egasimi(call.from_user.id)
    ):
        bot.answer_callback_query(call.id, "Bu sinov faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    match = re.fullmatch(r"yhq_ans_(\d+)_(\d+)_([ABC])", call.data or "")
    if match is None:
        bot.answer_callback_query(call.id, "Savol tugmasi noto'g'ri.", show_alert=True)
        return
    attempt_id, sequence_no, choice = int(match.group(1)), int(match.group(2)), match.group(3)
    try:
        result = database.submit_yhq_answer(
            attempt_id, sequence_no, choice, call.from_user.id,
            db_path=database.DB_PATH,
        )
        if result is None:
            bot.answer_callback_query(call.id, "Sinov topilmadi yoki sizga tegishli emas.", show_alert=True)
            return
        if result["already_answered"]:
            bot.answer_callback_query(call.id, "Bu savol javobi avval qayd etilgan.")
            return
        bot.answer_callback_query(call.id, "Javob qayd etildi.")
        bot.send_message(
            call.message.chat.id,
            logistics_yhq.yhq_javobini_formatlash(result["answer"]),
        )
        if result["state"]["current_question"] is not None:
            _yhq_savolni_yuborish(call.message.chat.id, result["state"])
        else:
            bot.send_message(
                call.message.chat.id,
                logistics_yhq.yhq_natijasini_formatlash(result["attempt"]),
            )
    except (ValueError, database.DatabaseError) as xato:
        bot.answer_callback_query(call.id, "Javobni saqlab bo'lmadi. Keyinroq qayta urinib ko'ring.", show_alert=True)
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "yhq_sinov_javobi")


@bot.message_handler(commands=["wat"])
def work_and_travel_2027_ni_korsatish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    if (message.text or "").partition(" ")[2].strip():
        bot.reply_to(message, "Foydalanish: /wat")
        return
    try:
        milestone = database.get_next_program_milestone(
            country_code=work_travel.COUNTRY_CODE,
            program_year=work_travel.PROGRAM_YEAR,
            program_name=work_travel.PROGRAM_NAME,
            db_path=database.DB_PATH,
        )
        bot.reply_to(message, work_travel.keyingi_bosqichni_formatlash(milestone))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "wat_bosqichini_olish")


@bot.message_handler(commands=["wat_add"])
def work_and_travel_bosqichini_qoshish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    fields = [part.strip() for part in (message.text or "").partition(" ")[2].split("|")]
    if len(fields) != 9:
        bot.reply_to(
            message,
            "Format: /wat_add bosqich | talab | rasmiy manba nomi/- | HTTPS havola/- | "
            "tekshiruv sanasi/- | muddat/- | keyingi amal | Visalab izohi/- | Visalab havolasi/-",
        )
        return
    try:
        milestone = database.add_program_milestone(
            country_code=work_travel.COUNTRY_CODE,
            program_name=work_travel.PROGRAM_NAME,
            program_year=work_travel.PROGRAM_YEAR,
            stage=_wat_bosqichini_ajratish(fields[0]),
            requirement=fields[1],
            official_source_title=_wat_optional_field(fields[2]),
            official_source_url=_wat_optional_field(fields[3]),
            source_checked_on=_wat_optional_field(fields[4]),
            deadline=_wat_optional_field(fields[5]),
            next_action=fields[6],
            visalab_note=_wat_optional_field(fields[7]),
            visalab_source_url=_wat_optional_field(fields[8]),
            created_by=message.from_user.id,
            db_path=database.DB_PATH,
        )
        added = "Bu band avval saqlangan." if milestone["already_exists"] else "Bosqich qo'shildi."
        next_item = database.get_next_program_milestone(
            country_code=work_travel.COUNTRY_CODE,
            program_year=work_travel.PROGRAM_YEAR,
            program_name=work_travel.PROGRAM_NAME,
            db_path=database.DB_PATH,
        )
        bot.reply_to(message, added + "\n\n" + work_travel.keyingi_bosqichni_formatlash(next_item))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "wat_bosqichini_qoshish")


@bot.message_handler(commands=["wat_tekshir"])
def work_and_travel_manbasini_tekshirish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    fields = [part.strip() for part in (message.text or "").partition(" ")[2].split("|")]
    if len(fields) != 4:
        bot.reply_to(message, "Format: /wat_tekshir ID | rasmiy manba nomi | HTTPS havola | YYYY-MM-DD")
        return
    try:
        milestone = database.verify_program_milestone_source(
            _wat_id_ajratish(fields[0]), fields[1], fields[2], fields[3],
            message.from_user.id, db_path=database.DB_PATH,
        )
        if milestone is None:
            bot.reply_to(message, "Bu ID bilan dastur bosqichi topilmadi.")
            return
        next_item = database.get_next_program_milestone(
            country_code=work_travel.COUNTRY_CODE,
            program_year=work_travel.PROGRAM_YEAR,
            program_name=work_travel.PROGRAM_NAME,
            db_path=database.DB_PATH,
        )
        bot.reply_to(
            message,
            "Manba egasi tomonidan tekshirilgan deb qayd etildi. Bot sahifa mazmunini mustaqil tekshirmadi.\n\n"
            + work_travel.keyingi_bosqichni_formatlash(next_item),
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "wat_manbasini_tekshirish")


@bot.message_handler(commands=["wat_yop"])
def work_and_travel_bosqichini_yopish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    try:
        milestone = database.complete_program_milestone(
            _wat_id_ajratish((message.text or "").partition(" ")[2]),
            message.from_user.id,
            db_path=database.DB_PATH,
        )
        if milestone is None:
            bot.reply_to(message, "Bu ID bilan dastur bosqichi topilmadi.")
            return
        next_item = database.get_next_program_milestone(
            country_code=work_travel.COUNTRY_CODE,
            program_year=work_travel.PROGRAM_YEAR,
            program_name=work_travel.PROGRAM_NAME,
            db_path=database.DB_PATH,
        )
        bot.reply_to(message, work_travel.bosqichni_baholashdan_keyingi_javob(milestone, next_item))
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "wat_bosqichini_yopish")


@bot.message_handler(commands=["wat_xat"])
def work_and_travel_xat_qoralamasini_boshqarish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        bot.reply_to(message, "Foydalanish: /wat_xat ID yoki /wat_xat ID | qabul qiluvchi | mavzu | xat matni")
        return
    try:
        if "|" not in text:
            milestone_id = _wat_id_ajratish(text)
            drafts = database.get_wat_employer_letter_drafts(
                milestone_id, limit=1, db_path=database.DB_PATH
            )
            if not drafts:
                bot.reply_to(message, "Bu bosqich uchun saqlangan xat qoralamasi yo'q.")
                return
            draft = drafts[0]
        else:
            fields = [part.strip() for part in text.split("|", 3)]
            if len(fields) != 4:
                bot.reply_to(message, "Format: /wat_xat ID | qabul qiluvchi | mavzu | xat matni")
                return
            draft = database.save_wat_employer_letter_draft(
                _wat_id_ajratish(fields[0]), fields[1], fields[2], fields[3],
                message.from_user.id, db_path=database.DB_PATH,
            )
            if draft is None:
                bot.reply_to(message, "Bu ID bilan dastur bosqichi topilmadi.")
                return
        bot.reply_to(
            message,
            f"Xat qoralamasi #{draft['id']} saqlandi. Holat: qoralama.\n"
            f"Qabul qiluvchi: {draft['recipient']}\nMavzu: {draft['subject']}\n\n"
            f"{draft['body']}\n\nBot xatni yubormaydi. Matnni ko'rib, o'zingiz yuboring.",
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "wat_xat_qoralamasi")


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
    if getattr(message.chat, "type", "private") != "private":
        bot.reply_to(message, "Telegram shaxsiy ID raqami faqat shaxsiy chatda ko'rsatiladi.")
        return
    if ALLOWED_USER_ID and not shaxsiy_chat_ruxsati_bormi(message):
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


def _kunlik_qayd_matnini_tuzish(matn, note_date, wellness=None):
    maydonlar = _qayd_maydonlarini_ajratish(matn)
    vazifalar = database.get_tasks()
    bajarilmaganlar = [vazifa for vazifa in vazifalar if vazifa["status"] == "pending"]
    bajarilmagan_by_id = {vazifa["id"]: vazifa for vazifa in bajarilmaganlar}
    sabablar = _vazifa_sabablarini_ajratish(maydonlar["bajarilmaganlar"], bajarilmagan_by_id)
    progress = database.get_task_progress()
    reja = database.get_daily_plan(note_date)
    if wellness is None:
        wellness = database.get_wellness_log(note_date)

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
            "",
            "Jismoniy tiklanish qaydi:",
        ]
    )
    if wellness:
        qatorlar.extend(
            [
                f"Sport: {wellness['sport_minutes']} daqiqa.",
                f"Foydalanuvchi kiritgan charchoq: {wellness['fatigue_rating']}/5.",
                "Ekran vaqti: " + (
                    f"{wellness['screen_minutes']} daqiqa."
                    if wellness["screen_minutes"] is not None
                    else "kiritilmagan."
                ),
            ]
        )
    else:
        qatorlar.extend(
            [
                "Sport: kiritilmagan.",
                "Charchoq bahosi: kiritilmagan.",
                "Ekran vaqti: kiritilmagan.",
            ]
        )
    return "\n".join(qatorlar)


def _sayr_taklifi_klaviaturasi(note_date):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("Sayrni rejaga qo'shish", callback_data=f"wl_yes_{note_date}"),
        InlineKeyboardButton("Yo'q, rahmat", callback_data=f"wl_no_{note_date}"),
    )
    return markup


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
        wellness = database.get_wellness_log(note_date)
        saqlanadigan_matn = _kunlik_qayd_matnini_tuzish(qayd_matni, note_date, wellness)
        database.save_daily_note(saqlanadigan_matn, note_date=note_date)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kun_yakuni_qaydini_saqlash")
        bot.reply_to(message, f"Qayd saqlanmadi: {xato}\nQayta boshlash uchun /note yuboring.")
        return

    success_text = (
        f"Kun yakuni qaydi {note_date} sanasi uchun saqlandi. "
        "Shu sana uchun qayta yuborilsa, oldingi qayd yangilanadi."
    )
    if wellness and wellness["fatigue_rating"] >= 4 and wellness["walk_suggestion_status"] == "none":
        bot.reply_to(
            message,
            success_text + "\nCharchoq bahosi yuqori deb kiritilgan. Qisqa kechki sayrni "
            "ixtiyoriy vazifa sifatida qo'shishni xohlaysizmi?",
            reply_markup=_sayr_taklifi_klaviaturasi(note_date),
        )
        return
    bot.reply_to(message, success_text)


def sayr_taklifi_tugmasi_bosilganda(call):
    if (
        call.message is None
        or getattr(call.message.chat, "type", None) != "private"
        or call.message.chat.id != call.from_user.id
        or not eslatma_egasimi(call.from_user.id)
    ):
        bot.answer_callback_query(call.id, "Bu tugma faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    match = re.fullmatch(r"wl_(yes|no)_(\d{4}-\d{2}-\d{2})", call.data or "")
    if match is None:
        bot.answer_callback_query(call.id, "Sayr tugmasi noto'g'ri.", show_alert=True)
        return
    decision = "accepted" if match.group(1) == "yes" else "rejected"
    try:
        result = database.respond_to_walk_suggestion(
            match.group(2), decision, call.from_user.id, db_path=database.DB_PATH
        )
        if result is None:
            bot.answer_callback_query(call.id, "Salomatlik qaydi topilmadi.", show_alert=True)
            return
        if result["already_decided"]:
            bot.answer_callback_query(call.id, "Bu sayr taklifiga javob avval qayd etilgan.")
            return
        bot.answer_callback_query(call.id, "Qaroringiz qayd etildi.")
        if decision == "accepted":
            bot.send_message(
                call.message.chat.id,
                f"Kechki sayr vazifaga qo'shildi: #{result['walk_task_id']}. "
                "Kun yakuni qaydi o'zgarishsiz saqlangan.",
            )
        else:
            bot.send_message(
                call.message.chat.id,
                "Sayr taklifi rad etildi. Kun yakuni qaydi saqlanganicha qoladi.",
            )
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "sayr_taklifiga_javob")
        bot.answer_callback_query(call.id, str(xato), show_alert=True)


def _kontent_tasdiq_klaviaturasi(item):
    if item["status"] != "pending_approval" or not item.get("confirmation_token"):
        return None
    nashr_tasdig_i = item.get("source_type") in {"daily_report", "weekly_review"} or (
        item.get("brand") == "Dominant FX"
        and item.get("channel_type") in {"open", "vip"}
    ) or (
        item.get("brand") == "Bayzak0f" and item.get("platform") == "internal"
    ) or (
        item.get("brand") == "Fiscaluxe"
        and item.get("platform") in {"telegram", "instagram", "youtube"}
    )
    if nashr_tasdig_i:
        markup = InlineKeyboardMarkup(row_width=3)
        markup.add(
            InlineKeyboardButton(
                "Tahrirlash",
                callback_data=(
                    f"cq:e:{item['id']}:{item['version']}:{item['confirmation_token']}"
                ),
            ),
            InlineKeyboardButton(
                "Tasdiqlash",
                callback_data=(
                    f"cq:a:{item['id']}:{item['version']}:{item['confirmation_token']}"
                ),
            ),
            InlineKeyboardButton(
                "Bekor qilish",
                callback_data=(
                    f"cq:c:{item['id']}:{item['version']}:{item['confirmation_token']}"
                ),
            ),
        )
        return markup
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("Tasdiqlash", callback_data=(
            f"cq:a:{item['id']}:{item['version']}:{item['confirmation_token']}"
        )),
        InlineKeyboardButton("Rad etish", callback_data=(
            f"cq:r:{item['id']}:{item['version']}:{item['confirmation_token']}"
        )),
    )
    return markup


def _kontent_qoralamasini_javob_qilish(message, item, izoh=None):
    matn = content_queue.tasdiq_matnini_korsatish(item)
    if izoh:
        matn = f"{matn}\n\n{izoh}"
    bot.reply_to(message, matn, reply_markup=_kontent_tasdiq_klaviaturasi(item))


@bot.message_handler(commands=["dfx_demo"])
def dominant_fx_demo_qoralamasini_yaratish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    matn = re.sub(
        r"^/dfx_demo(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [qism.strip() for qism in matn.split("|", 8)]
    if len(maydonlar) != 9:
        bot.reply_to(
            message,
            "Kiritish tartibi:\n"
            "/dfx_demo ochiq yoki vip | bozor vositasi | tahlil turi | "
            "YYYY-MM-DDTHH:MM:SS+05:00 | manba | muallif kuzatuvi | "
            "o'quv izohi | kirish narxi yoki - | yo'nalish yoki -\n"
            "Misol: /dfx_demo vip | EURUSD | hajm tahlili | "
            "2026-12-16T18:30:00+05:00 | demo grafik | "
            "Hajm oshganini kuzatdim | Hajm va narxni solishtirishni o'rgandim | - | -",
        )
        return
    kanal_turi = maydonlar[0].casefold()
    if kanal_turi in {"ochiq", "open"}:
        kanal_turi = "open"
    elif kanal_turi in {"vip", "yopiq"}:
        kanal_turi = "vip"
    else:
        bot.reply_to(message, "Kanal turi ochiq yoki vip bo'lishi kerak.")
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return
    try:
        item = dominant_fx.demo_qoralama_yaratish(
            egasi_id=message.from_user.id,
            kanal_turi=kanal_turi,
            instrument=maydonlar[1],
            tahlil_turi=maydonlar[2],
            qayd_vaqti=maydonlar[3],
            manba=maydonlar[4],
            muallif_kuzatuvi=maydonlar[5],
            oqish_izohi=maydonlar[6],
            kirish_narxi=maydonlar[7],
            yonalish=maydonlar[8],
            db_path=database.DB_PATH,
        )
    except (dominant_fx.DominantFXError, publisher.PublisherError, ValueError) as xato:
        bot.reply_to(message, f"Dominant FX qoralamasi tayyorlanmadi: {xato}")
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "dominant_fx_demo_qoralamasi")
        bot.reply_to(message, "Dominant FX qoralamasi hozir saqlanmadi. Keyinroq qayta urinib ko'ring.")
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    holat = (
        "Matnni ko'rib chiqing. Tasdiqlash tugmasi faqat ko'rsatilgan test kanaliga yuboradi."
        if item["status"] == "pending_approval"
        else f"Bu demo qoralama oldin yaratilgan. Joriy holati: {content_queue.HOLAT_NOMLARI.get(item['status'], item['status'])}."
    )
    _kontent_qoralamasini_javob_qilish(message, item, holat)


@bot.message_handler(commands=["vip_add"])
def vip_obunachisini_qoshish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    matn = re.sub(
        r"^/vip_add(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [qism.strip() for qism in matn.split("|", 1)]
    if len(maydonlar) != 2:
        bot.reply_to(message, "Kiritish tartibi: /vip_add obunachi belgisi | YYYY-MM-DD")
        return
    try:
        if maydonlar[1] < datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat():
            raise ValueError("Obuna tugash sanasi bugundan oldin bo'lmasligi kerak.")
        row = database.add_vip_subscriber(
            message.from_user.id, maydonlar[0], maydonlar[1], db_path=database.DB_PATH
        )
    except ValueError as xato:
        bot.reply_to(message, f"VIP obuna qayd qilinmadi: {xato}")
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vip_obunachisini_qoshish")
        bot.reply_to(message, "VIP obuna hozir qayd qilinmadi. Keyinroq qayta urinib ko'ring.")
        return
    bot.reply_to(message, f"VIP obuna qayd qilindi: ID {row['id']} | tugash sanasi {row['expires_on']}.")


@bot.message_handler(commands=["vip_list"])
def vip_obunalarini_korsatish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    bugun = datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    try:
        rows = database.get_vip_subscribers(
            message.from_user.id, as_of=bugun, db_path=database.DB_PATH
        )
        days = int(os.getenv("VIP_EXPIRY_WARNING_DAYS", "7").strip())
        if not 0 <= days <= 90:
            raise ValueError("VIP_EXPIRY_WARNING_DAYS 0 dan 90 gacha bo'lishi kerak.")
        expiring = {
            row["id"] for row in database.get_expiring_vip_subscribers(
                message.from_user.id, as_of=bugun, days=days, db_path=database.DB_PATH
            )
        }
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vip_obunalarini_olish")
        bot.reply_to(message, f"VIP obunalarini hozir olib bo'lmadi: {xato}")
        return
    if not rows:
        bot.reply_to(message, "VIP obunalar ro'yxati bo'sh. Qo'shish: /vip_add belgi | YYYY-MM-DD")
        return
    holatlar = {
        "active": "faol", "paused": "vaqtincha to'xtatilgan",
        "cancelled": "bekor qilingan", "expired": "muddati o'tgan",
    }
    qatorlar = ["VIP obunalar (faqat egaga ko'rinadi):"]
    for row in rows:
        ogohlantirish = " | muddati yaqin" if row["id"] in expiring else ""
        qatorlar.append(
            f"ID {row['id']} | {row['subscriber_label']} | {row['expires_on']} | "
            f"{holatlar[row['status']]}{ogohlantirish}"
        )
    qatorlar.append("Yangilash: /vip_update ID | YYYY-MM-DD | faol/to'xtat/bekor")
    for tartib, bolak in enumerate(telegram_matnni_bolaklash("\n".join(qatorlar))):
        qism = bolak if tartib == 0 else f"VIP obunalar (davomi):\n{bolak}"
        bot.reply_to(message, qism)


@bot.message_handler(commands=["vip_update"])
def vip_obunasini_yangilash(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    matn = re.sub(
        r"^/vip_update(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [qism.strip() for qism in matn.split("|", 2)]
    if len(maydonlar) != 3 or not maydonlar[0].isdigit():
        bot.reply_to(message, "Kiritish tartibi: /vip_update ID | YYYY-MM-DD | faol/to'xtat/bekor")
        return
    holat = {
        "faol": "active",
        "to'xtat": "paused",
        "bekor": "cancelled",
    }.get(maydonlar[2].casefold())
    if holat is None:
        bot.reply_to(message, "Obuna holati faol, to'xtat yoki bekor bo'lishi kerak.")
        return
    try:
        if holat == "active" and maydonlar[1] < datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat():
            raise ValueError("Muddati o'tgan yozuvni faol qilishdan oldin yangi tugash sanasini kiriting.")
        row = database.update_vip_subscriber(
            int(maydonlar[0]), message.from_user.id,
            expires_on=maydonlar[1], status=holat, db_path=database.DB_PATH,
        )
    except ValueError as xato:
        bot.reply_to(message, f"VIP obuna yangilanmadi: {xato}")
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vip_obunasini_yangilash")
        bot.reply_to(message, "VIP obuna hozir yangilanmadi. Keyinroq qayta urinib ko'ring.")
        return
    if row is None:
        bot.reply_to(message, "Bu ID bo'yicha egaga tegishli VIP obuna topilmadi.")
        return
    holat_nomi = {
        "active": "faol",
        "paused": "to'xtatilgan",
        "cancelled": "bekor qilingan",
        "expired": "muddati o'tgan",
    }
    bot.reply_to(
        message,
        f"VIP obuna yangilandi: ID {row['id']} | {row['expires_on']} | {holat_nomi[row['status']]}."
    )


@bot.message_handler(commands=["uslub_namuna"])
def bayzak0f_uslub_namunasini_qabul_qilish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    namuna = re.sub(
        r"^/uslub_namuna(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    )
    try:
        namuna = voice_card.namuna_matnini_tekshirish(namuna)
    except ValueError as xato:
        bot.reply_to(
            message,
            f"{xato} Bitta o'zingiz yozgan postni yuboring. "
            "Xom namuna vaqtincha xotirada turadi va bazaga yozilmaydi.",
        )
        return

    kalit = (message.chat.id, message.from_user.id)
    with PENDING_VOICE_SAMPLES_LOCK:
        namunalar = PENDING_VOICE_SAMPLES.setdefault(kalit, [])
        namunalar.append(namuna)
        soni = len(namunalar)
        if soni == 3:
            PENDING_VOICE_SAMPLES.pop(kalit, None)
            yakuniy_namunalar = tuple(namunalar)
        else:
            yakuniy_namunalar = None
    if yakuniy_namunalar is None:
        bot.reply_to(
            message,
            f"{soni}/3 namuna qabul qilindi. Keyingi o'zingiz yozgan postingizni "
            "/uslub_namuna buyrug'i bilan yuboring. Namunalar faqat vaqtincha xotirada turadi.",
        )
        return

    try:
        profil = voice_card.uslub_kartasini_tuzish(yakuniy_namunalar)
        database.save_voice_style_profile(
            message.from_user.id, profil, sample_count=3, db_path=database.DB_PATH
        )
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "bayzak0f_uslub_kartasini_saqlash")
            bot.reply_to(message, "Uslub kartasi hozir saqlanmadi. Uchta namunani qayta yuboring.")
        else:
            bot.reply_to(message, f"Uslub kartasi tuzilmadi: {xato}")
        return
    bot.reply_to(
        message,
        "Bayzak0f uslub kartasi uchta postingizdan tuzildi. Xom postlar saqlanmadi; "
        "faqat murojaat shakli, ruxsatli uslubiy iboralar, jumla uzunligi va tinish belgisi "
        "haqidagi umumiy belgilar bazaga yozildi.\n\n"
        f"{voice_card.uslub_kartasi_matni(profil)}",
    )


@bot.message_handler(commands=["uslub"])
def bayzak0f_uslub_kartasini_korsatish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    try:
        yozuv = database.get_voice_style_profile(message.from_user.id, db_path=database.DB_PATH)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "bayzak0f_uslub_kartasini_olish")
        bot.reply_to(message, "Uslub kartasini hozir olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    if yozuv is None:
        bot.reply_to(message, "Uslub kartasi yo'q. Uchta postni /uslub_namuna bilan kiriting.")
        return
    bot.reply_to(
        message,
        "Bayzak0f uslub kartasi (3 ta namunadan; xom postlar saqlanmagan):\n\n"
        + voice_card.uslub_kartasi_matni(yozuv["profile"]),
    )


@bot.message_handler(commands=["uslub_tozalash"])
def bayzak0f_uslub_kartasini_tozalash(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    kalit = (message.chat.id, message.from_user.id)
    with PENDING_VOICE_SAMPLES_LOCK:
        PENDING_VOICE_SAMPLES.pop(kalit, None)
    try:
        ochirildi = database.delete_voice_style_profile(message.from_user.id, db_path=database.DB_PATH)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "bayzak0f_uslub_kartasini_ochirish")
        bot.reply_to(message, "Uslub kartasini hozir o'chirib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    bot.reply_to(
        message,
        "Vaqtinchalik namunalar xotiradan tozalandi. "
        + ("Uslub kartasi ham o'chirildi." if ochirildi else "Saqlangan uslub kartasi topilmadi."),
    )


@bot.message_handler(commands=["post"])
def bayzak0f_post_qoralamasini_yaratish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/post(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    brend_va_goya = qism.split(maxsplit=1)
    if len(brend_va_goya) != 2 or brend_va_goya[0].casefold() != "bayzak0f":
        bot.reply_to(
            message,
            "Kiritish tartibi: /post bayzak0f Bugun birinchi botimni sinadim",
        )
        return
    try:
        yozuv = database.get_voice_style_profile(message.from_user.id, db_path=database.DB_PATH)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "bayzak0f_uslub_kartasini_olish")
        bot.reply_to(message, "Uslub kartasini hozir olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    if yozuv is None:
        bot.reply_to(message, "Avval uchta postingizni /uslub_namuna bilan yuboring.")
        return

    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return
    try:
        matn = brend_va_goya[1]
        qoralama = voice_card.post_qoralamasini_tuzish(matn, yozuv["profile"])
        reja_vaqti = datetime.now(ZoneInfo("Asia/Tashkent")).replace(microsecond=0).isoformat()
        item = content_queue.qoralamani_yaratish(
            egasi_id=message.from_user.id,
            brend="Bayzak0f",
            platforma="internal",
            manzil="Bayzak0f ichki arxivi",
            reja_vaqti=reja_vaqti,
            ommaviy_maydonlar={"body": qoralama},
            db_path=database.DB_PATH,
        )
    except (voice_card.VoiceCardError, ValueError) as xato:
        bot.reply_to(message, f"Bayzak0f qoralamasi tayyorlanmadi: {xato}")
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "bayzak0f_post_qoralamasini_saqlash")
        bot.reply_to(message, "Bayzak0f qoralamasi hozir saqlanmadi. Keyinroq qayta urinib ko'ring.")
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    holat = (
        "Bu ichki qoralama ommaga yuborilmaydi. Matnni tahrirlab, tasdiqlash yoki bekor qilish mumkin."
        if item["status"] == "pending_approval"
        else f"Qoralamaning joriy holati: {content_queue.HOLAT_NOMLARI.get(item['status'], item['status'])}."
    )
    _kontent_qoralamasini_javob_qilish(message, item, holat)


@bot.message_handler(commands=["media"])
def fiscaluxe_media_buyrugini_bajarish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/media(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    if not qism:
        try:
            sources = fiscaluxe_media.media_uchun_manbalar(database.DB_PATH)
        except fiscaluxe_media.FiscaluxeMediaError as xato:
            bot.reply_to(message, f"Media manbalarini hozir olib bo'lmadi: {xato}")
            return
        if not sources:
            bot.reply_to(
                message,
                "Hozircha Fiscaluxe uchun mos ruxsatli yangilik yo'q. /digest_import orqali "
                "ruxsati tasdiqlangan W07-L03 JSON qaydini kiriting. Unda nashr sanasi va "
                "'Tekshirilgan raqamlar: ...' qatori bo'lishi shart.",
            )
            return
        lines = [
            "Fiscaluxe uchun ruxsatli va tayyor manbalar:",
            "Raqamlar W07-L03 xulosasidagi 'Tekshirilgan raqamlar' qatoridan olinadi.",
        ]
        for source in sources[:6]:
            lines.extend(
                [
                    f"\nID {source['id']} | {source['published_date']} | {source['publisher']}",
                    source["title"],
                    f"Raqamlar: {', '.join(source['verified_figures'])}",
                    f"Asl manba: {source['source_url']}",
                    f"Ruxsat qaydi: {source['content_permission_source'][:180]}",
                ]
            )
        lines.extend(
            [
                "\nKampaniya: /media ID | karusel yoki reels | shorts yoki video5 | "
                "Telegram ISO vaqt | Instagram ISO vaqt | YouTube ISO vaqt",
                "Misol vaqti: 2026-12-20T19:00:00+05:00. Har uch post alohida tasdiqlanadi.",
            ]
        )
        bot.reply_to(message, "\n".join(lines))
        return

    bolaklar = [qiymat.strip() for qiymat in qism.split("|", 5)]
    if len(bolaklar) != 6 or not bolaklar[0].isdigit() or int(bolaklar[0]) < 1:
        bot.reply_to(
            message,
            "Kiritish tartibi: /media ID | karusel yoki reels | shorts yoki video5 | "
            "Telegram ISO vaqt | Instagram ISO vaqt | YouTube ISO vaqt",
        )
        return
    source_id = int(bolaklar[0])
    instagram_format = bolaklar[1].casefold()
    youtube_format = bolaklar[2].casefold()
    if instagram_format not in {"karusel", "reels"} or youtube_format not in {"shorts", "video5"}:
        bot.reply_to(message, "Instagram uchun karusel yoki reels, YouTube uchun shorts yoki video5 tanlang.")
        return
    vaqtlar = {
        "telegram": bolaklar[3],
        "instagram": bolaklar[4],
        "youtube": bolaklar[5],
    }
    ruxsat, kutish_soni = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.reply_to(message, ai_kutish_matni(kutish_soni))
        return
    try:
        campaign = fiscaluxe_media.kampaniya_qoralamasini_yaratish(
            message.from_user.id,
            source_id,
            instagram_format,
            youtube_format,
            vaqtlar,
            db_path=database.DB_PATH,
        )
    except fiscaluxe_media.FiscaluxeMediaError as xato:
        bot.reply_to(message, f"Fiscaluxe qoralamalari tayyorlanmadi: {xato}")
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "fiscaluxe_media_kampaniyasini_saqlash")
        bot.reply_to(message, "Uch platforma qoralamasi atomar saqlanmadi. Keyinroq qayta urinib ko'ring.")
        return
    finally:
        ai_sorov_yakunlandi(message.from_user.id)

    bot.reply_to(
        message,
        fiscaluxe_media.qoralamalarni_korsatish(campaign)
        + "\n"
        + fiscaluxe_media.format_korsatish(campaign),
    )
    for platform in ("telegram", "instagram", "youtube"):
        queue_id = campaign["posts"][platform]["id"]
        try:
            item = database.get_content_queue_item(
                queue_id, message.from_user.id, db_path=database.DB_PATH
            )
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "fiscaluxe_platforma_qoralamasini_olish")
            bot.send_message(message.chat.id, f"#{queue_id} qoralamasini hozir ko'rsatib bo'lmadi.")
            continue
        izoh = (
            "Bu faqat shu platformaning qoralamasi. Tasdiq boshqa platformalarga ta'sir qilmaydi "
            "va hozircha hech qayerga post yubormaydi."
        )
        if not campaign.get("source_valid"):
            izoh = "Manba o'zgargan yoki ruxsati amaldagi emas; tasdiq ishlamaydi. /media_holat bilan tekshiring."
        bot.send_message(
            message.chat.id,
            content_queue.tasdiq_matnini_korsatish(item) + "\n\n" + izoh,
            reply_markup=(
                _kontent_tasdiq_klaviaturasi(item) if campaign.get("source_valid") else None
            ),
        )


@bot.message_handler(commands=["media_holat"])
def fiscaluxe_media_holatini_korsatish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/media_holat(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    if not qism.isdigit() or int(qism) < 1:
        bot.reply_to(message, "Kiritish tartibi: /media_holat kampaniya_ID")
        return
    try:
        campaign = database.get_fiscaluxe_media_campaign(
            int(qism), message.from_user.id, db_path=database.DB_PATH
        )
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "fiscaluxe_media_holatini_olish")
        bot.reply_to(message, "Media holatini hozir olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    if campaign is None:
        bot.reply_to(message, "Bu ID bilan egaga tegishli media kampaniya topilmadi.")
        return
    bot.reply_to(
        message,
        fiscaluxe_media.qoralamalarni_korsatish(campaign)
        + "\n"
        + fiscaluxe_media.format_korsatish(campaign),
    )


@bot.message_handler(commands=["content_calendar"])
def kontent_kalendarini_korsatish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    sana = re.sub(
        r"^/content_calendar(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    if sana and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", sana):
        bot.reply_to(message, "Kiritish tartibi: /content_calendar yoki /content_calendar YYYY-MM-DD")
        return
    try:
        kalendar = media_calendar.kontent_kalendarini_olish(
            message.from_user.id, sana or None, db_path=database.DB_PATH
        )
        bolaklar = telegram_matnni_bolaklash(media_calendar.kalendar_matnini_tuzish(kalendar))
        bot.reply_to(message, bolaklar[0])
        for bolak in bolaklar[1:]:
            bot.send_message(message.chat.id, bolak)
    except (media_calendar.MediaCalendarError, ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kontent_kalendarini_olish")
            bot.reply_to(message, "Kontent kalendari hozir olinmadi. Keyinroq qayta urinib ko'ring.")
        else:
            bot.reply_to(message, str(xato))


@bot.message_handler(commands=["media_budget"])
def media_haftalik_byudjetini_belgilash(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/media_budget(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    fields = [field.strip() for field in qism.split("|", 1)]
    if len(fields) != 2 or not re.fullmatch(r"\d+", fields[1]):
        bot.reply_to(
            message,
            "Kiritish tartibi: /media_budget hafta_dushanbasi | daqiqa. "
            "Misol: /media_budget 2026-12-14 | 180",
        )
        return
    try:
        budget = media_calendar.haftalik_byudjetni_belgilash(
            message.from_user.id, fields[0], int(fields[1]), db_path=database.DB_PATH
        )
    except media_calendar.MediaCalendarError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "media_haftalik_byudjetini_saqlash")
        bot.reply_to(message, "Haftalik media byudjeti hozir saqlanmadi. Keyinroq urinib ko'ring.")
        return
    ortiqcha = (
        f" Byudjet {budget['over_budget_minutes']} daqiqaga oshgan."
        if budget["over_budget_minutes"] else ""
    )
    bot.reply_to(
        message,
        f"{budget['week_start']} haftasi uchun media tayyorlov byudjeti "
        f"{budget['budget_minutes']} daqiqa qilib saqlandi. Rejalashtirilgan: "
        f"{budget['planned_minutes']} daqiqa.{ortiqcha}",
    )


@bot.message_handler(commands=["media_prepare"])
def media_tayyorlovini_rejalashtirish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/media_prepare(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    fields = [field.strip() for field in qism.split("|")]
    if (
        len(fields) not in {2, 3, 4}
        or not re.fullmatch(r"\d+", fields[0])
        or not re.fullmatch(r"\d+", fields[1])
    ):
        bot.reply_to(
            message,
            "Kiritish tartibi: /media_prepare post_ID | daqiqa | boshlang'ich_sana | "
            "HH:MM-HH:MM. Sana va vaqt oralig'i ixtiyoriy; odatiy vaqt 08:00-22:00.",
        )
        return
    start_date = fields[2] if len(fields) >= 3 and fields[2] else None
    available_from, available_until = "08:00", "22:00"
    if len(fields) == 4:
        if fields[3].count("-") != 1:
            bot.reply_to(message, "Vaqt oralig'i HH:MM-HH:MM shaklida bo'lishi kerak.")
            return
        available_from, available_until = (value.strip() for value in fields[3].split("-", 1))
    try:
        block = media_calendar.tayyorlovni_rejalashtirish(
            message.from_user.id,
            int(fields[0]),
            int(fields[1]),
            start_date=start_date,
            available_from=available_from,
            available_until=available_until,
            db_path=database.DB_PATH,
        )
    except media_calendar.MediaCalendarError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "media_tayyorlovini_rejalashtirish")
        bot.reply_to(message, "Tayyorlov vaqti hozir saqlanmadi. Jadvalni tekshirib, qayta urinib ko'ring.")
        return
    bot.reply_to(
        message,
        f"#{block['content_queue_id']} postiga {block['duration_minutes']} daqiqalik tayyorlov "
        f"bo'sh vaqtga joylandi: {block['preparation_date']} {block['start_time']}-"
        f"{block['end_time']} (Asia/Tashkent). Haftalik media byudjeti: "
        f"{block['planned_minutes']}/{block['budget_minutes']} daqiqa.",
    )


@bot.message_handler(commands=["content_move"])
def kontent_nashr_vaqtini_kochirish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/content_move(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    fields = [field.strip() for field in qism.split("|", 1)]
    if len(fields) != 2 or not re.fullmatch(r"\d+", fields[0]):
        bot.reply_to(
            message,
            "Kiritish tartibi: /content_move post_ID | YYYY-MM-DDTHH:MM:SS+05:00",
        )
        return
    try:
        item = media_calendar.nashr_vaqtini_kochirish(
            message.from_user.id, int(fields[0]), fields[1], db_path=database.DB_PATH
        )
    except media_calendar.MediaCalendarError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "kontent_nashr_vaqtini_kochirish")
        bot.reply_to(message, "Nashr vaqti hozir o'zgartirilmadi. Qoralama holatini tekshiring.")
        return
    _kontent_qoralamasini_javob_qilish(
        message,
        item,
        "Nashr vaqti yangilandi. Oldingi tasdiq bekor qilindi; yangi ko'rinishni qayta tasdiqlang.",
    )


@bot.message_handler(commands=["post_draft"])
def kontent_qoralamasini_yaratish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/post_draft(?:@\w+)?(?:\s+|$)", "", message.text or "", count=1, flags=re.IGNORECASE
    ).strip()
    bolaklar = [qiymat.strip() for qiymat in qism.split("|", 5)]
    if len(bolaklar) != 6:
        bot.reply_to(
            message,
            "Kiritish tartibi:\n"
            "/post_draft Brend | platforma | kanal yoki manzil | "
            "YYYY-MM-DDTHH:MM:SS+05:00 | sarlavha | ommaviy matn\n"
            "Brend: Hisobot, Dominant FX, Bayzak0f yoki Fiscaluxe.",
        )
        return
    brend, platforma, manzil, reja_vaqti, sarlavha, matn = bolaklar
    try:
        item = content_queue.qoralamani_yaratish(
            egasi_id=message.from_user.id,
            brend=brend,
            platforma=platforma,
            manzil=manzil,
            reja_vaqti=reja_vaqti,
            ommaviy_maydonlar={"title": sarlavha or None, "body": matn},
            db_path=database.DB_PATH,
        )
    except (ValueError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kontent_qoralamasini_yaratish")
            bot.reply_to(message, "Qoralama hozir saqlanmadi. Maydonlarni tekshirib, qayta urinib ko'ring.")
        else:
            bot.reply_to(message, f"Qoralama saqlanmadi: {xato}")
        return
    izoh = None
    if item["status"] == "pending_approval":
        izoh = "Matn, manzil va reja vaqtini tekshirib, keyin tasdiqlang yoki rad eting."
    elif item["status"] == "approved":
        izoh = "Bu ayni matn, manzil va vaqt oldin tasdiqlangan. Yangi yozuv qo'shilmadi."
    elif item["status"] == "published":
        izoh = "Bu ayni matn, manzil va vaqt allaqachon e'lon qilingan. Takror qoralama qo'shilmadi."
    else:
        izoh = f"Navbatdagi holat: {content_queue.HOLAT_NOMLARI.get(item['status'], item['status'])}."
    _kontent_qoralamasini_javob_qilish(message, item, izoh)


@bot.message_handler(commands=["post_edit"])
def kontent_qoralamasini_tahrirlash(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/post_edit(?:@\w+)?(?:\s+|$)", "", message.text or "", count=1, flags=re.IGNORECASE
    ).strip()
    qisqa_maydonlar = qism.split("|", 1)
    if qism.count("|") == 1 and len(qisqa_maydonlar) == 2 and qisqa_maydonlar[0].strip().isdigit():
        item_id = int(qisqa_maydonlar[0].strip())
        yangi_matn = qisqa_maydonlar[1].strip()
        try:
            oldingi = database.get_content_queue_item(
                item_id, message.from_user.id, db_path=database.DB_PATH
            )
            if oldingi is None:
                bot.reply_to(message, "Bu egaga tegishli qoralama topilmadi.")
                return
            bayzak0f_ichki = (
                oldingi.get("brand") == "Bayzak0f" and oldingi.get("platform") == "internal"
            )
            fiscaluxe_posti = (
                oldingi.get("brand") == "Fiscaluxe"
                and oldingi.get("platform") in {"telegram", "instagram", "youtube"}
            )
            if not bayzak0f_ichki and not fiscaluxe_posti:
                bot.reply_to(
                    message,
                    "Qisqa tahrir Bayzak0f yoki Fiscaluxe qoralamasiga ishlaydi. "
                    "Boshqa qoralama uchun /post_edit ning to'liq tartibini ishlating.",
                )
                return
            if not yangi_matn:
                bot.reply_to(message, "Yangi matn bo'sh bo'lmasligi kerak.")
                return
            if fiscaluxe_posti:
                kampaniya = database.get_fiscaluxe_media_campaign_for_queue(
                    item_id, message.from_user.id, db_path=database.DB_PATH
                )
                if kampaniya is None or not kampaniya.get("source_valid"):
                    bot.reply_to(message, "Fiscaluxe manbasi o'zgargan yoki ruxsati tasdiqlanmagan; tahrir bekor qilindi.")
                    return
                yangi_matn = fiscaluxe_media.tahrirlangan_matnni_tekshirish(yangi_matn, kampaniya)
            public_fields = dict(oldingi["public_fields"])
            public_fields["body"] = yangi_matn
            if bayzak0f_ichki:
                public_fields.pop("title", None)
            item = content_queue.qoralamani_tahrirlash(
                item_id,
                egasi_id=message.from_user.id,
                expected_version=oldingi["version"],
                brend=oldingi["brand"],
                platforma="internal",
                manzil=oldingi["destination"],
                reja_vaqti=oldingi["scheduled_at"],
                ommaviy_maydonlar=public_fields,
                kanal_turi=None,
                db_path=database.DB_PATH,
            )
        except (ValueError, database.DatabaseError, fiscaluxe_media.FiscaluxeMediaError) as xato:
            if isinstance(xato, database.DatabaseError):
                baza_xatosini_qayd_et(xato, "shaxsiy_media_qoralamasini_tahrirlash")
                bot.reply_to(message, "Qoralama hozir tahrirlanmadi. Keyinroq qayta urinib ko'ring.")
            else:
                bot.reply_to(message, f"Qoralama tahrirlanmadi: {xato}")
            return
        _kontent_qoralamasini_javob_qilish(
            message,
            item,
            "Siz kiritgan matn aynan saqlandi. Yangi versiyani tasdiqlang; oldingi tasdiq yaroqsiz.",
        )
        return

    bolaklar = [qiymat.strip() for qiymat in qism.split("|", 4)]
    if (
        len(bolaklar) != 5
        or not bolaklar[0].isdigit()
        or int(bolaklar[0]) < 1
    ):
        bot.reply_to(
            message,
            "Kiritish tartibi: /post_edit ID | yangi kanal yoki manzil | "
            "YYYY-MM-DDTHH:MM:SS+05:00 | yangi sarlavha | yangi matn",
        )
        return
    item_id = int(bolaklar[0])
    manzil, reja_vaqti, sarlavha, matn = bolaklar[1:]
    try:
        oldingi = database.get_content_queue_item(
            item_id, message.from_user.id, db_path=database.DB_PATH
        )
        if oldingi is None:
            bot.reply_to(message, "Bu egaga tegishli qoralama topilmadi.")
            return
        public_fields = oldingi["public_fields"]
        public_fields["title"] = sarlavha or None
        public_fields["body"] = matn
        kanal_turi = oldingi.get("channel_type")
        if oldingi.get("brand") == "Dominant FX":
            if kanal_turi not in {"open", "vip"}:
                bot.reply_to(message, "Dominant FX qoralamasida kanal turi topilmadi.")
                return
            kutilgan_manzil = publisher.dominant_fx_sinov_kanali_olish(kanal_turi)
            if manzil.casefold() != kutilgan_manzil.casefold():
                bot.reply_to(message, "Dominant FX qoralamasi tasdiqlangan turiga tegishli test kanalida qolishi kerak.")
                return
            dominant_fx.tahrirni_tekshirish(oldingi, sarlavha, matn)
        item = content_queue.qoralamani_tahrirlash(
            item_id,
            egasi_id=message.from_user.id,
            expected_version=oldingi["version"],
            brend=oldingi["brand"],
            platforma=oldingi["platform"],
            manzil=manzil,
            reja_vaqti=reja_vaqti,
            ommaviy_maydonlar=public_fields,
            kanal_turi=kanal_turi,
            db_path=database.DB_PATH,
        )
    except (ValueError, database.DatabaseError, publisher.PublisherError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kontent_qoralamasini_tahrirlash")
            bot.reply_to(message, "Qoralama hozir tahrirlanmadi. Joriy holatni tekshirib qayta urinib ko'ring.")
        else:
            bot.reply_to(message, f"Qoralama tahrirlanmadi: {xato}")
        return
    _kontent_qoralamasini_javob_qilish(
        message,
        item,
        "Yangi versiya tayyor. Oldingi tasdiq tugmasi endi yaroqsiz.",
    )


@bot.message_handler(commands=["post_queue"])
def kontent_navbatini_korsatish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    try:
        items = database.list_content_queue(message.from_user.id, db_path=database.DB_PATH)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "kontent_navbatini_olish")
        bot.reply_to(message, "Kontent navbatini hozir olib bo'lmadi. Keyinroq urinib ko'ring.")
        return
    bot.reply_to(message, content_queue.navbat_matnini_tuzish(items))


@bot.message_handler(commands=["post_check"])
def kontent_nashr_natijasini_tekshirish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/post_check(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    fields = [field.strip() for field in qism.split("|")]
    if not fields or not fields[0].isdigit() or int(fields[0]) < 1:
        bot.reply_to(
            message,
            "Kiritish tartibi: /post_check ID, yoki /post_check ID | urinish | "
            "yuborildi | Telegram_xabar_ID, yoki /post_check ID | urinish | yuborilmadi",
        )
        return
    item_id = int(fields[0])
    try:
        item = database.get_content_queue_item(
            item_id, message.from_user.id, db_path=database.DB_PATH
        )
        if item is None:
            bot.reply_to(message, "Bu egaga tegishli qoralama topilmadi.")
            return
        if len(fields) == 1:
            if item["status"] == "published":
                bot.reply_to(
                    message,
                    f"#{item_id} e'lon qilingan. Telegram xabar ID si: {item['external_message_id']}.",
                )
            elif item.get("publication_attempt_status") in {"sending", "failed"}:
                urinish = item.get("publication_attempt_no") or 1
                kutish = (
                    " Yuborish jarayoni hali ketayotgan bo'lishi mumkin; kamida ikki daqiqa kuting."
                    if item["publication_attempt_status"] == "sending"
                    else ""
                )
                bot.reply_to(
                    message,
                    f"#{item_id} uchun {item['destination']} manzilidagi nashr natijasi noma'lum. "
                    f"Urinish {urinish}.{kutish} Kanalni tekshiring. Post topilsa: "
                    f"/post_check {item_id} | {urinish} | yuborildi | xabar_ID. "
                    f"Topilmasa: /post_check {item_id} | {urinish} | yuborilmadi.",
                )
            elif item.get("last_publication_resolution") == "owner_confirmed_not_sent":
                bot.reply_to(
                    message,
                    f"#{item_id} yuborilmadi deb egasi tekshirgan. Qayta yuborish faqat "
                    f"/post_retry {item_id} buyrug'i bilan boshlanadi.",
                )
            else:
                holat = content_queue.HOLAT_NOMLARI.get(item["status"], item["status"])
                bot.reply_to(message, f"#{item_id} nashrni tekshirish talab qilinmaydi. Holat: {holat}.")
            return

        if len(fields) == 4 and fields[2].casefold() == "yuborildi":
            if not fields[1].isdigit() or not fields[3].isdigit():
                bot.reply_to(message, "Urinish va Telegram xabar ID si musbat raqam bo'lishi kerak.")
                return
            outcome = "sent"
            attempt_no = int(fields[1])
            message_id = fields[3]
        elif len(fields) == 3 and fields[2].casefold() == "yuborilmadi":
            if not fields[1].isdigit():
                bot.reply_to(message, "Urinish raqami musbat butun son bo'lishi kerak.")
                return
            outcome = "not_sent"
            attempt_no = int(fields[1])
            message_id = None
        else:
            bot.reply_to(
                message,
                "Kiritish tartibi: /post_check ID | urinish | yuborildi | Telegram_xabar_ID, "
                "yoki /post_check ID | urinish | yuborilmadi",
            )
            return
        resolved = database.resolve_content_publication_attempt(
            item_id,
            message.from_user.id,
            attempt_no,
            outcome,
            message_id,
            db_path=database.DB_PATH,
        )
    except database.ContentQueueConflictError as xato:
        bot.reply_to(message, str(xato))
        return
    except ValueError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "nashr_natijasini_egasi_tekshirishi")
        bot.reply_to(message, "Nashr natijasi hozir qayd etilmadi. /post_queue holatini tekshiring.")
        return
    if outcome == "sent":
        bot.reply_to(
            message,
            f"#{item_id} e'lon qilingan deb tasdiqlandi. Telegram xabar ID si "
            f"{resolved['external_message_id']} qoralamaga biriktirildi.",
        )
    else:
        bot.reply_to(
            message,
            f"#{item_id} ning {attempt_no}-urinishida xabar topilmadi deb qayd etildi. "
            f"Post qayta yuborilmadi. Qayta yuborish uchun /post_retry {item_id} buyrug'ini "
            "alohida yuboring.",
        )


@bot.message_handler(commands=["post_retry"])
def kontent_nashrini_qayta_urinish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/post_retry(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    if not qism.isdigit() or int(qism) < 1:
        bot.reply_to(message, "Kiritish tartibi: /post_retry ID")
        return
    item_id = int(qism)
    try:
        item = database.get_content_queue_item(
            item_id, message.from_user.id, db_path=database.DB_PATH
        )
        if item is None:
            bot.reply_to(message, "Bu egaga tegishli qoralama topilmadi.")
            return
        if (
            item["status"] != "approved"
            or item.get("publication_attempt_status") is not None
            or item.get("last_publication_resolution") != "owner_confirmed_not_sent"
        ):
            bot.reply_to(
                message,
                "Qayta yuborishdan oldin /post_check orqali kanalni tekshirib, "
                "xabar topilmaganini tasdiqlash kerak.",
            )
            return
        published = publisher.tasdiqlangan_postni_yuborish(
            bot, item_id, message.from_user.id, item["version"], db_path=database.DB_PATH
        )
    except publisher.PublisherError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.ContentQueueConflictError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "kontent_nashrini_qayta_urinish")
        bot.reply_to(message, "Qayta yuborish holati hozir olinmadi. /post_queue orqali tekshiring.")
        return
    bot.reply_to(
        message,
        f"#{item_id} sinov manziliga yuborildi. Telegram xabar ID si: "
        f"{published['external_message_id']}.",
    )


@bot.message_handler(commands=["hisobot_kunlik"])
def hisobot_kunlik_qoralamasini_yaratish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/hisobot_kunlik(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    yutuqlar = [qator.strip() for qator in qism.split("|") if qator.strip()]
    try:
        item = publisher.kunlik_qoralama_yaratish(
            message.from_user.id, yutuqlar, db_path=database.DB_PATH
        )
    except (ValueError, publisher.PublisherError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kunlik_hisobot_qoralamasini_yaratish")
            bot.reply_to(message, "Kunlik hisobot qoralamasi hozir tayyorlanmadi. Keyinroq urinib ko'ring.")
        else:
            bot.reply_to(message, str(xato))
        return
    izoh = "Tahrirlang yoki yakuniy matnni ko'rib, tasdiqlang. Tasdiqdan keyin sinov kanaliga yuboriladi."
    if item["status"] == "published":
        izoh = f"Bugungi hisobot oldin e'lon qilingan. Xabar ID si: {item['external_message_id']}."
    _kontent_qoralamasini_javob_qilish(message, item, izoh)


@bot.message_handler(commands=["hisobot_haftalik"])
def hisobot_haftalik_qoralamasini_yaratish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    try:
        item = publisher.haftalik_qoralama_yaratish(
            message.from_user.id, db_path=database.DB_PATH
        )
    except (ValueError, publisher.PublisherError, database.DatabaseError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "haftalik_hisobot_qoralamasini_yaratish")
            bot.reply_to(message, "Haftalik hisobot qoralamasi hozir tayyorlanmadi. Keyinroq urinib ko'ring.")
        else:
            bot.reply_to(message, str(xato))
        return
    izoh = "Faqat tasdiqlangan /review xulosasi ishlatildi. Matnni tekshirib, keyin tasdiqlang."
    if item["status"] == "published":
        izoh = f"Bu haftalik hisobot oldin e'lon qilingan. Xabar ID si: {item['external_message_id']}."
    _kontent_qoralamasini_javob_qilish(message, item, izoh)


@bot.message_handler(commands=["hisobot_nashr"])
def hisobot_tasdiqlangan_qoralamani_yuborish(message):
    if not kontent_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/hisobot_nashr(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    if not qism.isdigit() or int(qism) < 1:
        bot.reply_to(message, "Kiritish tartibi: /hisobot_nashr ID")
        return
    item_id = int(qism)
    try:
        item = database.get_content_queue_item(item_id, message.from_user.id, db_path=database.DB_PATH)
        if item is None:
            bot.reply_to(message, "Bu egaga tegishli qoralama topilmadi.")
            return
        if item["brand"] != "Hisobot" or item.get("source_type") not in {"daily_report", "weekly_review"}:
            bot.reply_to(message, "/hisobot_nashr faqat tasdiqlangan Hisobot qoralamasi uchun ishlaydi.")
            return
        if item["status"] != "approved":
            bot.reply_to(message, "Faqat tasdiqlangan va hali yuborilmagan qoralamani yuborish mumkin.")
            return
        publisher.tasdiqlashdan_oldin_tekshirish(item)
        published = publisher.tasdiqlangan_postni_yuborish(
            bot, item_id, message.from_user.id, item["version"], db_path=database.DB_PATH
        )
    except publisher.PublisherError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.ContentQueueConflictError as xato:
        bot.reply_to(message, str(xato))
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "tasdiqlangan_hisobotni_yuborish")
        bot.reply_to(message, "Hisobot holati hozir saqlanmadi. /post_queue orqali tekshiring.")
        return
    bot.reply_to(
        message,
        f"#{item_id} hisobot sinov kanaliga yuborildi. Telegram xabar ID si: {published['external_message_id']}.",
    )


def kontent_tasdiq_tugmasini_bosish(call):
    if (
        call.message is None
        or getattr(call.message.chat, "type", None) != "private"
        or not eslatma_egasimi(call.from_user.id)
        or call.message.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "Bu tugma faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    match = re.fullmatch(r"cq:([arce]):(\d+):(\d+):([A-Za-z0-9_-]{8,24})", call.data or "")
    if match is None:
        bot.answer_callback_query(call.id, "Tasdiq tugmasi noto'g'ri yoki eskirgan.", show_alert=True)
        return
    action, item_id_text, version_text, token = match.groups()
    item_id = int(item_id_text)
    version = int(version_text)
    try:
        if action == "a":
            item = database.get_content_queue_item(
                item_id, call.from_user.id, db_path=database.DB_PATH
            )
            if item is None:
                raise database.ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
            nashr_mumkin = item.get("source_type") in {"daily_report", "weekly_review"} or (
                item.get("brand") == "Dominant FX"
                and item.get("source_type") == "manual"
                and item.get("channel_type") in {"open", "vip"}
            )
            if item.get("brand") == "Fiscaluxe":
                kampaniya = database.get_fiscaluxe_media_campaign_for_queue(
                    item_id, call.from_user.id, db_path=database.DB_PATH
                )
                if kampaniya is None or not kampaniya.get("source_valid"):
                    raise database.ContentQueueConflictError(
                        "Fiscaluxe manbasi o'zgargan yoki ruxsati amaldagi emas; qoralama tasdiqlanmadi."
                    )
            if nashr_mumkin:
                publisher.tasdiqlashdan_oldin_tekshirish(item)
            database.approve_content_queue_item(
                item_id, call.from_user.id, version, token, db_path=database.DB_PATH
            )
            bot.answer_callback_query(call.id, "Tasdiq qayd etildi.")
            if nashr_mumkin:
                try:
                    published = publisher.tasdiqlangan_postni_yuborish(
                        bot, item_id, call.from_user.id, version, db_path=database.DB_PATH
                    )
                    if item.get("brand") == "Dominant FX":
                        tur = "VIP" if item["channel_type"] == "vip" else "Ochiq"
                        xabar = (
                            f"#{item_id} Dominant FX {tur} test kanaliga bitta demo post bo'lib yuborildi. "
                            f"Telegram xabar ID si: {published['external_message_id']}."
                        )
                    else:
                        xabar = (
                            f"#{item_id} Hisobot sinov kanaliga bitta post bo'lib yuborildi. "
                            f"Telegram xabar ID si: {published['external_message_id']}."
                        )
                except publisher.PublisherError as xato:
                    xabar = f"#{item_id} tasdiqlandi, lekin nashr natijasi tekshiruv talab qiladi. {xato}"
            else:
                if item.get("brand") == "Bayzak0f" and item.get("platform") == "internal":
                    xabar = (
                        f"#{item_id} Bayzak0f matnining {version}-versiyasi ichki arxivga saqlandi. "
                        "Ommaga yuborilmadi."
                    )
                elif item.get("brand") == "Fiscaluxe":
                    xabar = (
                        f"Fiscaluxe {item['platform']} qoralamasi #{item_id} tasdiqlandi. "
                        "Faqat shu platformaning holati o'zgardi; hech qayerga post yuborilmadi."
                    )
                else:
                    xabar = f"#{item_id} qoralamaning {version}-versiyasi tasdiqlandi."
        elif action == "e":
            item = database.begin_content_queue_edit(
                item_id, call.from_user.id, version, token, db_path=database.DB_PATH
            )
            bot.answer_callback_query(call.id, "Eski tasdiq bekor qilindi; tahrirlash buyrug'ini yuboring.")
            if item.get("brand") == "Bayzak0f" and item.get("platform") == "internal":
                xabar = (
                    f"#{item_id} uchun avvalgi tasdiq bekor qilindi. "
                    "Yangi matnni yuborish uchun:\n"
                    f"/post_edit {item_id} | yangi matn"
                )
            elif item.get("brand") == "Fiscaluxe":
                xabar = (
                    f"#{item_id} uchun avvalgi tasdiq bekor qilindi. Faqat shu platformaning matni tahrirlanadi:\n"
                    f"/post_edit {item_id} | yangi matn"
                )
            else:
                xabar = (
                    f"#{item_id} uchun avvalgi tasdiq bekor qilindi. Yangi matnni yuborish uchun:\n"
                    f"/post_edit {item_id} | {item['destination']} | {item['scheduled_at']} | "
                    "Yangi sarlavha | Yangi matn"
                )
        elif action == "c":
            database.cancel_content_queue_item(
                item_id, call.from_user.id, version, token, db_path=database.DB_PATH
            )
            bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
            xabar = f"#{item_id} qoralama bekor qilindi; u sinov kanaliga yuborilmaydi."
        else:
            database.reject_content_queue_item(
                item_id, call.from_user.id, version, token, db_path=database.DB_PATH
            )
            bot.answer_callback_query(call.id, "Qoralama rad etildi.")
            xabar = f"#{item_id} qoralama rad etildi va e'lon qilishga tayyor emas."
    except database.ContentQueueConflictError as xato:
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
        return
    except publisher.PublisherError as xato:
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
        return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "kontent_tasdigini_qayd_etish")
        bot.answer_callback_query(
            call.id,
            "Qoralama amali bazada yakunlanmadi. /post_queue orqali holatini tekshiring.",
            show_alert=True,
        )
        return
    try:
        bot.edit_message_reply_markup(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=None,
        )
    except Exception as xato:
        logger.info("Kontent tasdiq tugmasi olib tashlanmadi: xato_turi=%s", type(xato).__name__)
    bot.send_message(call.message.chat.id, xabar)


@bot.message_handler(commands=["start", "help"])
def boshlash(message):
    if not shaxsiy_chat_ruxsati_bormi(message):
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
            "/learn Fan | Tushuncha | Manba — izohli bilim tuguni qoralamasi\n"
            "/brain so'z — bilimlar bazasidan qidirish; /brain link ID | ID | aloqa — tushunchalarni bog'lash\n"
            "/recall — bugun takrorlash vaqti kelgan ko'pi bilan uch mavzu\n"
            "/docnote — matn yoki ovozli qaydni Google Docs ga tasdiq bilan saqlash\n"
            "/ingest — ruxsatli rasm, PDF, MP4 yoki vaqt belgili transkriptdan qoralama olish\n"
            "Suratni qoralama vaqtida yuboring; tasdiqlashdan keyin Word fayli yuboriladi.\n"
            "Hafta kuni: 1 dushanba, 7 yakshanba. Kiritilgan manba yozuvda saqlanadi.\n"
            "Forum guruhida /forumid, /topic_bind Fan nomi va /topic_unbind ishlatiladi.\n"
            "/task_topic ID — vazifaga bitta topik ochish yoki mavjud topikka havola olish.\n"
            "/sources — 18 ta Telegram manba, asl havola va ruxsat holatini ko'rish\n"
            "/digest grant — ruxsatli grantlarni ko'rish; /digest reklama va /digest yangilik filtrlari ham bor\n"
            "/digest_import ruxsat — ruxsatli JSON metadata faylini import qilish\n"
            "Telegram manbalari faqat katalogda turadi; postlar yig'ilmaydi va AI ga yuborilmaydi.\n"
            "/ingest_channel SRC-16 — mahalliy kurs mundarijasi qoralamasi\n"
            "Kurs darslari faqat mahalliy fayl va qayd etilgan ruxsat asosida tasdiqlanadi.\n"
            "/tools [soha] — o'rnatish, Windows sinovi va LifeOS aloqasi holatlarini ko'rish\n"
            "/tool_add Soha | nom | HTTPS manba | versiya | platforma — vositani kataloglash\n"
            "/tool_state ID | tur | holat | dalil — tekshirilgan holat va sanani qayd qilish\n"
            "/tool_request ID | o'rnatish/ishga_tushirish | kutilayotgan o'zgarish — alohida tasdiq so'rash\n"
            "Vositalar reestri tashqi dasturni ishga tushirmaydi.\n"
            "/trade_log — demo yoki backtest mashqini o'quv jurnaliga kiritish\n"
            "/trade_stats [demo|backtest|all] [izoh] — statistikani ko'rish; AI izohi ixtiyoriy\n"
            "/live_check — besh o'quv mezoni bo'yicha manbali hisobot; /live_check sozla bilan chegaralarni kiriting\n"
            "Savdo jurnali faqat egaga ochiq, real pul bilan savdo qilmaydi.\n"
            "/lang en, /lang de yoki /lang ru — til mashqlari va lug'at kartalari hisoboti\n"
            "/lang mashq de | gapirish | 25 | mavzu — mashg'ulotni qayd etish\n"
            "/lang kartalar en | maqola | HTTPS havola | ruxsat asosi | so'z=ma'no;... — beshta karta\n"
            "/lang ielts_ai va /lang ielts_rasmiy — baholarni alohida qayd etish\n"
            "/wat — Germaniya Work and Travel 2027 dagi keyingi ochiq bosqich\n"
            "/wat_add — manbali talab va keyingi amalni kiritish\n"
            "/wat_tekshir — rasmiy manba va tekshiruv sanasini qayd etish\n"
            "/wat_yop ID — tekshirilgan bosqichni yopish\n"
            "/wat_xat ID — ish beruvchiga xat qoralamasini ko'rish yoki saqlash\n"
            "/logistics — SRC-13 kurs modullari, muddat va progress\n"
            "/logistics_add Modul | YYYY-MM-DD | manba — modul qo'shish\n"
            "/logistics_done ID — modulni tugallash\n"
            "/logistics_terms ID | en/de | karta_ID,karta_ID — termin kartalarini bog'lash\n"
            "/yhq_quiz [1-10] — tekshirilgan manbadan YHQ sinovi\n"
            "/post_queue — nashr qoralamalari navbati\n"
            "/post_check ID — noaniq nashr natijasini egasi tekshiradi\n"
            "/post_retry ID — yuborilmagani tekshirilgan postni qayta yuborish\n"
            "/media — ruxsati tasdiqlangan yangiliklardan Fiscaluxe postlari qoralamasi\n"
            "/media ID | karusel/reels | shorts/video5 | uchta ISO vaqt — uch platforma uchun alohida tasdiq\n"
            "/media_holat ID — Telegram, Instagram va YouTube holatlarini alohida ko'rish\n"
            "/uslub_namuna post matni — Bayzak0f ovoz kartasi uchun uchta namunani bittadan kiritish\n"
            "/uslub — umumiy ovoz kartasini ko'rish; /uslub_tozalash — o'chirish\n"
            "/post bayzak0f G'oya — AI qoralamasi; /post_edit ID | matn — aynan tahrirlangan matn\n"
            "/post_draft Brend | platforma | manzil | ISO vaqt | sarlavha | matn\n"
            "/post_edit ID | manzil | ISO vaqt | sarlavha | matn — yangi versiya va yangi tasdiq\n"
            "5. Kontent kalendari va tayyorlov\n"
            "/content_calendar [YYYY-MM-DD] — hafta, kanal, nashr va tayyorlov vaqtlarini ko'rish\n"
            "/media_budget hafta_dushanbasi | daqiqa — haftalik media vaqt chegarasi\n"
            "/media_prepare ID | daqiqa | sana | HH:MM-HH:MM — bo'sh joyga tayyorlov ajratish\n"
            "/content_move ID | ISO vaqt — nashr vaqtini o'zgartirib qayta tasdiqlash\n"
            "/hisobot_kunlik yutuq 1 | yutuq 2 — bajarilganlar sonidan kunlik post qoralamasi\n"
            "/hisobot_haftalik — faqat tasdiqlangan /review xulosasidan post qoralamasi\n"
            "/hisobot_nashr ID — tasdiqlangan va hali yuborilmagan postni yuborish\n"
            "Hisobot nashri faqat ko'rib chiqish va tasdiqdan keyin sozlangan sinov kanaliga boradi.\n"
            "/dfx_demo ochiq yoki vip | bozor vositasi | tahlil | vaqt | manba | kuzatuv | o'quv izohi | narx yoki - | yo'nalish yoki -\n"
            "/vip_add belgi | YYYY-MM-DD — VIP obuna muddatini qayd etish\n"
            "/vip_list — egaga ko'rinadigan obunalar va yaqin muddatlar\n"
            "/vip_update ID | YYYY-MM-DD | faol/to'xtat/bekor — obunani yangilash\n"
            "Dominant FX tasdig'i faqat alohida ochiq yoki VIP test kanaliga yuboradi; real savdo qarori berilmaydi.\n"
        )

    matn = (
        f"Salom, {message.from_user.first_name}! LifeOS v1.6 {yordamchi_turi} tayyor.\n"
        f"{progress_matni}\n\n"
        f"{umumiy_royxat_eslatmasi}"
        "Mavjud buyruqlar: \n\n"
        "1. Vazifalar\n"
        "/tasks [soha] — vazifalar ro'yxati yoki soha bo'yicha filtr\n"
        "/add Soha | Vazifa nomi | Ustuvorlik | Muddat — vazifa qo'shish\n"
        "/done 14 — vazifani bajarish; bog'langan topikni yopish uchun tasdiq so'raladi\n"
        "/edit 14 Yangi nom — vazifani tahrirlash\n"
        "/del 14 — vazifani o'chirish\n"
        "/progress — bajarilgan va jami vazifalar nisbati\n\n"
        "2. Kunlik reja va eslatma\n"
        "/plan 08:00-18:00 — dars va band vaqtlarni hisobga olgan reja (faqat egaga)\n"
        "/today — vaqt bloklari bilan tasdiqlangan reja (faqat egaga)\n"
        "/reminder on, /reminder off yoki /reminder — egaga tonggi dars va yaqin muddat eslatmasi\n\n"
        "3. Kun yakuni va haftalik tahlil\n"
        "/note — kun yakuni qaydi (faqat egasining shaxsiy chatida)\n"
        "/mutolaa Kitob | sahifa/daqiqa | miqdor — egaga mutolaa qaydi va haftalik yig'indi\n"
        "/salomatlik daqiqa | charchoq 1-5 | ekran yoki - — egaga kunlik salomatlik qaydi\n"
        "/review [YYYY-MM-DD] — haftalik tahlil yoki sana bo'yicha saqlanganini ochish\n"
        "/docnote — matn yoki ovozli qaydni Google Docs ga tasdiq bilan saqlash (faqat egaga)\n"
        "/ingest — ruxsatli o'quv manbasidan konspekt; tanlangan manzilga faqat tasdiqdan keyin yoziladi\n"
        "/cancel — joriy muloqotni bekor qilish\n\n"
        "4. Vositalar reestri (faqat egasining shaxsiy chatida)\n"
        "/tools [soha] — vosita holatlari va dalillarini ko'rish; kod ishga tushmaydi\n"
        "/tool_add Soha | nom | HTTPS manba | versiya | platforma\n"
        "/tool_state ID | o'rnatish/windows/lifeos | holat | dalil\n"
        "/tool_request ID | o'rnatish/ishga_tushirish | kutilayotgan o'zgarish\n\n"
        "AI so'rovlari orasida kamida 20 soniya kuting.\n"
        f"{akademik_yordam}"
        "Buyruqni bosqichma-bosqich bajarish uchun /help yuboring."
    )
    bot.reply_to(message, matn)


@bot.message_handler(commands=["progress"])
def progressni_korsatish(message):
    if not shaxsiy_chat_ruxsati_bormi(message):
        return
    try:
        bot.reply_to(message, _progress_matnini_olish())
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "progressni_olish")
        bot.reply_to(message, "Progressni hozir olib bo'lmadi. Bir ozdan keyin qayta urinib ko'ring.")


@bot.message_handler(commands=["read", "mutolaa"])
def mutolaa_qaydini_boshqarish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        try:
            facts = database.get_weekly_review_data(days=7, db_path=database.DB_PATH)
            summary = facts["reading_summary"]
            lines = [
                f"Oxirgi 7 kun mutolaa: {summary['pages']} sahifa, "
                f"{summary['minutes']} daqiqa; {summary['entries_count']} qayd."
            ]
            lines.extend(
                f"- {row['book_title']}: {row['amount']} "
                f"{'sahifa' if row['unit'] == 'pages' else 'daqiqa'} ({row['read_date']})"
                for row in facts["reading_logs"][-10:]
            )
            if not facts["reading_logs"]:
                lines.append("Hozircha mutolaa qaydi yo'q.")
            lines.append("Yangi qayd: /mutolaa Kitob nomi | sahifa/daqiqa | miqdor | sana ixtiyoriy")
            bot.reply_to(message, "\n".join(lines))
        except (database.DatabaseError, ValueError) as xato:
            _akademik_xatoni_yuborish(message, xato, "mutolaa_qaydlarini_olish")
        return

    fields = [part.strip() for part in text.split("|")]
    if len(fields) not in {3, 4}:
        bot.reply_to(message, "Format: /mutolaa Kitob nomi | sahifa yoki daqiqa | miqdor | YYYY-MM-DD ixtiyoriy")
        return
    if not re.fullmatch(r"\d+", fields[2]):
        bot.reply_to(message, "Mutolaa miqdorini butun son bilan kiriting.")
        return
    read_date = fields[3] if len(fields) == 4 and fields[3] != "-" else None
    try:
        entry = database.record_reading_entry(
            fields[0], fields[1].casefold(), int(fields[2]), message.from_user.id,
            read_date=read_date, db_path=database.DB_PATH,
        )
        unit_name = "sahifa" if entry["unit"] == "pages" else "daqiqa"
        bot.reply_to(
            message,
            f"Mutolaa qaydi saqlandi: #{entry['id']} | {entry['book_title']} | "
            f"{entry['amount']} {unit_name} | {entry['read_date']}.",
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "mutolaa_qaydini_saqlash")


@bot.message_handler(commands=["sport", "salomatlik"])
def sport_qaydini_boshqarish(message):
    if not akademik_egasiga_ruxsat_bormi(message):
        return
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        try:
            row = database.get_wellness_log(_kun_sanasini_olish(), db_path=database.DB_PATH)
            if row is None:
                bot.reply_to(message, "Bugun salomatlik qaydi yo'q. Namuna: /salomatlik 30 | 4 | -")
                return
            screen = (
                f"{row['screen_minutes']} daqiqa"
                if row["screen_minutes"] is not None
                else "kiritilmagan"
            )
            bot.reply_to(
                message,
                f"Bugungi qayd: sport {row['sport_minutes']} daqiqa; "
                f"charchoq {row['fatigue_rating']}/5; ekran vaqti {screen}.",
            )
        except (database.DatabaseError, ValueError) as xato:
            _akademik_xatoni_yuborish(message, xato, "sport_qaydini_olish")
        return

    fields = [part.strip() for part in text.split("|")]
    if len(fields) not in {3, 4}:
        bot.reply_to(
            message,
            "Format: /sport sport_daqiqasi | charchoq_1-5 | ekran_daqiqasi yoki - | YYYY-MM-DD ixtiyoriy",
        )
        return
    if not re.fullmatch(r"\d+", fields[0]) or not re.fullmatch(r"[1-5]", fields[1]):
        bot.reply_to(message, "Sport daqiqasi butun son, charchoq bahosi esa 1 dan 5 gacha bo'lishi kerak.")
        return
    if fields[2] == "-":
        screen_minutes = None
    elif re.fullmatch(r"\d+", fields[2]):
        screen_minutes = int(fields[2])
    else:
        bot.reply_to(message, "Ekran vaqtini daqiqada kiriting yoki kiritilmasa - yozing.")
        return
    log_date = fields[3] if len(fields) == 4 and fields[3] != "-" else None
    try:
        row = database.record_wellness_log(
            int(fields[0]), int(fields[1]), screen_minutes,
            log_date=log_date, created_by=message.from_user.id,
            db_path=database.DB_PATH,
        )
        screen = f"{row['screen_minutes']} daqiqa" if row["screen_minutes"] is not None else "kiritilmagan"
        bot.reply_to(
            message,
            f"Salomatlik qaydi saqlandi: sport {row['sport_minutes']} daqiqa; "
            f"charchoq {row['fatigue_rating']}/5; ekran vaqti {screen}; sana {row['log_date']}.",
        )
    except (ValueError, database.DatabaseError) as xato:
        _akademik_xatoni_yuborish(message, xato, "sport_qaydini_saqlash")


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
    sana_argumenti = (message.text or "").partition(" ")[2].strip()
    if sana_argumenti and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", sana_argumenti):
        bot.reply_to(message, "Foydalanish: /review yoki /review YYYY-MM-DD")
        return
    if sana_argumenti:
        try:
            arxiv_faktlari = database.get_weekly_review_data(
                end_date=sana_argumenti, days=7, owner_id=message.from_user.id
            )
            arxiv = database.get_weekly_review(
                arxiv_faktlari["week_start"], arxiv_faktlari["week_end"]
            )
        except (database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "haftalik_tahlil_arxivini_olish")
            bot.reply_to(message, "Haftalik tahlil arxivini hozir olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
            return
        if arxiv and arxiv["status"] == "confirmed":
            _tasdiqlangan_haftalik_tahlilni_yuborish(message, arxiv)
        else:
            bot.reply_to(
                message,
                f"{arxiv_faktlari['week_start']} — {arxiv_faktlari['week_end']} uchun "
                "tasdiqlangan tahlil arxivi topilmadi.",
            )
        return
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
        faktlar = database.get_weekly_review_data(days=7, owner_id=message.from_user.id)
        oldingi = database.get_weekly_review(faktlar["week_start"], faktlar["week_end"])
    except (database.DatabaseError, ValueError) as xato:
        baza_xatosini_qayd_et(xato, "haftalik_faktlarni_olish")
        bot.reply_to(message, "Haftalik ma'lumotlarni bazadan olib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return

    if oldingi and oldingi["status"] == "confirmed":
        _tasdiqlangan_haftalik_tahlilni_yuborish(message, oldingi)
        return

    with PENDING_REVIEWS_LOCK:
        PENDING_REVIEWS[pending_key] = {
            "holat": "javob_kutilmoqda",
            "savol": 1,
            "faktlar": faktlar,
            "javoblar": {},
        }
    savdo_qisqacha = (
        f"{faktlar['trade_summary']['entries_count']} ta qayd"
        if faktlar["trade_summary"]["entries_count"] else "qayd yo'q"
    )
    til_qisqacha = ", ".join(
        f"{til} {yigindi['entries_count']} ta/{yigindi['minutes']} daqiqa"
        if yigindi["entries_count"] else f"{til}: qayd yo'q"
        for til, yigindi in faktlar["language_summary"].items()
    )
    wat_qisqacha = (
        f"{faktlar['wat_summary']['entries_count']} ta band, "
        f"{faktlar['wat_summary']['open_count']} ta ochiq"
        if faktlar["wat_summary"]["entries_count"] else "qayd yo'q"
    )
    yhq_qisqacha = (
        f"{faktlar['yhq_summary']['answers_count']} ta, "
        f"to'g'ri {faktlar['yhq_summary']['correct_count']}, "
        f"xato {faktlar['yhq_summary']['incorrect_count']}"
        if faktlar["yhq_summary"]["answers_count"] else "qayd yo'q"
    )
    boshlanish_matni = (
        f"Oxirgi 7 kun ({faktlar['week_start']} — {faktlar['week_end']}) bo'yicha qisqa statistika:\n"
        f"- Davrda bajarilgan vazifalar: {faktlar['completed_count']} ta.\n"
        f"- Hozir bajarilmagan vazifalar: {faktlar['pending_count']} ta.\n"
        f"- Kunlik rejalar: {faktlar['daily_plans_count']} ta.\n"
        f"- Kun yakuni qaydlari: {faktlar['daily_notes_count']} ta.\n"
        f"- Mutolaa: {faktlar['reading_summary']['pages']} sahifa, "
        f"{faktlar['reading_summary']['minutes']} daqiqa.\n"
        f"- Sport: {faktlar['wellness_summary']['sport_minutes']} daqiqa, "
        f"{faktlar['wellness_summary']['sport_days_count']} kun.\n"
        f"- Savdo o'quv jurnali: {savdo_qisqacha}.\n"
        f"- Til mashqlari: {til_qisqacha}.\n"
        f"- Germaniya Work and Travel 2027: {wat_qisqacha}.\n"
        f"- YHQ javoblari: {yhq_qisqacha}.\n"
        "- Ekran vaqti: " + (
            f"{faktlar['wellness_summary']['screen_minutes']} daqiqa.\n\n"
            if faktlar['wellness_summary']['screen_minutes'] is not None
            else "kiritilmagan.\n\n"
        ) +
        f"1-savol: {HAFTALIK_SAVOLLAR[0]}\n\n"
        "Javobingizni yuboring. Bekor qilish uchun /cancel yozing."
    )
    sorov = bot.reply_to(message, boshlanish_matni)
    bot.register_next_step_handler(sorov, haftalik_javobni_qabul_qilish)


def _tasdiqlangan_haftalik_tahlilni_yuborish(message, arxiv):
    matn = (
        f"Saqlangan tasdiqlangan haftalik tahlil: {arxiv['week_start']} — {arxiv['week_end']}\n\n"
        f"{arxiv['ai_summary']}"
    )
    try:
        for index, bolak in enumerate(telegram_matnni_bolaklash(matn)):
            if index == 0:
                bot.reply_to(message, bolak)
            else:
                bot.send_message(message.chat.id, bolak)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "tasdiqlangan_haftalik_tahlilni_qayta_ochish")
        bot.reply_to(message, "Saqlangan tahlilni hozir ko'rsatib bo'lmadi. Keyinroq qayta urinib ko'ring.")


@bot.message_handler(commands=["cancel"])
def muloqotni_bekor_qilish(message):
    if not shaxsiy_chat_ruxsati_bormi(message):
        return

    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_SOURCE_IMPORTS_LOCK:
        manba_importi_kutilmoqda = pending_key in PENDING_SOURCE_IMPORTS
        PENDING_SOURCE_IMPORTS.discard(pending_key)
    if manba_importi_kutilmoqda:
        bot.reply_to(message, "Manba dayjestining fayl importi bekor qilindi. Hech narsa saqlanmadi.")
        return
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
    with PENDING_BRAIN_DRAFTS_LOCK:
        brain_qoralama = PENDING_BRAIN_DRAFTS.get(pending_key)
        if brain_qoralama and brain_qoralama.get("holat") == "saqlanmoqda":
            bot.reply_to(message, "Bilim tuguni tasdiqlanib saqlanmoqda. Biroz kuting.")
            return
        if brain_qoralama:
            PENDING_BRAIN_DRAFTS.pop(pending_key, None)
            brain_xabar_id = brain_qoralama.get("preview_message_id")
        else:
            brain_xabar_id = None
    if brain_qoralama:
        if brain_xabar_id is not None:
            try:
                bot.edit_message_reply_markup(
                    chat_id=message.chat.id, message_id=brain_xabar_id, reply_markup=None
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "bilim_qoralama_tugmalarini_olib_tashlash")
        bot.reply_to(message, "Bilim tuguni qoralamasi bekor qilindi. Bazaga yozilmadi.")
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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

    natija = f"🎉 Bajarildi deb belgilandi: {bajarilgan_vazifa['title']}"
    if eslatma_egasimi(message.from_user.id):
        try:
            topik = database.get_task_telegram_topic(task_id, active_only=True)
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "bajarilgan_vazifa_topigini_tekshirish")
            topik = None
        if topik is not None:
            klaviatura = InlineKeyboardMarkup()
            klaviatura.row(
                InlineKeyboardButton("Topikni yopish", callback_data=f"tc_{task_id}"),
                InlineKeyboardButton("Ochiq qoldirish", callback_data=f"tk_{task_id}"),
            )
            bot.reply_to(
                message,
                natija + "\n\nBu vazifaning forum topigi ham yopilsinmi? Tarix va havola arxivda qoladi.",
                reply_markup=klaviatura,
            )
            return
    bot.reply_to(message, natija)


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


def vazifa_topigi_tugmasi_bosilganda(call, task_id, yopish):
    if not eslatma_egasimi(call.from_user.id):
        bot.answer_callback_query(call.id, "Bu amal faqat bot egasiga ruxsat etilgan.", show_alert=True)
        return
    try:
        if yopish:
            topik = topic_manager.close_task_topic(bot, task_id)
            matn = f"#{task_id} vazifasining topigi yopildi va arxivlandi."
        else:
            topik = database.get_task_telegram_topic(task_id, active_only=True)
            matn = f"#{task_id} vazifasining topigi ochiq qoldi."
            if topik is None:
                matn = f"#{task_id} vazifasiga faol topik topilmadi."
    except (topic_manager.TaskTopicError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vazifa_topigini_yopish")
            matn = "Topik holatini hozir o'zgartirib bo'lmadi. Keyinroq qayta urinib ko'ring."
        else:
            matn = str(xato)
        bot.answer_callback_query(call.id, matn, show_alert=True)
        return

    if topik is not None and topik.get("topic_link"):
        matn += f"\nHavola: {topik['topic_link']}"
    bot.answer_callback_query(call.id, "Bajarildi.")
    try:
        bot.edit_message_reply_markup(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=None,
        )
    except Exception as xato:
        logger.info("Topik tugmasi olib tashlanmadi: xato_turi=%s", type(xato).__name__)
    bot.send_message(call.message.chat.id, matn)


@bot.callback_query_handler(func=lambda call: True)
def tugma_bosilganda(call):
    if call.message is None or getattr(call.message.chat, "type", None) != "private":
        bot.answer_callback_query(
            call.id,
            "Shaxsiy ma'lumotli tugmalar faqat bot bilan shaxsiy chatda ishlaydi.",
            show_alert=True,
        )
        return
    if not ruxsat_bormi(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo'q", show_alert=True)
        return

    if isinstance(call.data, str) and call.data.startswith("cq:"):
        kontent_tasdiq_tugmasini_bosish(call)
        return

    if not isinstance(call.data, str) or "_" not in call.data:
        bot.answer_callback_query(call.id, "Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return

    if call.data.startswith(("tc_", "tk_")):
        prefix, task_id_matni = call.data.split("_", 1)
        if not task_id_matni.isdigit() or int(task_id_matni) < 1:
            bot.answer_callback_query(call.id, "Vazifa ID raqami noto'g'ri.", show_alert=True)
            return
        vazifa_topigi_tugmasi_bosilganda(call, int(task_id_matni), yopish=prefix == "tc")
        return

    if call.data.startswith(("wl_yes_", "wl_no_")):
        sayr_taklifi_tugmasi_bosilganda(call)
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

    if call.data.startswith("kb_"):
        ai_brain_qoralama_tugmasi(call)
        return

    if call.data.startswith("dn_"):
        google_docs_qoralama_tugmasi(call)
        return

    if call.data.startswith("mi_"):
        media_ingest_tugmasi(call)
        return

    if call.data.startswith("ci_"):
        kurs_mundarijasi_tugmasi_bosilganda(call)
        return

    if call.data.startswith("tr_"):
        vosita_tasdiq_tugmasi(call)
        return

    if call.data.startswith("th_"):
        kritik_muddat_tugmasi_bosilganda(call)
        return

    if call.data.startswith(("pc_", "pr_")):
        reja_tugmasi_bosilganda(call)
        return

    if call.data.startswith("yhq_ans_"):
        _yhq_javob_tugmasi_bosilganda(call)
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
    if not shaxsiy_chat_ruxsati_bormi(message):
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


def _manbalar_royxati_matni():
    """Blueprint reestrini va ruxsat holatini egasiga ko'rsatadi."""
    rows = source_digest.manbalarni_korish()
    satrlar = [
        f"Telegram manbalari reestri: {len(rows)} ta yozuv.",
        "Amaldagi holat barcha manbalarda faqat katalog. Telegram postlari olinmaydi.",
        "Ruxsat faqat platforma sharti va kontent egasi manbasi alohida qayd etilgach baholanadi.",
    ]
    for row in rows:
        havola = row["original_url"] or "aniqlanmagan"
        platform_manbasi = row["platform_permission_source"] or "aniqlanmagan"
        kontent_manbasi = row["content_permission_source"] or "aniqlanmagan"
        usul = row["acquisition_method"] or "qayd etilmagan"
        satrlar.extend([
            "",
            f"{row['source_code']} — {row['name']}",
            f"Soha: {row['area']}",
            f"Rejalashtirilgan rejim: {row['monitoring_mode']}",
            f"Maqsad qoidasi: {row['goal_rule']}",
            f"Holat: {row['status']}; platforma sharti: {row['platform_permission_status']}; kontent egasi ruxsati: {row['content_permission_status']}",
            f"Asl havola: {havola}",
            f"Platforma sharti manbasi: {platform_manbasi}",
            f"Kontent egasi ruxsati manbasi: {kontent_manbasi}; olish usuli: {usul}",
            f"Blueprint ma'lumoti tekshirilgan sana: {row['verified_on']}",
        ])
    return "\n".join(satrlar)


@bot.message_handler(commands=["sources"])
def telegram_manbalarini_korsatish(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    try:
        bolaklar = telegram_matnni_bolaklash(_manbalar_royxati_matni())
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "telegram_manbalarini_olish")
        bot.reply_to(message, "Manbalar reestrini hozir o'qib bo'lmadi. Keyinroq urinib ko'ring.")
        return
    for indeks, bolak in enumerate(bolaklar):
        if indeks == 0:
            bot.reply_to(message, bolak)
        else:
            bot.send_message(message.chat.id, bolak)


def _vosita_holati_va_dalili(holat, sana, dalil, nomlar):
    matn = nomlar.get(holat, "noma'lum")
    if sana and dalil:
        return f"{matn} ({sana[:10]}): {dalil}"
    return f"{matn} (sana va dalil hali qayd etilmagan)"


def _vositalar_royxati_matni(domain=None):
    """Vosita reestrini faqat o'qiydi; hech qanday tashqi kodni ishga tushirmaydi."""
    rows = database.get_tools_registry(domain=domain, db_path=database.DB_PATH)
    if not rows:
        if domain:
            return f"{domain} sohasida vosita topilmadi. Qo'shish: /tool_add Soha | nom | HTTPS manba | versiya | platforma"
        return "Vositalar reestri hozircha bo'sh. Qo'shish: /tool_add Soha | nom | HTTPS manba | versiya | platforma"
    satrlar = [
        f"Vositalar reestri: {len(rows)} ta vosita.",
        "Bu ro'yxat faqat saqlangan ma'lumotni ko'rsatadi; hech qanday vositani o'rnatmaydi yoki ishga tushirmaydi.",
    ]
    for row in rows:
        satrlar.extend([
            "",
            f"#{row['id']} {row['tool_name']} | soha: {row['domain']}",
            f"Manba: {row['source_url']}",
            f"Versiya: {row['version']} | Platforma: {row['platform']}",
            "O'rnatish: " + _vosita_holati_va_dalili(
                row["installed_status"], row["installed_checked_at"], row["installed_evidence"],
                {"unknown": "noma'lum", "installed": "o'rnatilgan", "not_installed": "o'rnatilmagan"},
            ),
            "Windows sinovi: " + _vosita_holati_va_dalili(
                row["windows_test_status"], row["windows_tested_at"], row["windows_test_evidence"],
                {"not_tested": "sinalmagan", "passed": "sinovdan o'tgan", "failed": "sinovdan o'tmagan"},
            ),
            "LifeOS aloqasi: " + _vosita_holati_va_dalili(
                row["lifeos_connection_status"], row["lifeos_connection_checked_at"], row["lifeos_connection_evidence"],
                {"not_connected": "ulanmagan", "connected": "ulangan", "failed": "ulanish sinovi muvaffaqiyatsiz"},
            ),
        ])
    return "\n".join(satrlar)


@bot.message_handler(commands=["tools"])
def vositalar_reestrini_korsatish(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    domain = re.sub(
        r"^/tools(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip() or None
    try:
        bolaklar = telegram_matnni_bolaklash(_vositalar_royxati_matni(domain))
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vositalar_reestrini_olish")
        bot.reply_to(message, "Vositalar reestrini hozir o'qib bo'lmadi. Keyinroq urinib ko'ring.")
        return
    for indeks, bolak in enumerate(bolaklar):
        if indeks == 0:
            bot.reply_to(message, bolak)
        else:
            bot.send_message(message.chat.id, bolak)


@bot.message_handler(commands=["tool_add"])
def vositani_reestrga_qoshish(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/tool_add(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [maydon.strip() for maydon in qism.split("|")]
    if len(maydonlar) != 5:
        bot.reply_to(message, "Foydalanish: /tool_add Soha | nom | HTTPS manba | versiya | platforma")
        return
    try:
        row = database.add_tool_registry_entry(
            *maydonlar, created_by=message.from_user.id, db_path=database.DB_PATH
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vositani_reestrga_qoshish")
        bot.reply_to(message, f"Vosita reestrga kiritilmadi: {xato}")
        return
    bot.reply_to(
        message,
        f"Vosita #{row['id']} reestrga kiritildi. Uch holat hozircha tekshirilmagan. "
        f"Dalillarni qayd qilish: /tool_state {row['id']} | o'rnatish/windows/lifeos | holat | dalil",
    )


@bot.message_handler(commands=["tool_state"])
def vosita_holatini_qayd_etish(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/tool_state(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [maydon.strip() for maydon in qism.split("|")]
    if len(maydonlar) != 4 or not maydonlar[0].isdigit():
        bot.reply_to(
            message,
            "Foydalanish: /tool_state ID | o'rnatish/windows/lifeos | holat | dalil",
        )
        return
    guruh = maydonlar[1].casefold()
    guruhlar = {"o'rnatish": "installed", "windows": "windows", "lifeos": "lifeos"}
    holatlar = {
        "installed": {"o'rnatilgan": "installed", "o'rnatilmagan": "not_installed", "noma'lum": "unknown"},
        "windows": {"o'tdi": "passed", "o'tmadi": "failed", "sinalmagan": "not_tested"},
        "lifeos": {"ulangan": "connected", "ulanmagan": "not_connected", "xato": "failed"},
    }
    if guruh not in guruhlar or maydonlar[2].casefold() not in holatlar.get(guruhlar.get(guruh), {}):
        bot.reply_to(
            message,
            "Holat turi o'rnatish, windows yoki lifeos bo'lsin. Holatlar: o'rnatilgan/o'rnatilmagan/noma'lum; "
            "o'tdi/o'tmadi/sinalmagan; ulangan/ulanmagan/xato.",
        )
        return
    try:
        row = database.update_tool_registry_state(
            int(maydonlar[0]),
            guruhlar[guruh],
            holatlar[guruhlar[guruh]][maydonlar[2].casefold()],
            maydonlar[3],
            updated_by=message.from_user.id,
            db_path=database.DB_PATH,
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vosita_holatini_qayd_etish")
        bot.reply_to(message, f"Vosita holati qayd etilmadi: {xato}")
        return
    if row is None:
        bot.reply_to(message, "Bunday ID li vosita topilmadi.")
        return
    bot.reply_to(message, f"Vosita #{row['id']} uchun {guruh} holati, sana va dalil qayd etildi. Tashqi kod ishga tushirilmadi.")


def _vosita_tasdiq_klaviaturasi(action_id):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("Tasdiqlash", callback_data=f"tr_yes_{action_id}"),
        InlineKeyboardButton("Rad etish", callback_data=f"tr_no_{action_id}"),
    )
    return klaviatura


@bot.message_handler(commands=["tool_request"])
def vosita_amali_uchun_tasdiq_sorash(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/tool_request(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [maydon.strip() for maydon in qism.split("|")]
    if len(maydonlar) != 3 or not maydonlar[0].isdigit():
        bot.reply_to(message, "Foydalanish: /tool_request ID | o'rnatish/ishga_tushirish | kutilayotgan o'zgarish")
        return
    amallar = {"o'rnatish": "install", "ishga_tushirish": "run"}
    amal = amallar.get(maydonlar[1].casefold())
    if amal is None:
        bot.reply_to(message, "Amal o'rnatish yoki ishga_tushirish bo'lishi kerak.")
        return
    try:
        request = database.create_tool_action_request(
            int(maydonlar[0]), amal, maydonlar[2], message.from_user.id,
            db_path=database.DB_PATH,
        )
        tool = database.get_tool_registry_entry(int(maydonlar[0]), db_path=database.DB_PATH)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vosita_amali_tasdigini_sorash")
        bot.reply_to(message, f"Vosita so'rovi tayyorlanmadi: {xato}")
        return
    if request is None or tool is None:
        bot.reply_to(message, "Bunday ID li vosita topilmadi.")
        return
    if request["requested_by"] != message.from_user.id:
        bot.reply_to(message, "Bu vositada boshqa kutilayotgan so'rov bor.")
        return
    amal_nomi = "o'rnatish" if request["action_type"] == "install" else "ishga tushirish"
    takror_eslatmasi = " Bu vosita uchun avvalgi kutilayotgan so'rov ko'rsatildi." if request.get("already_pending") else ""
    bot.reply_to(
        message,
        f"Vosita: {tool['tool_name']} (#{tool['id']})\n"
        f"Amal: {amal_nomi}\nManba: {request['source_url']}\n"
        f"Kutilayotgan o'zgarish: {request['expected_change']}\n\n"
        "Tasdiqlash faqat ruxsat qarorini qayd qiladi. O'rnatish yoki ishga tushirish avtomatik bajarilmaydi."
        f"{takror_eslatmasi}",
        reply_markup=_vosita_tasdiq_klaviaturasi(request["action_id"]),
    )


def vosita_tasdiq_tugmasi(call):
    xabar = getattr(call, "message", None)
    if (
        xabar is None or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id or not eslatma_egasimi(call.from_user.id)
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"yes", "no"}:
        bot.answer_callback_query(call.id, "Tasdiq tugmasi yaroqsiz.", show_alert=True)
        return
    try:
        oldingi = database.get_tool_action_request(qismlar[2], db_path=database.DB_PATH)
        if oldingi is None:
            bot.answer_callback_query(call.id, "Vosita so'rovi topilmadi.", show_alert=True)
            return
        if oldingi["requested_by"] != call.from_user.id:
            bot.answer_callback_query(call.id, "Bu so'rovni faqat uni boshlagan ega hal qiladi.", show_alert=True)
            return
        request = database.decide_tool_action_request(
            qismlar[2], call.from_user.id, qismlar[1] == "yes", db_path=database.DB_PATH
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vosita_amali_tasdigini_qayd_etish")
        bot.answer_callback_query(call.id, "Qarorni qayd etib bo'lmadi. Reestr holatini tekshiring.", show_alert=True)
        return
    if request is None:
        bot.answer_callback_query(call.id, "Vosita so'rovi topilmadi.", show_alert=True)
        return
    if request["status"] == "approved":
        matn = "Tasdiq qayd qilindi. Tashqi amal ishga tushirilmadi."
    else:
        matn = "So'rov rad etildi. Tashqi amal bajarilmadi."
    bot.answer_callback_query(call.id, "Qaror saqlandi.")
    try:
        bot.edit_message_reply_markup(
            chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None
        )
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "vosita_tasdiq_tugmasini_yopish")
    bot.send_message(xabar.chat.id, matn)


@bot.message_handler(commands=["digest"])
def dayjestni_korsatish(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(r"^/digest(?:@\w+)?(?:\s+|$)", "", message.text or "", count=1, flags=re.IGNORECASE).strip().lower()
    turlar = {"grant": "grant", "reklama": "ad", "ad": "ad", "yangilik": "news", "news": "news"}
    if qism in {"", "grant"}:
        item_type = "grant"
        sarlavha = "Ruxsatli grantlar dayjesti"
    elif qism in {"barchasi", "all"}:
        item_type = None
        sarlavha = "Ruxsatli e'lonlar dayjesti"
    elif qism in turlar:
        item_type = turlar[qism]
        sarlavha = f"Ruxsatli dayjest: {item_type}"
    else:
        bot.reply_to(message, "Filtr: /digest grant, /digest reklama, /digest yangilik yoki /digest barchasi.")
        return
    try:
        rows = source_digest.dayjestni_korish(item_type=item_type, limit=50)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "dayjestni_olish")
        bot.reply_to(message, "Dayjestni hozir o'qib bo'lmadi. Keyinroq urinib ko'ring.")
        return
    if not rows:
        bot.reply_to(message, f"{sarlavha}: hozircha yozuv yo'q.")
        return
    satrlar = [sarlavha]
    for row in rows:
        elon_sanasi = row["published_date"] or "ko‘rsatilmagan"
        muddat = row["deadline"] or "ko‘rsatilmagan"
        satrlar.extend([
            "",
            f"{row['title']} ({row['item_type']})",
            f"Nashriyot: {row['publisher']}",
            f"Asl havola: {row['original_url']}",
            f"E'lon sanasi: {elon_sanasi}",
            f"Muddat: {muddat}",
            f"Ahamiyati: {row['importance_reason']}",
        ])
        if row["summary"]:
            satrlar.append(f"Qisqa mazmun: {row['summary']}")
    for indeks, bolak in enumerate(telegram_matnni_bolaklash("\n".join(satrlar))):
        if indeks == 0:
            bot.reply_to(message, bolak)
        else:
            bot.send_message(message.chat.id, bolak)


@bot.message_handler(commands=["digest_import"])
def dayjest_importini_boshlash(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    rozilik = re.sub(
        r"^/digest_import(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip().casefold()
    if rozilik != "ruxsat":
        bot.reply_to(
            message,
            "Importni boshlash uchun /digest_import ruxsat deb yuboring. "
            "Bu bilan faqat foydalanishga haqli bo'lgan rasmiy sahifa, rasmiy tasma "
            "yoki o'zingiz bergan fayl metama'lumotini qayta ishlashga rozilik bildirasiz. "
            "Telegram postlarini yig'ish va AI ga yuborish bu oqimda yo'q.",
        )
        return
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_SOURCE_IMPORTS_LOCK:
        PENDING_SOURCE_IMPORTS.add(pending_key)
    bot.reply_to(
        message,
        "Endi 1 megabaytgacha bo'lgan JSON faylni yuboring. Faylda rasmiy manba, "
        "platforma sharti, kontent egasi ruxsati, olish usuli va e'lonlar bo'lsin. "
        "Fayl avtomatik AI ga yuborilmaydi. Bekor qilish uchun /cancel yuboring.",
    )


def _kurs_mundarijasi_klaviaturasi(draft_id):
    tugmalar = InlineKeyboardMarkup(row_width=2)
    tugmalar.add(
        InlineKeyboardButton("Tasdiqlash va Brain ga qo'shish", callback_data=f"ci_confirm_{draft_id}"),
        InlineKeyboardButton("Bekor qilish", callback_data=f"ci_cancel_{draft_id}"),
    )
    return tugmalar


def _kurs_mundarijasi_matni(draft):
    darslar = json.loads(draft["lesson_payload_json"])
    satrlar = [
        "Mahalliy kurs mundarijasi qoralamasi",
        f"Manba kodi: {draft['source_code']}",
        f"Kurs: {draft['course_name']}",
        f"Ruxsatli darslar soni: {len(darslar)}",
    ]
    for indeks, dars in enumerate(darslar, start=1):
        satrlar.extend([
            "",
            f"{indeks}. {dars['module_name']} — {dars['lesson_number']}-dars: {dars['lesson_title']}",
        ])
        if dars.get("lesson_summary"):
            satrlar.append(f"   Izoh: {dars['lesson_summary']}")
        for material in dars["materials"]:
            satrlar.extend([
                f"   Fayl ({material['material_type']}): {material['local_path']}",
                f"   Asl manba: {material['original_source']}",
            ])
    if draft["excluded_material_count"]:
        satrlar.extend([
            "",
            f"Ruxsati aniqlanmagan yoki rad etilgan fayllar: {draft['excluded_material_count']} ta.",
            "Ular katalogda qoladi va Brain ga kiritilmaydi.",
        ])
    satrlar.extend([
        "",
        "Tasdiqlash har bir dars uchun takrorlanmaydigan AI Brain tuguni va asl fayl manbalari bilan bog'lanish yaratadi.",
        "Fayl mazmuni AI ga yuborilmaydi. Tasdiqlashdan oldin manba fayllari qayta tekshiriladi.",
    ])
    return "\n".join(satrlar)


def _kurs_mundarijasi_qoralamasini_yuborish(chat_id, draft):
    bolaklar = telegram_matnni_bolaklash(_kurs_mundarijasi_matni(draft))
    oxirgi = None
    for indeks, bolak in enumerate(bolaklar):
        tugma = _kurs_mundarijasi_klaviaturasi(draft["draft_id"]) if indeks == len(bolaklar) - 1 else None
        if indeks == 0:
            oxirgi = bot.send_message(chat_id, bolak, reply_markup=tugma)
        else:
            oxirgi = bot.send_message(chat_id, bolak, reply_markup=tugma)
    return oxirgi


@bot.message_handler(commands=["ingest_channel"])
def kurs_mundarijasini_boshlash(message):
    if not _manbalar_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/ingest_channel(?:@\w+)?(?:\s+|$)", "", message.text or "",
        count=1, flags=re.IGNORECASE,
    ).strip()
    maydonlar = [q.strip() for q in qism.split("|", 1)]
    if not maydonlar or not maydonlar[0]:
        bot.reply_to(message, "Foydalanish: /ingest_channel SRC-16 yoki /ingest_channel SRC-16 | Kurs nomi")
        return
    code = maydonlar[0].upper()
    tanlangan_kurs = maydonlar[1] if len(maydonlar) == 2 and maydonlar[1] else None
    try:
        natija = course_catalog.prepare_channel_draft(
            code,
            created_by=message.from_user.id,
            course_name=tanlangan_kurs,
            db_path=database.DB_PATH,
        )
    except (course_catalog.CourseCatalogError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "mahalliy_kurs_mundarijasini_tayyorlash")
        bot.reply_to(message, f"Mundarija qoralamasi tayyorlanmadi: {xato}")
        return
    if natija.get("courses") and len(natija["courses"]) > 1 and tanlangan_kurs is None:
        tanlov = "\n".join(f"- {nom}" for nom in natija["courses"])
        bot.reply_to(
            message,
            f"{code} uchun bir nechta mahalliy kurs topildi:\n{tanlov}\n"
            f"Bittasini tanlang: /ingest_channel {code} | Kurs nomi",
        )
        return
    draft = natija.get("draft")
    if draft is None:
        excluded = natija.get("excluded_material_count", 0)
        if excluded:
            bot.reply_to(
                message,
                f"Ruxsatli material topilmadi. {excluded} ta ruxsati aniqlanmagan yoki rad etilgan fayl katalogda qoldi. "
                "Ruxsat dalili va olish usuli qayd etilgach buyruqni qayta yuboring.",
            )
        else:
            bot.reply_to(message, "Bu kurs uchun faqat katalog holatidagi materiallar topildi; Brain ga hech narsa yozilmadi.")
        return
    try:
        _kurs_mundarijasi_qoralamasini_yuborish(message.chat.id, draft)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "kurs_mundarijasi_qoralamasini_yuborish")
        bot.reply_to(message, f"Qoralama bazada saqlandi. Qoralama ID si: {draft['draft_id']}.")


def kurs_mundarijasi_tugmasi_bosilganda(call):
    xabar = getattr(call, "message", None)
    if (
        xabar is None
        or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id
        or not eslatma_egasimi(call.from_user.id)
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"confirm", "cancel"}:
        bot.answer_callback_query(call.id, "Kurs mundarijasi tugmasi yaroqsiz.", show_alert=True)
        return
    amal, draft_id = qismlar[1], qismlar[2]
    try:
        if amal == "cancel":
            draft = database.cancel_course_ingest_draft(
                draft_id, confirmed_by=call.from_user.id, db_path=database.DB_PATH
            )
            if draft is None or draft["status"] != "cancelled":
                bot.answer_callback_query(call.id, "Qoralamani bekor qilib bo'lmadi.", show_alert=True)
                return
            bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
            yakun = "Kurs mundarijasi bekor qilindi. Bilimlar bazasi o'zgarmadi."
        else:
            natija = course_catalog.confirm_draft(
                draft_id,
                confirmed_by=call.from_user.id,
                db_path=database.DB_PATH,
            )
            if natija["already_confirmed"]:
                bot.answer_callback_query(call.id, "Bu mundarija avval tasdiqlangan edi.")
            else:
                bot.answer_callback_query(call.id, "Kurs mundarijasi tasdiqlandi.")
            darslar = natija["nodes"]
            nomlar = "\n".join(f"- {dars['name']} (ID {dars['id']})" for dars in darslar)
            brain_sozi = darslar[0]["name"] if darslar else "dars nomi"
            yakun = (
                f"{len(darslar)} ta dars AI Brain ga manba bog'lanishlari bilan saqlandi.\n"
                f"{nomlar}\n\nQidirish: /brain {brain_sozi}"
            )
        try:
            bot.edit_message_reply_markup(
                chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "kurs_mundarijasi_tugmalarini_olib_tashlash")
        bot.send_message(xabar.chat.id, yakun)
    except (course_catalog.CourseCatalogError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "kurs_mundarijasi_tasdig'i")
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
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
    kalit = (message.chat.id, message.from_user.id)
    with PENDING_SOURCE_IMPORTS_LOCK:
        manba_importi_kutilmoqda = kalit in PENDING_SOURCE_IMPORTS
    if manba_importi_kutilmoqda:
        if not _manbalar_egasiga_ruxsat_bormi(message):
            return
        hujjat = getattr(message, "document", None)
        fayl_nomi = getattr(hujjat, "file_name", "") if hujjat else ""
        fayl_hajmi = getattr(hujjat, "file_size", None) if hujjat else None
        if not fayl_nomi.lower().endswith(".json"):
            bot.reply_to(message, "Faqat .json fayl yuboring. Importni /cancel bilan bekor qilishingiz mumkin.")
            return
        if (
            isinstance(fayl_hajmi, bool)
            or not isinstance(fayl_hajmi, int)
            or not 1 <= fayl_hajmi <= source_digest.ENG_KATTA_FAYL
        ):
            bot.reply_to(message, "Fayl hajmi 1 baytdan 1 megabaytgacha bo'lishi kerak.")
            return
        with PENDING_SOURCE_IMPORTS_LOCK:
            if kalit not in PENDING_SOURCE_IMPORTS:
                bot.reply_to(message, "Dayjest importi bekor qilingan.")
                return
            PENDING_SOURCE_IMPORTS.discard(kalit)
        try:
            fayl = bot.get_file(hujjat.file_id)
            fayl_baytlari = bot.download_file(fayl.file_path)
            if len(fayl_baytlari) != fayl_hajmi:
                raise source_digest.SourceDigestError("Yuklangan JSON fayl hajmi mos kelmadi.")
            natija = source_digest.json_faylni_import_qilish(
                fayl_baytlari,
                confirmed_by=message.from_user.id,
                db_path=database.DB_PATH,
            )
        except source_digest.SourceDigestError as xato:
            bot.reply_to(message, f"Dayjest import qilinmadi: {xato}")
            return
        except database.DatabaseError as xato:
            baza_xatosini_qayd_et(xato, "dayjest_fayl_importi")
            bot.reply_to(message, "Dayjest bazaga yozilmadi. Avvalgi ma'lumot va o'qish belgisi saqlandi.")
            return
        except Exception as xato:
            logger.warning("Dayjest importida xato: xato_turi=%s", type(xato).__name__)
            bot.reply_to(message, "Faylni hozir import qilib bo'lmadi. /digest_import ruxsat bilan qayta boshlang.")
            return
        bot.reply_to(
            message,
            "Ruxsatli dayjest import qilindi. "
            f"Yangi: {natija['added']}; yangilangan: {natija['updated']}; "
            f"o'zgarmagan: {natija['unchanged']}. "
            "Takror importda e'lon ID si bo'yicha dublikat yaratilmaydi. "
            "Natijani /digest grant bilan ko'ring.",
        )
        return

    if not akademik_egasiga_ruxsat_bormi(message):
        return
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


def _ai_brain_egasiga_ruxsat_bormi(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return False
    if (
        getattr(message.chat, "type", None) != "private"
        or message.chat.id != message.from_user.id
    ):
        bot.reply_to(message, "AI Brain faqat egasining shaxsiy chatida ishlaydi.")
        return False
    return True


def _brain_qoralama_klaviaturasi(token):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("Tasdiqlab saqlash", callback_data=f"kb_save_{token}"),
        InlineKeyboardButton("Bekor qilish", callback_data=f"kb_cancel_{token}"),
    )
    return klaviatura


def _brain_qoralama_xabarini_yuborish(message, matn, token):
    bolaklar = telegram_matnni_bolaklash(matn)
    yuborilgan = None
    for indeks, bolak in enumerate(bolaklar):
        tugma = _brain_qoralama_klaviaturasi(token) if indeks == len(bolaklar) - 1 else None
        if indeks == 0:
            yuborilgan = bot.reply_to(message, bolak, reply_markup=tugma)
        else:
            yuborilgan = bot.send_message(message.chat.id, bolak, reply_markup=tugma)
    return yuborilgan


def _brain_qoralamasini_bekor_qilish(message, token=None, javob_berilsin=True):
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_BRAIN_DRAFTS_LOCK:
        qoralama = PENDING_BRAIN_DRAFTS.get(pending_key)
        if qoralama is None or (token is not None and qoralama.get("token") != token):
            bekor_qilindi = False
            xabar_id = None
        elif qoralama.get("holat") == "saqlanmoqda":
            bekor_qilindi = None
            xabar_id = None
        else:
            PENDING_BRAIN_DRAFTS.pop(pending_key, None)
            bekor_qilindi = True
            xabar_id = qoralama.get("preview_message_id")

    if bekor_qilindi is None:
        if javob_berilsin:
            bot.reply_to(message, "Bilim tuguni tasdiqlanib saqlanmoqda. Biroz kuting.")
        return False
    if not bekor_qilindi:
        if javob_berilsin:
            bot.reply_to(message, "Bekor qilinadigan AI Brain qoralamasi topilmadi.")
        return False
    if xabar_id is not None:
        try:
            bot.edit_message_reply_markup(
                chat_id=message.chat.id, message_id=xabar_id, reply_markup=None
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "bilim_qoralama_tugmalarini_olib_tashlash")
    if javob_berilsin:
        bot.reply_to(message, "Bilim tuguni qoralamasi bekor qilindi. Bazaga yozilmadi.")
    return True


def ai_brain_izohini_qabul_qilish(message, token):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_BRAIN_DRAFTS_LOCK:
        qoralama = PENDING_BRAIN_DRAFTS.get(pending_key)
        if qoralama is None or qoralama.get("token") != token:
            bot.reply_to(message, "Bu bilim qoralamasi eskirgan. /learn bilan yangisini boshlang.")
            return

    matn = (message.text or "").strip()
    if matn.casefold() == "/cancel":
        _brain_qoralamasini_bekor_qilish(message, token=token)
        return
    if not matn or matn.startswith("/"):
        bot.reply_to(message, "Izohni oddiy matn bilan yuboring. Bekor qilish uchun /cancel yozing.")
        bot.register_next_step_handler(message, ai_brain_izohini_qabul_qilish, token)
        return
    if len(matn) > 8000:
        bot.reply_to(message, "Izoh 8000 belgidan oshmasligi kerak. Qisqartirib qayta yuboring.")
        bot.register_next_step_handler(message, ai_brain_izohini_qabul_qilish, token)
        return

    with PENDING_BRAIN_DRAFTS_LOCK:
        qoralama = PENDING_BRAIN_DRAFTS.get(pending_key)
        if qoralama is None or qoralama.get("token") != token:
            bot.reply_to(message, "Bu bilim qoralamasi eskirgan. /learn bilan yangisini boshlang.")
            return
        qoralama.update({"description": matn, "holat": "tayyor"})
        nusxa = dict(qoralama)

    korik = (
        "AI Brain yozuvi qoralamasi\n"
        f"Fan: {nusxa['subject']}\n"
        f"Tushuncha: {nusxa['name']}\n"
        f"Manba: {nusxa['source']}\n\n"
        f"Izoh:\n{nusxa['description']}\n\n"
        "Ko'rib chiqing. Yozuv faqat tasdiqlash tugmasi bosilganda saqlanadi."
    )
    try:
        yuborilgan = _brain_qoralama_xabarini_yuborish(message, korik, token)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "bilim_qoralamasini_yuborish")
        with PENDING_BRAIN_DRAFTS_LOCK:
            joriy = PENDING_BRAIN_DRAFTS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        bot.reply_to(message, "Qoralamani ko'rsatib bo'lmadi. /cancel qiling yoki keyinroq urinib ko'ring.")
        return
    with PENDING_BRAIN_DRAFTS_LOCK:
        joriy = PENDING_BRAIN_DRAFTS.get(pending_key)
        if joriy and joriy.get("token") == token:
            joriy["preview_message_id"] = getattr(yuborilgan, "message_id", None)


@bot.message_handler(commands=["learn"])
def ai_brain_oqishni_boshlash(message):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/learn(?:@\w+)?(?:\s+|$)",
        "",
        message.text or "",
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    maydonlar = [maydon.strip() for maydon in qism.split("|")]
    if len(maydonlar) != 3 or any(not maydon for maydon in maydonlar):
        bot.reply_to(message, "Foydalanish: /learn Fan | Tushuncha | Manba")
        return
    subject, name, source = maydonlar
    if len(subject) > 200 or len(name) > 200 or len(source) > 500:
        bot.reply_to(message, "Fan yoki tushuncha 200, manba esa 500 belgidan oshmasligi kerak.")
        return

    pending_key = (message.chat.id, message.from_user.id)
    with PENDING_BRAIN_DRAFTS_LOCK:
        if pending_key in PENDING_BRAIN_DRAFTS:
            bot.reply_to(message, "Oldingi AI Brain qoralamasi bor. Uni tasdiqlang yoki /cancel yuboring.")
            return
        token = uuid.uuid4().hex[:12]
        PENDING_BRAIN_DRAFTS[pending_key] = {
            "subject": subject,
            "name": name,
            "source": source,
            "description": None,
            "token": token,
            "holat": "izoh_kutilmoqda",
            "preview_message_id": None,
        }
    sorov = bot.reply_to(
        message,
        f"{name} tushunchasi uchun izohni yuboring. Fan: {subject}. Manba: {source}.\n"
        "Bekor qilish uchun /cancel yozing.",
    )
    bot.register_next_step_handler(sorov, ai_brain_izohini_qabul_qilish, token)


def ai_brain_qoralama_tugmasi(call):
    xabar = getattr(call, "message", None)
    if (
        not eslatma_egasimi(call.from_user.id)
        or xabar is None
        or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"save", "cancel"}:
        bot.answer_callback_query(call.id, "AI Brain tugmasi yaroqsiz.", show_alert=True)
        return
    amal, token = qismlar[1], qismlar[2]
    pending_key = (xabar.chat.id, call.from_user.id)
    with PENDING_BRAIN_DRAFTS_LOCK:
        qoralama = PENDING_BRAIN_DRAFTS.get(pending_key)
        if not qoralama or qoralama.get("token") != token:
            bot.answer_callback_query(call.id, "Bu qoralama eskirgan. /learn bilan yangisini boshlang.", show_alert=True)
            return
        if qoralama.get("holat") != "tayyor":
            bot.answer_callback_query(call.id, "Qoralama hozir tayyor emas.", show_alert=True)
            return
        if amal == "cancel":
            PENDING_BRAIN_DRAFTS.pop(pending_key, None)
            yozuv = None
        else:
            qoralama["holat"] = "saqlanmoqda"
            yozuv = dict(qoralama)

    if amal == "cancel":
        try:
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "bilim_qoralamasini_bekor_qilish")
        bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
        bot.send_message(xabar.chat.id, "Bilim tuguni saqlanmadi.")
        return

    try:
        tugun = ai_brain.save_approved_knowledge(
            name=yozuv["name"],
            description=yozuv["description"],
            subject=yozuv["subject"],
            source=yozuv["source"],
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "bilim_tugunini_saqlash")
        with PENDING_BRAIN_DRAFTS_LOCK:
            joriy = PENDING_BRAIN_DRAFTS.get(pending_key)
            if joriy and joriy.get("token") == token:
                joriy["holat"] = "tayyor"
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
        return
    with PENDING_BRAIN_DRAFTS_LOCK:
        joriy = PENDING_BRAIN_DRAFTS.get(pending_key)
        if joriy and joriy.get("token") == token:
            PENDING_BRAIN_DRAFTS.pop(pending_key, None)
    try:
        bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "bilim_tasdiqlash_tugmalarini_olib_tashlash")
    bot.answer_callback_query(call.id, "Tushuncha tasdiqlandi.")
    bot.send_message(xabar.chat.id, f"Bilim tuguni saqlandi. ID: {tugun['id']}.")


@bot.message_handler(commands=["brain"])
def ai_brain_qidirish(message):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    qism = re.sub(
        r"^/brain(?:@\w+)?(?:\s+|$)",
        "",
        message.text or "",
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if not qism:
        bot.reply_to(
            message,
            "Foydalanish: /brain qidiruv so'zi yoki /brain link ID | ID | aloqa",
        )
        return
    if qism.casefold().startswith("link "):
        maydonlar = [maydon.strip() for maydon in qism[5:].split("|")]
        if len(maydonlar) not in {2, 3} or not maydonlar[0].isdigit() or not maydonlar[1].isdigit():
            bot.reply_to(message, "Foydalanish: /brain link 1 | 2 | bog'liq")
            return
        aloqa = maydonlar[2] if len(maydonlar) == 3 and maydonlar[2] else "aloqa"
        try:
            boglanish = ai_brain.link_concepts(int(maydonlar[0]), int(maydonlar[1]), aloqa)
            if boglanish is None:
                bot.reply_to(message, "Berilgan ID lardan biri bilimlar bazasida topilmadi.")
                return
            birinchi = database.get_knowledge_node(int(maydonlar[0]))
            ikkinchi = database.get_knowledge_node(int(maydonlar[1]))
        except (database.DatabaseError, ValueError) as xato:
            _akademik_xatoni_yuborish(message, xato, "bilim_tugunlarini_boglash")
            return
        bot.reply_to(
            message,
            f"Bog'lanish saqlandi: {birinchi['name']} — {aloqa} — {ikkinchi['name']}.",
        )
        return

    try:
        natijalar = ai_brain.search_knowledge(qism)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "bilimlar_bazasidan_qidirish")
        return
    if not natijalar:
        bot.reply_to(message, "Bilimlar bazasida mos tushuncha topilmadi.")
        return
    qatorlar = [f"AI Brain qidiruvi: {qism} | Topildi: {len(natijalar)} ta"]
    for tugun in natijalar:
        qatorlar.extend(
            [
                "",
                f"#{tugun['id']} {tugun['name']} | Fan: {tugun['subject']}",
                f"Izoh: {tugun['description']}",
                f"Manba: {tugun['source']}",
            ]
        )
        if tugun.get("course_sources"):
            qatorlar.append("Kursning asl manbalari:")
            qatorlar.extend(
                f"- {manba['source_code']} | {manba['course_name']} | "
                f"{manba['module_name']} | {manba['lesson_number']}-dars | "
                f"{manba['material_type']} | {manba['original_source']} | "
                f"mahalliy fayl: data/course_vault/{manba['local_path']}"
                for manba in tugun["course_sources"]
            )
        if tugun["related_nodes"]:
            qatorlar.append("Bog'langan tushunchalar:")
            qatorlar.extend(
                f"- #{aloqa['id']} {aloqa['name']} | {aloqa['subject']} | {aloqa['relation']}"
                for aloqa in tugun["related_nodes"]
            )
        else:
            qatorlar.append("Bog'langan tushunchalar: hozircha yo'q.")
    _akademik_xabarni_yuborish(message, "\n".join(qatorlar))


def _takrorlash_javob_klaviaturasi(node_id, review_id):
    klaviatura = InlineKeyboardMarkup(row_width=1)
    klaviatura.add(
        InlineKeyboardButton(
            "Javobni ko'rsatish",
            callback_data=f"kr_show_{node_id}_{review_id}",
        )
    )
    return klaviatura


def _takrorlash_baho_klaviaturasi(node_id, review_id):
    klaviatura = InlineKeyboardMarkup(row_width=1)
    klaviatura.add(
        InlineKeyboardButton(
            "✅ To'g'ri esladim",
            callback_data=f"kr_rate_{node_id}_{review_id}_1",
        ),
        InlineKeyboardButton(
            "❌ Xato, ertaga qaytar",
            callback_data=f"kr_rate_{node_id}_{review_id}_0",
        ),
    )
    return klaviatura


@bot.message_handler(commands=["recall"])
def takrorlashni_boshlash(message):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    try:
        mavzular = ai_brain.due_for_recall(limit=3)
    except (database.DatabaseError, ValueError) as xato:
        _akademik_xatoni_yuborish(message, xato, "bugungi_takrorlash_mavzularini_olish")
        return
    if not mavzular:
        bot.reply_to(message, "Bugun takrorlash vaqti kelgan mavzu yo'q.")
        return

    jami = len(mavzular)
    for indeks, mavzu in enumerate(mavzular, start=1):
        review_id = uuid.uuid4().hex
        matn = (
            f"Takrorlash {indeks}/{jami}\n"
            f"Tushuncha: {mavzu['name']}\n"
            f"Fan: {mavzu['subject']}\n"
            f"Manba: {mavzu['source']}\n"
            f"Navbatdagi sana: {mavzu['next_review_date']}\n\n"
            "Avval izohni yoddan ayting. Keyin javobni ochib, o'zingizni baholang."
        )
        bot.send_message(
            message.chat.id,
            matn,
            reply_markup=_takrorlash_javob_klaviaturasi(mavzu["id"], review_id),
        )


@bot.callback_query_handler(func=lambda call: getattr(call, "data", "").startswith("kr_"))
def takrorlash_javobini_belgilash(call):
    xabar = getattr(call, "message", None)
    if (
        not eslatma_egasimi(call.from_user.id)
        or xabar is None
        or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return

    qismlar = call.data.split("_")
    if (
        len(qismlar) not in {4, 5}
        or qismlar[0] != "kr"
        or qismlar[1] not in {"show", "rate"}
        or not qismlar[2].isdigit()
        or not re.fullmatch(r"[0-9a-f]{32}", qismlar[3])
        or (qismlar[1] == "show" and len(qismlar) != 4)
        or (qismlar[1] == "rate" and (len(qismlar) != 5 or qismlar[4] not in {"0", "1"}))
    ):
        bot.answer_callback_query(call.id, "Takrorlash tugmasi yaroqsiz.", show_alert=True)
        return

    node_id = int(qismlar[2])
    review_id = qismlar[3]
    if qismlar[1] == "show":
        try:
            mavzu = database.get_knowledge_node(node_id, db_path=database.DB_PATH)
        except (database.DatabaseError, ValueError) as xato:
            baza_xatosini_qayd_et(xato, "takrorlash_javobini_olish")
            bot.answer_callback_query(call.id, "Javobni hozir olib bo'lmadi.", show_alert=True)
            return
        if mavzu is None:
            bot.answer_callback_query(call.id, "Bilim mavzusi o'chirilgan yoki topilmadi.", show_alert=True)
            return
        try:
            bot.edit_message_reply_markup(
                chat_id=xabar.chat.id,
                message_id=xabar.message_id,
                reply_markup=None,
            )
        except ApiTelegramException as telegram_xatosi:
            telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "takrorlash_javob_tugmasini_yangilash")
        javob = f"Javob:\n{mavzu['description']}\n\nO'zingizni baholang:"
        bolaklar = telegram_matnni_bolaklash(javob, limit=TELEGRAM_XABAR_ENG_KATTA)
        for indeks, bolak in enumerate(bolaklar):
            reply_markup = (
                _takrorlash_baho_klaviaturasi(node_id, review_id)
                if indeks == len(bolaklar) - 1 else None
            )
            bot.send_message(xabar.chat.id, bolak, reply_markup=reply_markup)
        bot.answer_callback_query(call.id, "Javob ko'rsatildi.")
        return

    answered_correctly = qismlar[4] == "1"
    try:
        natija = ai_brain.record_recall_result(
            review_id=review_id,
            node_id=node_id,
            answered_correctly=answered_correctly,
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "takrorlash_javobini_saqlash")
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
        return

    try:
        bot.edit_message_reply_markup(
            chat_id=xabar.chat.id,
            message_id=xabar.message_id,
            reply_markup=None,
        )
    except ApiTelegramException as telegram_xatosi:
        telegramdagi_reja_xatosini_qayd_et(telegram_xatosi, "takrorlash_baho_tugmalarini_yangilash")
    if natija["already_recorded"]:
        javob_matni = (
            f"Bu javob oldin qayd etilgan; hisoblagich o'zgarmadi. "
            f"Keyingi takrorlash: {natija['next_review_date']}."
        )
    elif answered_correctly:
        javob_matni = (
            f"To'g'ri javob qayd etildi. Keyingi takrorlash: "
            f"{natija['next_review_date']} sanasida."
        )
    else:
        javob_matni = (
            f"Xato javob qayd etildi. Mavzu ertaga, {natija['next_review_date']} sanasida qaytariladi."
        )
    bot.answer_callback_query(call.id, "Javob qayd etildi.")
    bot.send_message(xabar.chat.id, javob_matni)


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
        BotCommand("mutolaa", "Kitob, sahifa yoki mutolaa daqiqasini qayd etish"),
        BotCommand("salomatlik", "Sport, charchoq va ixtiyoriy ekran vaqtini qayd etish"),
        BotCommand("lang", "Ingliz, nemis va rus tili hisoboti"),
        BotCommand("wat", "Germaniya 2027 Work and Travel keyingi qadami"),
        BotCommand("wat_add", "Work and Travel bosqichini kiritish"),
        BotCommand("wat_tekshir", "Dastur manbasini va sanasini qayd etish"),
        BotCommand("wat_yop", "Tekshirilgan bosqichni tugallash"),
        BotCommand("wat_xat", "Ish beruvchiga xat qoralamasi"),
        BotCommand("logistics", "Trucking Courses modullari va progress"),
        BotCommand("logistics_add", "Logistika moduli va tugash sanasi"),
        BotCommand("logistics_done", "Logistika modulini tugallash"),
        BotCommand("logistics_terms", "En yoki de lug'at kartalarini modulga bog'lash"),
        BotCommand("yhq_quiz", "Manbali YHQ savollar sinovi"),
        BotCommand("post_queue", "Kontent nashr navbati"),
        BotCommand("post_check", "Noaniq post natijasini egasi tekshiradi"),
        BotCommand("post_retry", "Tekshirilgan postni qayta yuborish"),
        BotCommand("media", "Ruxsatli manbadan Fiscaluxe qoralamalari"),
        BotCommand("media_holat", "Uch platforma qoralama holatini ko'rish"),
        BotCommand("uslub_namuna", "Bayzak0f ovoz kartasi uchun namuna yuborish"),
        BotCommand("uslub", "Bayzak0f umumiy ovoz kartasini ko'rish"),
        BotCommand("uslub_tozalash", "Bayzak0f ovoz kartasi va namunalarni o'chirish"),
        BotCommand("post", "Bayzak0f g'oyasidan shaxsiy qoralama"),
        BotCommand("post_draft", "Tasdiq uchun nashr qoralamasi"),
        BotCommand("post_edit", "Qoralama matni, manzili yoki vaqtini yangilash"),
        BotCommand("content_calendar", "Haftalik nashr va tayyorlov kalendari"),
        BotCommand("media_budget", "Haftalik media tayyorlov daqiqasini belgilash"),
        BotCommand("media_prepare", "Tayyorlovni darsdan bo'sh vaqtga qo'yish"),
        BotCommand("content_move", "Nashr vaqtini ko'chirish va qayta tasdiqlash"),
        BotCommand("hisobot_kunlik", "Manbali kunlik hisobot qoralamasi"),
        BotCommand("hisobot_haftalik", "Tasdiqlangan tahlildan haftalik qoralama"),
        BotCommand("hisobot_nashr", "Tasdiqlangan postni sinov kanaliga yuborish"),
        BotCommand("dfx_demo", "Dominant FX demo qoralamasini tayyorlash"),
        BotCommand("vip_add", "VIP obuna muddatini qayd etish"),
        BotCommand("vip_list", "VIP obunalar va yaqin muddatlarni ko'rish"),
        BotCommand("vip_update", "VIP obuna holati yoki muddatini yangilash"),
        BotCommand("trade_log", "Demo yoki backtest mashqini qayd etish"),
        BotCommand("trade_stats", "Savdo o'quv jurnali statistikasi"),
        BotCommand("live_check", "Demo va backtest o'quv baholashi"),
        BotCommand("task_topic", "Vazifaga forum topigi ochish"),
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
        BotCommand("task_topic", "Vazifa uchun forum topigi"),
        BotCommand("learn", "Tasdiq bilan bilim tuguni qo'shish"),
        BotCommand("brain", "Bilimlar bazasidan qidirish va bog'lash"),
        BotCommand("recall", "Bugungi bilim takrorlashlari"),
        BotCommand("aitogaragi", "AI to'garagi: mavzu konspekti"),
        BotCommand("labreport", "Amaliy ish hisobotini tayyorlash"),
        BotCommand("labset", "Hisobot qoralama maydonini to'ldirish"),
        BotCommand("docnote", "Matn va ovozli qaydlarni tasdiq bilan saqlash"),
        BotCommand("ingest", "O'quv media va transkriptdan manbali konspekt"),
        BotCommand("sources", "Telegram manbalar reestri va ruxsat holati"),
        BotCommand("digest", "Ruxsatli grant va e'lonlar dayjesti"),
        BotCommand("digest_import", "Ruxsatli JSON metadata faylini import qilish"),
        BotCommand("ingest_channel", "Ruxsatli mahalliy kurs mundarijasi"),
        BotCommand("tools", "Vositalar reestri va holatlari"),
        BotCommand("tool_add", "Vositani reestrga kiritish"),
        BotCommand("tool_state", "Vosita holati va dalilini qayd etish"),
        BotCommand("tool_request", "O'rnatish yoki ishga tushirishga tasdiq so'rash"),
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


def _forum_buyruqlar_menyusini_yangilash():
    if ALLOWED_FORUM_CHAT_ID is None:
        return
    buyruqlar = [
        BotCommand("forumid", "Forum ID raqamini ko'rish"),
        BotCommand("topic_bind", "Joriy topikni fan bilan bog'lash"),
        BotCommand("topic_unbind", "Joriy topik bog'lanishini bekor qilish"),
    ]
    scope = BotCommandScopeChat(chat_id=ALLOWED_FORUM_CHAT_ID)
    try:
        bot.set_my_commands(buyruqlar, scope=scope)
        bot.set_my_commands(buyruqlar, scope=scope, language_code="uz")
    except Exception as xato:
        logger.warning("Forum buyruqlari menyusi yangilanmadi: xato_turi=%s", type(xato).__name__)


@bot.message_handler(commands=["task_topic"])
def vazifa_topigini_ochish(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "type", None) != "private":
        bot.reply_to(message, "/task_topic faqat egasining shaxsiy chatida ishlaydi.")
        return
    qism = re.sub(
        r"^/task_topic(?:@\w+)?(?:\s+|$)",
        "",
        message.text or "",
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if not qism.isdigit() or int(qism) < 1:
        bot.reply_to(message, "Foydalanish: /task_topic 14. Vazifa ID raqamini tekshiring.")
        return
    task_id = int(qism)
    try:
        if database.get_task(task_id) is None:
            bot.reply_to(message, "Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
            return
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vazifa_topigidan_oldin_vazifani_tekshirish")
        bot.reply_to(message, "Vazifani hozir tekshirib bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return
    if ALLOWED_FORUM_CHAT_ID is None:
        bot.reply_to(
            message,
            "Forum topiklari hali sozlanmagan. Forum guruhida /forumid ni yuboring, "
            "olingan manfiy ID ni .env dagi ALLOWED_FORUM_CHAT_ID ga kiriting va botni qayta ishga tushiring.",
        )
        return

    try:
        natija = topic_manager.get_or_create_task_topic(
            bot=bot,
            task_id=task_id,
            chat_id=ALLOWED_FORUM_CHAT_ID,
            created_by=message.from_user.id,
        )
    except (topic_manager.TaskTopicError, database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "vazifa_topigini_ochish")
            bot.reply_to(message, "Vazifa topigini hozir tayyorlab bo'lmadi. Keyinroq qayta urinib ko'ring.")
        else:
            bot.reply_to(message, str(xato))
        return

    topik = natija["topic"]
    try:
        vazifa = database.get_task(task_id)
    except database.DatabaseError as xato:
        baza_xatosini_qayd_et(xato, "vazifa_topigi_matni")
        vazifa = None
    if natija["created"] and vazifa is not None:
        try:
            bot.send_message(
                chat_id=topik["chat_id"],
                message_thread_id=topik["thread_id"],
                text=(
                    f"LifeOS vazifasi #{task_id}\n"
                    f"Soha: {vazifa['domain']}\n"
                    f"Vazifa: {vazifa['title']}\n"
                    f"Holat: {vazifa['status']}"
                ),
            )
        except ApiTelegramException as xato:
            telegramdagi_reja_xatosini_qayd_et(xato, "vazifa_topigi_boshlangich_xabari")

    if topik["status"] == "closed":
        javob = f"#{task_id} vazifasining topigi avval yopilgan. Arxivdagi yozishmalar saqlangan."
    elif natija["created"]:
        javob = f"#{task_id} vazifasi uchun yangi topik ochildi."
    else:
        javob = f"#{task_id} vazifasining mavjud topigi qaytarildi."
    if topik.get("topic_link"):
        javob += f"\nHavola: {topik['topic_link']}"
    else:
        javob += f"\nForum topigi ID raqami: {topik['thread_id']}"
    bot.reply_to(message, javob)


@bot.message_handler(commands=["forumid"])
def forum_idni_korsatish(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if (
        getattr(message.chat, "type", None) != "supergroup"
        or getattr(message.chat, "is_forum", False) is not True
        or _forum_thread_id(message) is None
    ):
        bot.reply_to(message, "/forumid buyrug'ini forum guruhidagi topik ichida yuboring.")
        return
    _forum_xabar_yuborish(
        message,
        f"Forum ID raqami: {message.chat.id}. Uni .env dagi ALLOWED_FORUM_CHAT_ID qiymatiga yozing.",
    )


@bot.message_handler(commands=["topic_bind"])
def telegram_topigini_boglash(message):
    kontekst = _forum_topik_kontekstini_tekshirish(message)
    if kontekst is None:
        return
    fan = re.sub(
        r"^/topic_bind(?:@\w+)?(?:\s+|$)",
        "",
        message.text or "",
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if not fan:
        _forum_xabar_yuborish(message, "Foydalanish: /topic_bind Fan nomi. Misol: /topic_bind Matematika")
        return
    try:
        topik = database.bind_telegram_topic(
            chat_id=kontekst["chat_id"],
            thread_id=kontekst["thread_id"],
            subject=fan,
            created_by=message.from_user.id,
            topic_type="subject",
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "telegram_topigini_boglash")
            _forum_xabar_yuborish(message, "Topikni hozir bog'lab bo'lmadi. Keyinroq urinib ko'ring.")
        else:
            _forum_xabar_yuborish(message, str(xato))
        return
    _forum_xabar_yuborish(
        message,
        f"Topik bog'landi: {topik['subject']} (fan). "
        "Keyingi xabarlarga shu fan topigida umumiy tasdiq javobi qaytariladi.",
    )


@bot.message_handler(commands=["topic_unbind"])
def telegram_topigini_boglanishdan_chiqarish(message):
    kontekst = _forum_topik_kontekstini_tekshirish(message)
    if kontekst is None:
        return
    try:
        topik = database.unbind_telegram_topic(
            kontekst["chat_id"], kontekst["thread_id"]
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "telegram_topigini_boglanishdan_chiqarish")
            _forum_xabar_yuborish(message, "Topik bog'lanishini hozir o'zgartirib bo'lmadi.")
        else:
            _forum_xabar_yuborish(message, str(xato))
        return
    if topik is None:
        _forum_xabar_yuborish(message, "Bu topik faol bog'lanmagan edi.")
        return
    _forum_xabar_yuborish(message, f"{topik['subject']} topigi LifeOS dan uzildi.")


@bot.message_handler(
    func=lambda message: getattr(getattr(message, "chat", None), "type", None) == "supergroup",
    content_types=["text"],
)
def boglangan_forum_topigiga_javob(message):
    kontekst = _forum_topik_kontekstini_tekshirish(
        message, topik_boglangan_bolsin=True, javob_berilsin=False
    )
    if kontekst is None:
        return
    try:
        _forum_xabar_yuborish(
            message,
            f"{kontekst['topic']['subject']} topigiga xabaringiz qabul qilindi. "
            "Bu darsda matn bilimlar bazasiga saqlanmaydi.",
        )
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "forum_topigiga_javob")


def _google_docs_qoralama_klaviaturasi(entry_id):
    klaviatura = InlineKeyboardMarkup(row_width=2)
    klaviatura.add(
        InlineKeyboardButton("Tahrirlash", callback_data=f"dn_edit_{entry_id}"),
        InlineKeyboardButton("Saqlash", callback_data=f"dn_save_{entry_id}"),
    )
    klaviatura.add(
        InlineKeyboardButton("Bekor qilish", callback_data=f"dn_cancel_{entry_id}")
    )
    return klaviatura


def _google_docs_qoralama_matni(qayd, noaniq_bolaklar=()):
    if not noaniq_bolaklar:
        try:
            noaniq_bolaklar = json.loads(qayd.get("unclear_segments_json") or "[]")
        except (TypeError, ValueError):
            noaniq_bolaklar = ()
    manba_nomi = "matn" if qayd["source_type"] == "text" else "ovozli xabar transkripti"
    satrlar = [
        "Google Docs qayd qoralamasi",
        f"Yozuv raqami: {qayd['entry_id']}",
        f"Manba xabari ID si: {qayd['source_message_id']} ({manba_nomi})",
    ]
    if noaniq_bolaklar:
        satrlar.extend(
            [
                "",
                "Ovozda noaniq eshitilgan bo'laklar:",
                *[f"- {bolak}" for bolak in noaniq_bolaklar],
            ]
        )
    else:
        satrlar.extend(["", "Noaniq bo'lak qayd etilmadi."])
    satrlar.extend(
        [
            "",
            "Qayd matni:",
            qayd["draft_text"],
            "",
            "Tahrirlash, saqlash yoki bekor qilishni tanlang. "
            "Saqlashdan oldin matnni tekshiring.",
        ]
    )
    return "\n".join(satrlar)


def _google_docs_qoralama_xabarini_yuborish(message, qayd, noaniq_bolaklar=()):
    bolaklar = telegram_matnni_bolaklash(
        _google_docs_qoralama_matni(qayd, noaniq_bolaklar)
    )
    yuborilgan = None
    for indeks, bolak in enumerate(bolaklar):
        klaviatura = (
            _google_docs_qoralama_klaviaturasi(qayd["entry_id"])
            if indeks == len(bolaklar) - 1
            else None
        )
        if indeks == 0:
            yuborilgan = bot.reply_to(message, bolak, reply_markup=klaviatura)
        else:
            yuborilgan = bot.send_message(
                message.chat.id, bolak, reply_markup=klaviatura
            )
    return yuborilgan


def _google_docs_qoralamasini_yaratish(
    message, source_type, source_text, draft_text, noaniq_bolaklar=()
):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    source_text = (source_text or "").strip()
    draft_text = (draft_text or "").strip()
    noaniq_bolaklar = tuple(noaniq_bolaklar or ())
    if noaniq_bolaklar and "[noaniq" not in draft_text.casefold():
        noaniq_matni = "; ".join(bolak.strip() for bolak in noaniq_bolaklar)
        draft_text = f"{draft_text}\n\n[Noaniq eshitilgan bo'laklar: {noaniq_matni}]"
    if not source_text or not draft_text:
        bot.reply_to(message, "Bo'sh matnli qayd qoralamasi yaratib bo'lmaydi.")
        return
    if len(source_text) > 8000 or len(draft_text) > 8000:
        bot.reply_to(message, "Qayd 8000 belgidan oshmasligi kerak. Uni qisqartirib yuboring.")
        return

    entry_id = uuid.uuid4().hex
    try:
        qayd = database.create_document_note_entry(
            entry_id=entry_id,
            source_chat_id=message.chat.id,
            source_message_id=message.message_id,
            source_type=source_type,
            source_text=source_text,
            draft_text=draft_text,
            unclear_segments=noaniq_bolaklar,
            document_id=google_docs_notes.GOOGLE_DOC_ID or None,
            db_path=database.DB_PATH,
        )
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "google_docs_qoralamasini_saqlash")
        bot.reply_to(message, f"Qoralamani saqlab bo'lmadi: {xato}")
        return

    if qayd["entry_id"] != entry_id:
        bot.reply_to(
            message,
            f"Bu Telegram xabari oldin qabul qilingan. Yozuv raqami: {qayd['entry_id']}.",
        )
        return
    try:
        _google_docs_qoralama_xabarini_yuborish(
            message, qayd, noaniq_bolaklar=noaniq_bolaklar
        )
    except ApiTelegramException as xato:
        telegramdagi_reja_xatosini_qayd_et(xato, "google_docs_qoralamasini_yuborish")
        bot.reply_to(
            message,
            f"Qoralama bazada saqlandi, ammo ko'rsatilmadi. /cancel bilan bekor qiling. "
            f"Yozuv raqami: {qayd['entry_id']}.",
        )


def _ingest_ruxsatli_kontekst(message, notify=True):
    if not eslatma_egasimi(getattr(getattr(message, "from_user", None), "id", 0)):
        if notify:
            ruxsat_yoq(message)
        return None
    chat = getattr(message, "chat", None)
    if getattr(chat, "type", None) == "private":
        if chat.id != message.from_user.id:
            if notify:
                bot.reply_to(message, "Bu amal faqat egasining shaxsiy chatida ishlaydi.")
            return None
        return {"subject": "O'quv materiallari", "private": True}
    context = _forum_topik_kontekstini_tekshirish(
        message, topik_boglangan_bolsin=True, javob_berilsin=notify
    )
    if context is None:
        return None
    return {"subject": context["topic"]["subject"], "private": False}


def _ingest_qoralama_klaviaturasi(qayd, tanlanganlar=None):
    tanlanganlar = tanlanganlar or json.loads(qayd["destinations_json"])
    holatlar = json.loads(qayd["target_status_json"] or "{}")
    tugma = InlineKeyboardMarkup(row_width=2)
    docs_yorliq = "Google Docs"
    if not qayd.get("document_id"):
        docs_yorliq += " (sozlanmagan)"
    elif "docs" in tanlanganlar:
        docs_yorliq = "☑ " + docs_yorliq
    else:
        docs_yorliq = "☐ " + docs_yorliq
    if not qayd.get("document_id"):
        docs_yorliq = "☐ " + docs_yorliq
    tugma.add(
        InlineKeyboardButton(docs_yorliq, callback_data=f"mi_docs_{qayd['ingest_id']}"),
        InlineKeyboardButton(
            ("☑ " if "brain" in tanlanganlar else "☐ ") + "AI Brain",
            callback_data=f"mi_brain_{qayd['ingest_id']}",
        ),
    )
    tugma.add(
        InlineKeyboardButton(
            ("☑ " if "vault" in tanlanganlar else "☐ ") + "Brain Vault",
            callback_data=f"mi_vault_{qayd['ingest_id']}",
        )
    )
    tugma.add(
        InlineKeyboardButton("Tahrirlash", callback_data=f"mi_edit_{qayd['ingest_id']}"),
        InlineKeyboardButton(
            "Saqlash" if not any(v == "saved" for v in holatlar.values()) else "Qayta urinish",
            callback_data=f"mi_save_{qayd['ingest_id']}",
        ),
    )
    if not any(v == "saved" for v in holatlar.values()):
        tugma.add(InlineKeyboardButton("Bekor qilish", callback_data=f"mi_cancel_{qayd['ingest_id']}"))
    return tugma


def _ingest_qoralama_matni(qayd):
    turi = {
        "image": "rasm",
        "transcript": "vaqt belgili ruxsatli transkript",
    }.get(qayd["source_type"], "o'quv manbasi")
    if qayd["source_type"] == "pdf":
        turi = f"PDF, {qayd['page_count']} sahifa"
    elif qayd["source_type"] == "video":
        turi = f"MP4 video, {int(qayd['duration_seconds'])} soniya"
    try:
        brain_db_path = os.path.relpath(database.DB_PATH, BASE_DIR)
    except (TypeError, ValueError, OSError):
        brain_db_path = str(database.DB_PATH)
    docs_address = (
        f"Google Docs manzili: hujjat ID {qayd['document_id']}"
        if qayd.get("document_id")
        else "Google Docs manzili: sozlanmagan"
    )
    return (
        "Manbali konspekt qoralamasi\n"
        f"Yozuv raqami: {qayd['ingest_id']}\n"
        f"Manba turi: {turi}\n"
        f"Manba nomi: {qayd['source_name']}\n\n"
        f"{qayd['draft_text']}\n\n"
        "Saqlash manzillari:\n"
        f"- {docs_address}\n"
        f"- AI Brain manzili: {brain_db_path}, knowledge_nodes jadvali\n"
        f"- Brain Vault manzili: data/brain_vault/{qayd['ingest_id']}.md\n\n"
        "Tanlangan manzillar tugmalardagi belgi bilan ko'rsatiladi. Hech qaysi manzilga "
        "Saqlash tugmasi bosilmaguncha yozilmaydi.\n"
        + ("Google Docs .env sozlamasi yo'q; hujjat ID sini sozlamaguncha bu manzilni tanlab bo'lmaydi.\n" if not qayd.get("document_id") else "")
        + "Matnni tekshiring, kerak bo'lsa tahrirlang yoki bekor qiling."
    )


def _ingest_qoralamani_chiqarish(chat_id, qayd):
    matn = _ingest_qoralama_matni(qayd)
    bolaklar = telegram_matnni_bolaklash(matn)
    oxirgi = None
    for tartib, bolak in enumerate(bolaklar):
        markup = _ingest_qoralama_klaviaturasi(qayd) if tartib == len(bolaklar) - 1 else None
        oxirgi = bot.send_message(chat_id, bolak, reply_markup=markup)
    return oxirgi


def _ingest_qoralamani_tahrirlash(message, ingest_id):
    if not eslatma_egasimi(message.from_user.id) or getattr(message.chat, "type", None) != "private":
        ruxsat_yoq(message)
        return
    matn = (getattr(message, "text", None) or "").strip()
    if matn.casefold() == "/cancel":
        bot.reply_to(message, "Tahrirlash to'xtatildi. Qoralama avvalgi holatda qoldi.")
        qayd = database.get_media_ingestion(ingest_id, db_path=database.DB_PATH)
        if qayd and qayd["status"] == "draft":
            _ingest_qoralamani_chiqarish(message.chat.id, qayd)
        return
    if not matn or matn.startswith("/"):
        sorov = bot.reply_to(
            message,
            "Konspektning to'liq yangi matnini yuboring. Bekor qilish uchun /cancel yozing.",
        )
        bot.register_next_step_handler(sorov, _ingest_qoralamani_tahrirlash, ingest_id)
        return
    try:
        qayd = database.update_media_ingestion(
            ingest_id, draft_text=matn, db_path=database.DB_PATH
        )
        if qayd is None or qayd["status"] != "draft":
            bot.reply_to(message, "Bu qoralama tahrirlash uchun ochiq emas.")
            return
        _ingest_qoralamani_chiqarish(message.chat.id, qayd)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "media_qoralamasini_tahrirlash")
        bot.reply_to(message, f"Konspektni tahrirlab bo'lmadi: {xato}")


def _ingest_vaultga_yozish(qayd):
    root = os.path.join(BASE_DIR, "data", "brain_vault")
    os.makedirs(root, exist_ok=True)
    yoli = os.path.join(root, f"{qayd['ingest_id']}.md")
    marker = f"LifeOS media yozuvi raqami: {qayd['ingest_id']}"
    if os.path.exists(yoli):
        with open(yoli, "r", encoding="utf-8") as oqim:
            if marker in oqim.read():
                return yoli
        raise media_ingest.MediaIngestError("Brain Vault dagi yozuv raqami boshqa matn bilan band.")
    vaqtinchalik = yoli + ".tmp"
    try:
        with open(vaqtinchalik, "x", encoding="utf-8") as oqim:
            oqim.write(f"# {qayd['title']}\n\n{marker}\n\n{qayd['draft_text'].strip()}\n")
            oqim.flush()
            os.fsync(oqim.fileno())
        os.replace(vaqtinchalik, yoli)
        return yoli
    finally:
        if os.path.exists(vaqtinchalik):
            os.remove(vaqtinchalik)


def _ingest_manzillarini_saqlash(ingest_id):
    qayd = database.get_media_ingestion(ingest_id, db_path=database.DB_PATH)
    if qayd is None:
        raise media_ingest.MediaIngestError("Konspekt qoralamasi topilmadi.")
    if qayd["status"] == "cancelled":
        raise media_ingest.MediaIngestError("Bekor qilingan qoralamani saqlab bo'lmaydi.")
    tanlangan = json.loads(qayd["destinations_json"] or "[]")
    holatlar = json.loads(qayd["target_status_json"] or "{}")
    if not tanlangan:
        raise media_ingest.MediaIngestError("Avval kamida bitta saqlash manzilini tanlang.")
    if "docs" in tanlangan and not qayd.get("document_id"):
        raise google_docs_notes.GoogleDocsError(
            "Google Docs tanlangan, ammo LIFEOS_GOOGLE_DOC_ID sozlanmagan. Hujjatni sozlang yoki shu manzilni o'chiring."
        )
    database.update_media_ingestion(
        ingest_id, status="saving", db_path=database.DB_PATH
    )
    xatolar = []
    manba = (
        f"Telegram {qayd['source_type']} manbasi; xabar ID {qayd['source_message_id']}; "
        f"media yozuvi {ingest_id}"
    )
    for target in tanlangan:
        if holatlar.get(target) == "saved":
            continue
        try:
            if target == "docs":
                google_docs_notes.append_media_ingestion(
                    ingest_id,
                    qayd["draft_text"],
                    document_id=qayd["document_id"],
                )
            elif target == "brain":
                ai_brain.save_media_summary(
                    qayd["title"], qayd["draft_text"], qayd["subject"], manba,
                    db_path=database.DB_PATH,
                )
            elif target == "vault":
                _ingest_vaultga_yozish(qayd)
            holatlar[target] = "saved"
            database.update_media_ingestion(
                ingest_id, target_statuses=holatlar, db_path=database.DB_PATH
            )
        except Exception as xato:
            holatlar[target] = "failed"
            database.update_media_ingestion(
                ingest_id, target_statuses=holatlar, db_path=database.DB_PATH
            )
            xatolar.append((target, xato))

    if all(holatlar.get(target) == "saved" for target in tanlangan):
        qayd = database.update_media_ingestion(
            ingest_id, target_statuses=holatlar, status="saved",
            db_path=database.DB_PATH,
        )
        return qayd, []
    qayd = database.update_media_ingestion(
        ingest_id, target_statuses=holatlar, status="draft",
        db_path=database.DB_PATH,
    )
    return qayd, xatolar


def media_ingest_tugmasi(call):
    xabar = getattr(call, "message", None)
    if (
        not eslatma_egasimi(call.from_user.id)
        or xabar is None
        or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True)
        return
    qismlar = call.data.split("_", 2)
    if len(qismlar) != 3 or qismlar[1] not in {"docs", "brain", "vault", "edit", "save", "cancel"}:
        bot.answer_callback_query(call.id, "Media tugmasi noto'g'ri.", show_alert=True)
        return
    target = qismlar[1]
    ingest_id = qismlar[2]
    if not re.fullmatch(r"[0-9a-f]{32}", ingest_id):
        bot.answer_callback_query(call.id, "Yozuv raqami noto'g'ri.", show_alert=True)
        return
    try:
        qayd = database.get_media_ingestion(ingest_id, db_path=database.DB_PATH)
        if qayd is None or qayd["owner_user_id"] != call.from_user.id:
            bot.answer_callback_query(call.id, "Qoralama topilmadi.", show_alert=True)
            return
        if qayd["status"] == "cancelled":
            bot.answer_callback_query(call.id, "Bu qoralama bekor qilingan.", show_alert=True)
            return
        if qayd["status"] == "saved":
            bot.answer_callback_query(call.id, "Bu konspekt allaqachon saqlangan.")
            return
        if target in {"docs", "brain", "vault"}:
            if qayd["status"] != "draft":
                bot.answer_callback_query(call.id, "Saqlash amali bajarilmoqda.", show_alert=True)
                return
            if any(value == "saved" for value in json.loads(qayd["target_status_json"] or "{}").values()):
                bot.answer_callback_query(call.id, "Bir manzilga yozilgach, tanlangan manzillarni o'zgartirib bo'lmaydi.", show_alert=True)
                return
            if target == "docs" and not qayd.get("document_id"):
                bot.answer_callback_query(call.id, "Google Docs avval sozlanishi kerak.", show_alert=True)
                return
            tanlangan = json.loads(qayd["destinations_json"] or "[]")
            holatlar = json.loads(qayd["target_status_json"] or "{}")
            if target in tanlangan:
                tanlangan.remove(target)
                holatlar.pop(target, None)
            else:
                if any(value == "saved" for value in holatlar.values()):
                    bot.answer_callback_query(call.id, "Bir manzilga saqlangach, tanlangan manzillarni o'zgartirib bo'lmaydi.", show_alert=True)
                    return
                tanlangan.append(target)
                holatlar[target] = "pending"
            qayd = database.update_media_ingestion(
                ingest_id, destinations=tanlangan, target_statuses=holatlar,
                db_path=database.DB_PATH,
            )
            bot.answer_callback_query(call.id, "Saqlash manzillari yangilandi.")
            bot.edit_message_reply_markup(
                chat_id=xabar.chat.id,
                message_id=xabar.message_id,
                reply_markup=_ingest_qoralama_klaviaturasi(qayd),
            )
            return
        if target == "edit":
            if qayd["status"] != "draft" or any(
                value == "saved" for value in json.loads(qayd["target_status_json"] or "{}").values()
            ):
                bot.answer_callback_query(call.id, "Saqlangan konspektni bu oynada tahrirlab bo'lmaydi.", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
            sorov = bot.send_message(
                xabar.chat.id,
                "Konspektning to'liq yangi matnini yuboring. Bekor qilish uchun /cancel yozing.",
            )
            bot.register_next_step_handler(sorov, _ingest_qoralamani_tahrirlash, ingest_id)
            return
        if target == "cancel":
            holatlar = json.loads(qayd["target_status_json"] or "{}")
            if any(value == "saved" for value in holatlar.values()):
                bot.answer_callback_query(call.id, "Bir manzilga yozilgan konspektni bekor qilib bo'lmaydi.", show_alert=True)
                return
            qayd = database.cancel_media_ingestion(
                ingest_id, db_path=database.DB_PATH
            )
            if qayd is None or qayd["status"] != "cancelled":
                bot.answer_callback_query(call.id, "Qoralamani bekor qilib bo'lmadi.", show_alert=True)
                return
            bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
            bot.send_message(xabar.chat.id, "Konspekt bekor qilindi. Google Docs, AI Brain va Brain Vault o'zgarmadi.")
            return
        bot.answer_callback_query(call.id, "Saqlash boshlandi.")
        qayd, xatolar = _ingest_manzillarini_saqlash(ingest_id)
        if qayd["status"] == "saved":
            bot.edit_message_reply_markup(chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None)
            saqlanganlar = ", ".join(
                label for key, label in (("docs", "Google Docs"), ("brain", "AI Brain"), ("vault", "Brain Vault"))
                if key in json.loads(qayd["destinations_json"] or "[]")
            )
            bot.send_message(xabar.chat.id, f"Konspekt tasdiqlandi va saqlandi: {saqlanganlar}. Yozuv raqami: {ingest_id}.")
        else:
            for _, xato in xatolar:
                if isinstance(xato, database.DatabaseError):
                    baza_xatosini_qayd_et(xato, "media_konspektini_saqlash")
                else:
                    logger.warning("Media manziliga saqlash bajarilmadi: xato_turi=%s", type(xato).__name__)
            bot.send_message(
                xabar.chat.id,
                "Ba'zi manzillarga saqlash yakunlanmadi. Muvaffaqiyatli manzillar saqlangan; "
                "faqat qolgan manzillar uchun Qayta urinish tugmasini bosing.",
                reply_markup=_ingest_qoralama_klaviaturasi(qayd),
            )
    except (database.DatabaseError, google_docs_notes.GoogleDocsError, media_ingest.MediaIngestError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "media_konspekti_tugmasi")
        bot.answer_callback_query(call.id, str(xato), show_alert=True)
    except Exception as xato:
        logger.warning("Media tasdiqlash amali bajarilmadi: xato_turi=%s", type(xato).__name__)
        bot.answer_callback_query(call.id, "Konspekt amalini hozir bajarib bo'lmadi. Qayta urinib ko'ring.", show_alert=True)


def _ingest_yuborilgan_materialni_qabul_qilish(message, topic_subject=None):
    context = _ingest_ruxsatli_kontekst(message)
    if context is None:
        return
    if (getattr(message, "text", None) or "").strip().casefold() == "/cancel":
        _ingest_natija_yuborish(message, "O'quv materiali tahlili bekor qilindi.")
        return
    if context["private"]:
        target_chat_id = message.chat.id
    else:
        target_chat_id = message.from_user.id
    subject_hint = topic_subject or context["subject"]

    source_type = None
    mime_type = None
    source_name = ""
    media_bytes = None
    duration_seconds = None
    source_text = ""
    media_file_id = None
    expected_size = None
    photo_sizes = getattr(message, "photo", None) or []
    document = getattr(message, "document", None)
    video = getattr(message, "video", None)
    if photo_sizes:
        photo = photo_sizes[-1]
        source_type, mime_type = "image", "image/jpeg"
        source_name = f"rasm_{message.message_id}.jpg"
        expected_size = getattr(photo, "file_size", None)
        media_file_id = photo.file_id
    elif document is not None:
        mime_type = (getattr(document, "mime_type", None) or "").lower()
        source_name = (getattr(document, "file_name", None) or "").strip()[:255] or f"fayl_{message.message_id}"
        expected_size = getattr(document, "file_size", None)
        media_file_id = document.file_id
        if mime_type == "application/pdf" and source_name.lower().endswith(".pdf"):
            source_type = "pdf"
        elif mime_type == "video/mp4" and source_name.lower().endswith(".mp4"):
            source_type = "video"
            duration_seconds = getattr(document, "duration", None)
        elif mime_type in {"image/jpeg", "image/png", "image/webp"}:
            source_type = "image"
        else:
            media_ingest_error = media_ingest.MediaIngestError(
                "Bitta JPEG, PNG, WebP rasm, PDF yoki MP4 video yuboring."
            )
            _ingest_natija_yuborish(message, str(media_ingest_error))
            return
    elif video is not None:
        source_type = "video"
        mime_type = (getattr(video, "mime_type", None) or "video/mp4").lower()
        source_name = f"video_{message.message_id}.mp4"
        expected_size = getattr(video, "file_size", None)
        duration_seconds = getattr(video, "duration", None)
        media_file_id = video.file_id
    elif isinstance(getattr(message, "text", None), str) and message.text.strip() and not message.text.lstrip().startswith("/"):
        source_type = "transcript"
        source_name = f"transkript_{message.message_id}.txt"
        mime_type = "text/plain"
        try:
            source_text = media_ingest.tekshir_transkript(message.text)
        except media_ingest.MediaIngestError as xato:
            _ingest_natija_yuborish(message, str(xato))
            return
    else:
        _ingest_natija_yuborish(
            message,
            "Bitta rasm, PDF, MP4 video yoki HH:MM:SS vaqt belgili ruxsatli transkript yuboring.\n"
            "Bekor qilish uchun /cancel yozing.",
        )
        sorov = bot.send_message(
            target_chat_id,
            "Fayl yoki vaqt belgili transkriptni yuboring. Bekor qilish uchun /cancel yozing.",
        )
        bot.register_next_step_handler(sorov, _ingest_yuborilgan_materialni_qabul_qilish, topic_subject)
        return

    kutish_xabari = bot.send_message(target_chat_id, "Manba tekshirilmoqda va konspekt tayyorlanmoqda...")
    ruxsat, kutish_soniya = ai_sorovga_ruxsat_olish(message.from_user.id)
    if not ruxsat:
        bot.edit_message_text(
            chat_id=target_chat_id,
            message_id=kutish_xabari.message_id,
            text=ai_kutish_matni(kutish_soniya),
        )
        return
    try:
        if source_type != "transcript":
            max_hajm = {
                "image": media_ingest.RASMLAR_ENG_KATTA_HAJM,
                "pdf": media_ingest.PDF_ENG_KATTA_HAJM,
                "video": media_ingest.VIDEO_ENG_KATTA_HAJM,
            }[source_type]
            if expected_size is not None and (
                isinstance(expected_size, bool)
                or not isinstance(expected_size, int)
                or not 1 <= expected_size <= max_hajm
            ):
                media_nomi = {"image": "Rasm", "pdf": "PDF", "video": "Video"}[source_type]
                raise media_ingest.MediaIngestError(
                    f"{media_nomi} faylining hajmi 1 baytdan {max_hajm // (1024 * 1024)} megabaytgacha bo'lishi kerak."
                )
            file_info = bot.get_file(media_file_id)
            telegram_hajmi = getattr(file_info, "file_size", None)
            if isinstance(telegram_hajmi, int) and telegram_hajmi > max_hajm:
                raise media_ingest.MediaIngestError("Fayl hajmi belgilangan chegaradan oshdi.")
            media_bytes = bot.download_file(file_info.file_path)
            if not media_bytes or len(media_bytes) > max_hajm:
                raise media_ingest.MediaIngestError("Yuklangan fayl bo'sh yoki belgilangan hajmdan katta.")
            if expected_size is not None and len(media_bytes) != expected_size:
                raise media_ingest.MediaIngestError("Yuklangan fayl hajmi Telegram ko'rsatgan qiymatga mos kelmadi.")

        boshlangan = time.perf_counter()
        if source_type == "transcript":
            tekshiruv = {"page_count": None, "duration_seconds": None, "source_text": source_text}
            result = manbali_media_konspekt_tuzish(
                source_type="transcript", source_text=source_text,
            )
        else:
            with media_ingest.vaqtincha_media_fayli(media_bytes, source_type) as vaqtinchalik_yol:
                baytlar = vaqtinchalik_yol.read_bytes()
                tekshiruv = media_ingest.tekshir_media(
                    baytlar,
                    source_type,
                    mime_type=mime_type,
                    duration_seconds=duration_seconds,
                )
                result = manbali_media_konspekt_tuzish(
                    media_bytes=baytlar,
                    mime_type=mime_type,
                    source_type=source_type,
                    source_text=tekshiruv["source_text"],
                    page_count=tekshiruv["page_count"],
                    duration_seconds=tekshiruv["duration_seconds"],
                )
                del baytlar
        processing_ms = max(0, round((time.perf_counter() - boshlangan) * 1000))
        if source_type == "video" and not result.get("extracted_text", "").strip():
            raise AIPlannerError("Videodan o'qiladigan yoki eshitiladigan matn topilmadi.")
        subject = subject_hint if subject_hint != "O'quv materiallari" else result["subject"]
        draft_text = media_ingest.konspektni_formatlash(
            result,
            source_name=source_name,
            source_type=source_type,
            page_count=tekshiruv["page_count"],
            duration_seconds=tekshiruv["duration_seconds"],
            processing_ms=processing_ms,
        )
        docs_id = google_docs_notes.GOOGLE_DOC_ID or None
        destinations = ["brain"]
        if docs_id:
            destinations.insert(0, "docs")
        record = {
            "ingest_id": uuid.uuid4().hex,
            "source_chat_id": message.chat.id,
            "owner_user_id": message.from_user.id,
            "source_message_id": message.message_id,
            "source_type": source_type,
            "source_name": source_name,
            "mime_type": mime_type or "text/plain",
            "source_size": len(media_bytes) if media_bytes is not None else len(source_text.encode("utf-8")),
            "duration_seconds": tekshiruv["duration_seconds"],
            "page_count": tekshiruv["page_count"],
            "title": result["title"],
            "subject": subject,
            "extracted_text": result["extracted_text"],
            "draft_text": draft_text,
            "evidence": result["citations"],
            "destinations": destinations,
            "document_id": docs_id,
            "processing_ms": processing_ms,
        }
        qayd = database.create_media_ingestion(record, db_path=database.DB_PATH)
        bot.edit_message_text(
            chat_id=target_chat_id,
            message_id=kutish_xabari.message_id,
            text="Konspekt qoralamasi tayyor. Quyidagi xabarda matn va manba dalillarini tekshiring.",
        )
        _ingest_qoralamani_chiqarish(target_chat_id, qayd)
    except (media_ingest.MediaIngestError, AIPlannerError, database.DatabaseError, ValueError, google_docs_notes.GoogleDocsError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "manbali_media_tahlili")
        logger.warning("Manbali media qoralamasi tayyorlanmadi: xato_turi=%s", type(xato).__name__)
        bot.edit_message_text(
            chat_id=target_chat_id,
            message_id=kutish_xabari.message_id,
            text=f"Konspekt tayyorlanmadi: {xato}",
        )
    except Exception as xato:
        logger.warning("Media fayl oqimi xato bilan yakunlandi: xato_turi=%s", type(xato).__name__)
        bot.edit_message_text(
            chat_id=target_chat_id,
            message_id=kutish_xabari.message_id,
            text="Materialni tahlil qilib bo'lmadi. Fayl turi, hajmi va internetni tekshirib qayta urinib ko'ring.",
        )
    finally:
        ai_sorov_yakunlandi(message.from_user.id)
        media_bytes = None


def _ingest_natija_yuborish(message, matn):
    if getattr(message.chat, "type", None) == "private":
        bot.reply_to(message, matn)
    else:
        try:
            bot.send_message(message.from_user.id, matn)
        except Exception as xato:
            logger.info("Media bo'yicha shaxsiy javob yuborilmadi: xato_turi=%s", type(xato).__name__)
            _forum_xabar_yuborish(message, "LifeOS egasining shaxsiy chatiga javob yubora olmadi.")


@bot.message_handler(commands=["ingest"])
def media_konspektini_boshlash(message):
    context = _ingest_ruxsatli_kontekst(message)
    if context is None:
        return
    match = re.match(r"^/ingest(?:@\w+)?(?:\s+(.+))?$", (message.text or "").strip(), re.IGNORECASE)
    subject = (match.group(1).strip() if match and match.group(1) else context["subject"])
    if len(subject) > 200:
        bot.reply_to(message, "Fan yoki topik nomi 200 belgidan oshmasligi kerak.")
        return
    instructions = (
        "Faqat o'zingizga tegishli yoki foydalanishga ruxsatli bitta o'quv manbasini yuboring.\n"
        "Qabul qilinadi: JPEG, PNG yoki WebP rasm, 10 MB gacha; PDF, 20 MB va 30 sahifagacha; "
        "MP4 video, 20 MB va 10 daqiqagacha; yoki HH:MM:SS vaqt belgili, 12000 belgigacha transkript.\n"
        "Rasm, PDF va video Gemini orqali tahlil qilinadi. Video Gemini Files API ga vaqtincha yuklanadi; "
        "tahlildan so'ng uni o'chirish so'rovi yuboriladi.\n"
        "Manba matni, sahifalar, noaniq bo'laklar va video ishlov vaqti qoralamada ko'rsatiladi. "
        "Google Docs, AI Brain va Brain Vault manzillarini qoralamada tanlaysiz. Hech biri tasdiqsiz o'zgarmaydi.\n"
        "Bekor qilish uchun /cancel yuboring."
    )
    if context["private"]:
        sorov = bot.reply_to(message, instructions)
    else:
        try:
            bot.send_message(message.from_user.id, instructions)
        except Exception as xato:
            logger.warning("Media jarayoni uchun shaxsiy chat ochilmadi: xato_turi=%s", type(xato).__name__)
            _forum_xabar_yuborish(message, "Avval bot bilan shaxsiy chatni ochib, /start yuboring.")
            return
        sorov = message
        _forum_xabar_yuborish(message, "O'quv materiali uchun keyingi javobni topikka yuboring; natija egasiga shaxsiy xabarda keladi.")
    bot.register_next_step_handler(sorov, _ingest_yuborilgan_materialni_qabul_qilish, subject)


@bot.message_handler(commands=["docnote"])
def google_docs_qayd_yordami(message):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    hujjat_holati = (
        "Yagona hujjat sozlangan."
        if google_docs_notes.GOOGLE_DOC_ID
        else "Yagona hujjat hali sozlanmagan."
    )
    bot.reply_to(
        message,
        "Matnli qayd uchun menga oddiy matn yuboring yoki qisqa ovozli xabar jo'nating. "
        "Qoralamani tahrirlashingiz, saqlashingiz yoki bekor qilishingiz mumkin.\n"
        f"{hujjat_holati}\n"
        "Sozlash: .env faylidagi LIFEOS_GOOGLE_DOC_ID, credentials.json va "
        "python google_docs_auth.py buyrug'i. Yozuv faqat Saqlash bosilganda hujjatga qo'shiladi.",
    )


@bot.message_handler(content_types=["voice"])
def google_docs_ovozli_qaydni_qabul_qilish(message):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    voice = getattr(message, "voice", None)
    if voice is None:
        bot.reply_to(message, "Ovozli xabarni topib bo'lmadi.")
        return
    davomiylik = getattr(voice, "duration", 0) or 0
    if davomiylik > 120:
        bot.reply_to(message, "Ovozli qayd 2 daqiqadan qisqa bo'lishi kerak.")
        return
    fayl_hajmi = getattr(voice, "file_size", None)
    if fayl_hajmi is not None and fayl_hajmi > 10 * 1024 * 1024:
        bot.reply_to(message, "Ovozli xabar 10 megabaytdan kichik bo'lishi kerak.")
        return

    try:
        fayl_malumoti = bot.get_file(voice.file_id)
        if getattr(fayl_malumoti, "file_size", 0) > 10 * 1024 * 1024:
            bot.reply_to(message, "Ovozli xabar 10 megabaytdan kichik bo'lishi kerak.")
            return
        audio_bytes = bot.download_file(fayl_malumoti.file_path)
        mime_type = getattr(voice, "mime_type", None) or "audio/ogg"
        transkripsiya = ovozli_qaydni_transkripsiya_qilish(audio_bytes, mime_type)
    except (AIPlannerError, ValueError) as xato:
        bot.reply_to(message, f"Ovozni qayta ishlab bo'lmadi: {xato}")
        return
    except Exception as xato:
        logger.warning("Telegram ovozini olishda xato: xato_turi=%s", type(xato).__name__)
        bot.reply_to(
            message,
            "Ovozli xabarni olib bo'lmadi. Internetni tekshirib, qayta yuboring.",
        )
        return
    finally:
        if "audio_bytes" in locals():
            del audio_bytes

    _google_docs_qoralamasini_yaratish(
        message,
        source_type="voice",
        source_text=transkripsiya["transcript"],
        draft_text=transkripsiya["transcript"],
        noaniq_bolaklar=transkripsiya["unclear_segments"],
    )


def google_docs_qoralamasini_tahrirlash(message, entry_id):
    if not _ai_brain_egasiga_ruxsat_bormi(message):
        return
    matn = (message.text or "").strip()
    if matn.casefold() == "/cancel":
        try:
            bekor_qilingan = google_docs_notes.bekor_qilish(
                entry_id, db_path=database.DB_PATH
            )
            if bekor_qilingan and bekor_qilingan["status"] == "cancelled":
                bot.reply_to(message, "Qayd bekor qilindi. Google hujjati o'zgarmadi.")
            else:
                bot.reply_to(message, "Qaydni bekor qilib bo'lmadi.")
        except (google_docs_notes.GoogleDocsError, database.DatabaseError) as xato:
            bot.reply_to(message, str(xato))
        return
    if not matn or matn.startswith("/"):
        bot.reply_to(
            message,
            "Yangi qayd matnini oddiy matn bilan yuboring. Bekor qilish uchun /cancel yozing.",
        )
        bot.register_next_step_handler(
            message, google_docs_qoralamasini_tahrirlash, entry_id
        )
        return
    try:
        qayd = database.update_document_note_draft(
            entry_id, matn, db_path=database.DB_PATH
        )
        if qayd is None or qayd["status"] != "draft":
            bot.reply_to(message, "Bu qoralama endi tahrirlash uchun ochiq emas.")
            return
        _google_docs_qoralama_xabarini_yuborish(message, qayd)
    except (database.DatabaseError, ValueError) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "google_docs_qoralamasini_tahrirlash")
        bot.reply_to(message, f"Qoralamani tahrirlab bo'lmadi: {xato}")


def google_docs_qoralama_tugmasi(call):
    xabar = getattr(call, "message", None)
    if (
        not eslatma_egasimi(call.from_user.id)
        or xabar is None
        or getattr(xabar.chat, "type", None) != "private"
        or xabar.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(
            call.id, "Bu amal faqat egasining shaxsiy chatida ishlaydi.", show_alert=True
        )
        return
    qismlar = call.data.split("_", 2)
    if (
        len(qismlar) != 3
        or qismlar[1] not in {"edit", "save", "cancel"}
        or not re.fullmatch(r"[0-9a-f]{32}", qismlar[2])
    ):
        bot.answer_callback_query(call.id, "Google Docs tugmasi yaroqsiz.", show_alert=True)
        return
    amal, entry_id = qismlar[1], qismlar[2]
    try:
        qayd = database.get_document_note_entry(entry_id, db_path=database.DB_PATH)
        if qayd is None:
            bot.answer_callback_query(call.id, "Qoralama topilmadi.", show_alert=True)
            return
        if qayd["status"] == "saved":
            bot.answer_callback_query(call.id, "Bu qayd oldin saqlangan.")
            return
        if qayd["status"] == "cancelled":
            bot.answer_callback_query(call.id, "Bu qoralama bekor qilingan.", show_alert=True)
            return
        if amal == "edit":
            if qayd["status"] != "draft":
                bot.answer_callback_query(call.id, "Qayd hozir saqlanmoqda.", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            try:
                bot.edit_message_reply_markup(
                    chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None
                )
            except ApiTelegramException as xato:
                telegramdagi_reja_xatosini_qayd_et(xato, "google_docs_tahrirlash_tugmasi")
            sorov = bot.send_message(
                xabar.chat.id,
                "Qaydning yangi matnini yuboring. Bekor qilish uchun /cancel yozing.",
            )
            bot.register_next_step_handler(
                sorov, google_docs_qoralamasini_tahrirlash, entry_id
            )
            return
        if amal == "cancel":
            bekor_qilingan = google_docs_notes.bekor_qilish(
                entry_id, db_path=database.DB_PATH
            )
            if bekor_qilingan and bekor_qilingan["status"] == "cancelled":
                bot.answer_callback_query(call.id, "Qoralama bekor qilindi.")
                try:
                    bot.edit_message_reply_markup(
                        chat_id=xabar.chat.id,
                        message_id=xabar.message_id,
                        reply_markup=None,
                    )
                except ApiTelegramException as telegram_xatosi:
                    telegramdagi_reja_xatosini_qayd_et(
                        telegram_xatosi, "google_docs_bekor_qilish_tugmasi"
                    )
                bot.send_message(
                    xabar.chat.id,
                    f"Qayd bekor qilindi. Google hujjati o'zgarmadi. "
                    f"Yozuv raqami: {entry_id}.",
                )
                return
            bot.answer_callback_query(call.id, "Qaydni bekor qilib bo'lmadi.", show_alert=True)
            return

        bot.answer_callback_query(call.id, "Google hujjati tekshirilmoqda.")
        saqlangan = google_docs_notes.save_approved_note(
            entry_id, db_path=database.DB_PATH
        )
        try:
            bot.edit_message_reply_markup(
                chat_id=xabar.chat.id, message_id=xabar.message_id, reply_markup=None
            )
        except ApiTelegramException as telegram_xatosi:
            telegramdagi_reja_xatosini_qayd_et(
                telegram_xatosi, "google_docs_saqlash_tugmasi"
            )
        bot.send_message(
            xabar.chat.id,
            f"Qayd Google Docs ga saqlandi. Yozuv raqami: {saqlangan['entry_id']}.\n"
            f"{saqlangan['document_url']}",
        )
    except (
        database.DatabaseError,
        google_docs_notes.GoogleDocsError,
        ValueError,
    ) as xato:
        if isinstance(xato, database.DatabaseError):
            baza_xatosini_qayd_et(xato, "google_docs_qaydini_saqlash")
        if amal == "save":
            bot.send_message(xabar.chat.id, str(xato))
        else:
            bot.answer_callback_query(call.id, str(xato), show_alert=True)


@bot.message_handler(
    func=lambda message: (
        getattr(getattr(message, "chat", None), "type", None) == "private"
        and isinstance(getattr(message, "text", None), str)
        and bool(message.text.strip())
        and not message.text.lstrip().startswith("/")
    ),
    content_types=["text"],
)
def google_docs_matnli_qaydni_qabul_qilish(message):
    if not eslatma_egasimi(message.from_user.id):
        ruxsat_yoq(message)
        return
    if getattr(message.chat, "id", None) != message.from_user.id:
        bot.reply_to(message, "Matnli qayd faqat egasining shaxsiy chatida qabul qilinadi.")
        return
    matn = message.text.strip()
    _google_docs_qoralamasini_yaratish(
        message, source_type="text", source_text=matn, draft_text=matn
    )


if __name__ == "__main__":
    try:
        database.initialize_database()
    except database.DatabaseError as xato:
        print(f"Baza tayyorlanmadi: {xato}")
        raise SystemExit(1) from xato
    _buyruqlar_menyusini_yangilash()
    _forum_buyruqlar_menyusini_yangilash()
    print("LifeOS Telegram yordamchisi ishga tushdi. To'xtatish uchun Ctrl + C bosing.")
    bot.infinity_polling(skip_pending=True)
