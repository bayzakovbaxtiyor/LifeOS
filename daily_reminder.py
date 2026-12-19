"""Egasiga yuboriladigan, kuniga bir martalik akademik tonggi eslatma."""

import logging
import os
import re
import sys
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import telebot
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

import database

logger = logging.getLogger("lifeos.daily_reminder")
ESLATMA_MATNI = (
    "☀️ Xayrli tong! LifeOS eslatmasi.\n\n"
    "Bugungi vazifalaringizni ko'ring: /tasks\n"
    "Kun rejasini tuzish: /plan 08:00-18:00"
)
ESLATMA_OYNASI_SOAT = 72
TEZIS_OYNASI_SOAT = 24


class ReminderConfigurationError(Exception):
    """Eslatma uchun maxfiy qiymatlarni oshkor qilmaydigan sozlama xatosi."""


def _sozlamalarni_olish(token_kerak=True):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    owner_text = os.getenv("ALLOWED_USER_ID", "").strip()
    reminder_text = os.getenv("REMINDER_TIME", "08:00").strip()
    timezone_name = os.getenv("TIMEZONE", "Asia/Tashkent").strip()

    if token_kerak and not token:
        raise ReminderConfigurationError(".env faylida Telegram bot tokeni sozlanmagan.")
    if not owner_text.isdigit() or int(owner_text) < 1:
        raise ReminderConfigurationError(".env faylida egasining Telegram ID raqami sozlanmagan.")
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", reminder_text):
        raise ReminderConfigurationError("REMINDER_TIME HH:MM shaklida bo'lishi kerak.")
    try:
        reminder_zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as xato:
        raise ReminderConfigurationError("TIMEZONE haqiqiy vaqt mintaqasi nomi bo'lishi kerak.") from xato

    soat, daqiqa = (int(qism) for qism in reminder_text.split(":"))
    return token, int(owner_text), time(soat, daqiqa), reminder_zone


def _mahalliy_vaqtni_olish(now, reminder_zone):
    if now is None:
        return datetime.now(reminder_zone)
    if not isinstance(now, datetime):
        raise ValueError("Tekshiruv vaqti datetime ko'rinishida bo'lishi kerak.")
    if now.tzinfo is None:
        return now.replace(tzinfo=reminder_zone)
    return now.astimezone(reminder_zone)


def _muddat_vaqtini_olish(muddat, reminder_zone):
    sana = datetime.strptime(muddat["due_date"], "%Y-%m-%d").date()
    if muddat["due_time"]:
        soat, daqiqa = (int(qism) for qism in muddat["due_time"].split(":"))
        vaqt = time(soat, daqiqa)
    else:
        # Soat kiritilmasa, kun oxiri ichki hisob uchun chegara bo'ladi.
        vaqt = time(23, 59, 59)
    return datetime.combine(sana, vaqt, tzinfo=reminder_zone)


def _qolgan_vaqtni_formatlash(qolgan):
    jami_soniya = max(0, int(qolgan.total_seconds()))
    if jami_soniya >= 3600:
        return f"{jami_soniya // 3600} soat qoldi"
    daqiqa = max(1, (jami_soniya + 59) // 60)
    return f"{daqiqa} daqiqa qoldi"


def eslatma_xabarini_tayyorlash(now, db_path=database.DB_PATH, reminder_zone=None):
    """Bugungi darslar va kelasi 72 soatdagi ochiq muddatlar uchun matn va tugmalar yasaydi."""
    if reminder_zone is None:
        _, owner_id, _, reminder_zone = _sozlamalarni_olish(token_kerak=False)
    else:
        _, owner_id, _, _ = _sozlamalarni_olish(token_kerak=False)
    mahalliy_now = _mahalliy_vaqtni_olish(now, reminder_zone)
    sana = mahalliy_now.date()
    chegara = mahalliy_now + timedelta(hours=ESLATMA_OYNASI_SOAT)
    darslar = database.get_class_schedule(on_date=sana.isoformat(), db_path=db_path)
    muddatlar = database.get_academic_deadlines(
        status="pending",
        start_date=sana.isoformat(),
        end_date=chegara.date().isoformat(),
        db_path=db_path,
    )

    qatorlar = [ESLATMA_MATNI, "", f"🎓 Bugungi darslar — {sana.isoformat()}:"]
    if darslar:
        qatorlar.extend(
            f"{dars['start_time']}-{dars['end_time']} | {dars['subject']}"
            + (f" | {dars['room']}" if dars.get("room") else "")
            for dars in darslar
        )
    else:
        qatorlar.append("Bugun uchun dars kiritilmagan.")

    try:
        warning_days = int(os.getenv("VIP_EXPIRY_WARNING_DAYS", "7").strip())
    except ValueError as xato:
        raise ReminderConfigurationError(
            "VIP_EXPIRY_WARNING_DAYS 0 dan 90 gacha butun son bo'lishi kerak."
        ) from xato
    if not 0 <= warning_days <= 90:
        raise ReminderConfigurationError(
            "VIP_EXPIRY_WARNING_DAYS 0 dan 90 gacha bo'lishi kerak."
        )
    vip_yaqin = database.get_expiring_vip_subscribers(
        owner_id,
        as_of=sana.isoformat(),
        days=warning_days,
        db_path=db_path,
    )
    if vip_yaqin:
        qatorlar.extend(["", "🔒 VIP obuna muddati yaqin (faqat egaga):"])
        qatorlar.extend(
            f"ID {row['id']} | {row['subscriber_label']} | tugash sanasi {row['expires_on']}"
            for row in vip_yaqin
        )

    yaqin = []
    for muddat in muddatlar:
        tugash = _muddat_vaqtini_olish(muddat, reminder_zone)
        qolgan = tugash - mahalliy_now
        if timedelta(0) <= qolgan <= timedelta(hours=ESLATMA_OYNASI_SOAT):
            yaqin.append((tugash, qolgan, muddat))

    qatorlar.extend(["", f"📌 Kelasi {ESLATMA_OYNASI_SOAT} soat ichidagi ochiq muddatlar:"])
    tugmalar = []
    if yaqin:
        for tugash, qolgan, muddat in sorted(yaqin, key=lambda item: (item[0], item[2]["id"])):
            sana_vaqt = muddat["due_date"]
            if muddat["due_time"]:
                sana_vaqt += f" {muddat['due_time']}"
            kritik = qolgan < timedelta(hours=TEZIS_OYNASI_SOAT)
            belgi = "⚠️ " if kritik else ""
            qatorlar.append(
                f"{belgi}{_qolgan_vaqtni_formatlash(qolgan)} | {sana_vaqt} | "
                f"{muddat['subject']} — {muddat['title']}"
            )
            if kritik:
                tugmalar.append(
                    InlineKeyboardButton(
                        f"Tezis rejasini tayyorlash | ID {muddat['id']}",
                        callback_data=f"th_{muddat['id']}",
                    )
                )
    else:
        qatorlar.append("72 soat ichida yaqin ochiq muddat yo'q.")

    klaviatura = None
    if tugmalar:
        klaviatura = InlineKeyboardMarkup(row_width=1)
        for tugma in tugmalar:
            klaviatura.add(tugma)
    return "\n".join(qatorlar), klaviatura


def eslatmani_yuborish(now=None, bot_client=None, db_path=database.DB_PATH, dry_run=False):
    """Egasiga yuboradi; quruq sinovda faqat xabarni ko'rsatadi, bazaga yozmaydi."""
    token, owner_id, reminder_time, reminder_zone = _sozlamalarni_olish(
        token_kerak=not dry_run
    )
    mahalliy_vaqt = _mahalliy_vaqtni_olish(now, reminder_zone)

    if not dry_run:
        hozirgi_soat = mahalliy_vaqt.time().replace(tzinfo=None, second=0, microsecond=0)
        if hozirgi_soat < reminder_time:
            return "hali_vaqti_emas"
        if not database.is_reminder_enabled(owner_id, db_path=db_path):
            return "eslatma_o'chirilgan"

    matn, klaviatura = eslatma_xabarini_tayyorlash(
        mahalliy_vaqt, db_path=db_path, reminder_zone=reminder_zone
    )
    if dry_run:
        tugmalar = [
            tugma.text
            for qator in (klaviatura.keyboard if klaviatura else [])
            for tugma in qator
        ]
        return {"status": "dry_run", "text": matn, "buttons": tugmalar}

    reminder_date = mahalliy_vaqt.date().isoformat()
    if not database.reserve_daily_reminder(owner_id, reminder_date, db_path=db_path):
        return "bugun_oldin_urinish_bor"

    try:
        telegram_bot = bot_client if bot_client is not None else telebot.TeleBot(token, threaded=False)
        telegram_bot.send_message(owner_id, matn, reply_markup=klaviatura)
    except Exception as xato:
        try:
            database.finish_daily_reminder(
                owner_id,
                reminder_date,
                status="failed",
                error_type=type(xato).__name__,
                db_path=db_path,
            )
        except database.DatabaseError as db_xato:
            logger.error("Eslatma xato holatini qayd etib bo'lmadi: xato_turi=%s", type(db_xato).__name__)
        logger.warning("Eslatma yuborilmadi: xato_turi=%s", type(xato).__name__)
        return "yuborilmadi"

    try:
        database.finish_daily_reminder(
            owner_id,
            reminder_date,
            status="sent",
            db_path=db_path,
        )
    except database.DatabaseError as xato:
        logger.error("Yuborilgan eslatma yakuni qayd etilmadi: xato_turi=%s", type(xato).__name__)
    return "yuborildi"


def main(argv=None):
    buyruqlar = sys.argv[1:] if argv is None else argv
    if buyruqlar in (["-h"], ["--help"]):
        print(
            "Foydalanish: python daily_reminder.py [--dry-run]\n"
            "--dry-run xabar va tugmalarni chiqaradi, lekin yubormaydi va urinishni qayd etmaydi."
        )
        return 0
    if buyruqlar not in ([], ["--dry-run"]):
        print("Buyruq noto'g'ri. Foydalanish: python daily_reminder.py [--dry-run]")
        return 2
    dry_run = buyruqlar == ["--dry-run"]
    try:
        natija = eslatmani_yuborish(dry_run=dry_run)
    except ReminderConfigurationError as xato:
        print(f"Eslatma sozlamasi xato: {xato}")
        return 1
    except database.DatabaseError as xato:
        logger.error("Eslatma bazasi ishga tayyor emas: xato_turi=%s", type(xato).__name__)
        print("Eslatma tayyorlanmadi. Ma'lumotlar bazasi sozlamasini tekshiring.")
        return 1

    if dry_run:
        print(natija["text"])
        if natija["buttons"]:
            print("\nKo'rinadigan tugmalar:")
            for tugma in natija["buttons"]:
                print(f"- {tugma}")
    else:
        print(natija)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
