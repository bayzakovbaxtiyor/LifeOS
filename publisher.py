"""Hisobot brendi uchun manbali post qoralamalarini tayyorlaydi va yuboradi."""

import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import database
import content_queue

TOSHKENT = ZoneInfo("Asia/Tashkent")
_TELEGRAM_KANAL_NOMI = re.compile(r"@[A-Za-z][A-Za-z0-9_]{4,31}\Z")
_TELEGRAM_KANAL_ID = re.compile(r"-?\d{5,20}\Z")


class PublisherError(Exception):
    """Nashr tayyorlash yoki yuborishda foydalanuvchiga xavfsiz ko'rsatiladigan xato."""


def _sinov_kanalini_olish(item=None):
    if item and item.get("brand") == "Dominant FX":
        tur = item.get("channel_type")
        if tur not in {"open", "vip"}:
            raise PublisherError("Dominant FX qoralamasida ochiq yoki VIP kanal turi ko'rsatilmagan.")
        sozlama = "DOMINANT_FX_OPEN_TEST_CHANNEL_ID" if tur == "open" else "DOMINANT_FX_VIP_TEST_CHANNEL_ID"
        boshqa_sozlama = "DOMINANT_FX_VIP_TEST_CHANNEL_ID" if tur == "open" else "DOMINANT_FX_OPEN_TEST_CHANNEL_ID"
        kanal = os.getenv(sozlama, "").strip()
        boshqa_kanal = os.getenv(boshqa_sozlama, "").strip()
        if not kanal or not boshqa_kanal:
            raise PublisherError(
                ".env faylida ochiq va VIP sinov kanallarining ikkala manzilini alohida kiriting."
            )
        if kanal.casefold() == boshqa_kanal.casefold():
            raise PublisherError("Ochiq va VIP sinov kanallari manzili bir-biridan farq qilishi kerak.")
    else:
        sozlama = "HISOBOT_TEST_CHANNEL_ID"
        kanal = os.getenv(sozlama, "").strip()
    if not kanal:
        raise PublisherError(
            f".env fayliga {sozlama} qiymatini kiriting va botni qayta ishga tushiring."
        )
    if not (_TELEGRAM_KANAL_NOMI.fullmatch(kanal) or _TELEGRAM_KANAL_ID.fullmatch(kanal)):
        raise PublisherError(
            f"{sozlama} @kanal_nomi yoki Telegram kanalining manfiy raqami bo'lishi kerak."
        )
    return kanal


def dominant_fx_sinov_kanali_olish(channel_type):
    """Ochiq yoki VIP kanal sozlamasini alohida oladi."""
    return _sinov_kanalini_olish({"brand": "Dominant FX", "channel_type": channel_type})


def tasdiqlashdan_oldin_tekshirish(item):
    """Qoralama egasi tasdiqlashidan oldin sinov kanalini va vaqtni tekshiradi."""
    kanal = _sinov_kanalini_olish(item)
    if (
        item.get("brand") not in {"Hisobot", "Dominant FX"}
        or item.get("platform") != "telegram"
        or not (
            item.get("brand") == "Hisobot"
            and item.get("source_type") in {"daily_report", "weekly_review"}
            or item.get("brand") == "Dominant FX"
            and item.get("channel_type") in {"open", "vip"}
        )
        or item.get("destination") != kanal
    ):
        raise PublisherError("Bu qoralama mos sozlangan sinov kanaliga yuborilmaydi.")
    try:
        reja_vaqti = datetime.fromisoformat(item["scheduled_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        raise PublisherError("Qoralamaning reja vaqti yaroqsiz.") from None
    if reja_vaqti.tzinfo is None or reja_vaqti.astimezone(timezone.utc) > datetime.now(timezone.utc):
        raise PublisherError("Nashr vaqti hali kelmadi. Reja vaqti kelgach tasdiqlang.")


def _reja_vaqtini_hozir_olish():
    return datetime.now(TOSHKENT).replace(microsecond=0).isoformat()


def _yutuqlarni_tekshirish(yutuqlar):
    if isinstance(yutuqlar, str):
        yutuqlar = yutuqlar.split("|")
    if not isinstance(yutuqlar, (list, tuple)):
        raise ValueError("Yutuqlar matn yoki matnlar ro'yxati bo'lishi kerak.")
    tozalangan = []
    for yutuq in yutuqlar:
        if not isinstance(yutuq, str):
            raise ValueError("Har bir yutuq matn bo'lishi kerak.")
        yutuq = yutuq.strip()
        if not yutuq or len(yutuq) > 240 or "\n" in yutuq or "\r" in yutuq:
            raise ValueError("Har bir yutuq bo'sh bo'lmasin, 240 belgidan oshmasin va bir qatorda yozilsin.")
        tozalangan.append(yutuq)
    if not 1 <= len(tozalangan) <= 3:
        raise ValueError("Kunlik post uchun egasi tanlagan 1 dan 3 tagacha yutuq kiriting.")
    return tozalangan


def kunlik_qoralama_yaratish(egasi_id, yutuqlar, db_path=database.DB_PATH, kun=None):
    """Bugungi bajarilganlar soni va faqat egasi tanlagan yutuqlardan qoralama tuzadi."""
    yutuqlar = _yutuqlarni_tekshirish(yutuqlar)
    kun = kun or datetime.now(TOSHKENT).date().isoformat()
    bajarilgan_soni = database.get_daily_completed_task_count(kun, db_path=db_path)
    kanal = _sinov_kanalini_olish()
    yutuq_matni = "\n".join(f"{tartib}. {yutuq}" for tartib, yutuq in enumerate(yutuqlar, 1))
    matn = (
        f"{kun} kuni LifeOS vazifalar bazasida {bajarilgan_soni} ta vazifa bajarildi.\n\n"
        f"Egasi tanlagan yutuqlar:\n{yutuq_matni}\n\n"
        f"Manba: LifeOS vazifalar bazasi ({kun}) va egasi tanlagan yutuqlar."
    )
    return content_queue.qoralamani_yaratish(
        egasi_id=egasi_id,
        brend="Hisobot",
        platforma="telegram",
        manzil=kanal,
        reja_vaqti=_reja_vaqtini_hozir_olish(),
        ommaviy_maydonlar={"title": f"Kunlik hisobot — {kun}", "body": matn},
        manba_turi="daily_report",
        manba_korsatkichi=kun,
        manba_kaliti=f"kunlik:{kun}",
        db_path=db_path,
    )


def haftalik_qoralama_yaratish(egasi_id, db_path=database.DB_PATH):
    """Faqat bazada tasdiqlangan haftalik tahlil xulosasidan post tayyorlaydi."""
    tahlil = database.get_latest_confirmed_weekly_review(db_path=db_path)
    if tahlil is None:
        raise PublisherError("Tasdiqlangan haftalik tahlil topilmadi. Avval /review ni tasdiqlang.")
    xulosa = (tahlil.get("ai_summary") or "").strip()
    if not xulosa:
        raise PublisherError("Tasdiqlangan haftalik tahlil xulosasi bo'sh.")
    kanal = _sinov_kanalini_olish()
    manba = (
        f"Manba: LifeOS da tasdiqlangan haftalik tahlil #{tahlil['id']} "
        f"({tahlil['week_start']} — {tahlil['week_end']})."
    )
    matn = f"{xulosa}\n\n{manba}"
    if len(matn) > 2800:
        raise PublisherError("Haftalik xulosa post uchun uzun. Tasdiqlashdan oldin qisqartirilgan tahlil tayyorlang.")
    return content_queue.qoralamani_yaratish(
        egasi_id=egasi_id,
        brend="Hisobot",
        platforma="telegram",
        manzil=kanal,
        reja_vaqti=_reja_vaqtini_hozir_olish(),
        ommaviy_maydonlar={"title": f"Haftalik hisobot — {tahlil['week_end']}", "body": matn},
        manba_turi="weekly_review",
        manba_korsatkichi=str(tahlil["id"]),
        manba_kaliti=f"haftalik:{tahlil['id']}",
        db_path=db_path,
    )


def tasdiqlangan_postni_yuborish(bot, item_id, egasi_id, version, db_path=database.DB_PATH):
    """Tasdiq nusxasini sinov kanaliga bir marta yuborib, Telegram ID sini saqlaydi."""
    item = database.get_content_queue_item(item_id, egasi_id, db_path=db_path)
    if item is None:
        raise PublisherError("Tasdiqlangan qoralama topilmadi.")
    tasdiqlashdan_oldin_tekshirish(item)
    kanal = _sinov_kanalini_olish(item)
    payload = database.claim_content_queue_publication(
        item_id,
        egasi_id,
        version,
        expected_destination=kanal,
        db_path=db_path,
    )
    try:
        natija = bot.send_message(
            chat_id=payload["destination"],
            text=payload["content"],
            disable_web_page_preview=True,
        )
    except Exception as xato:
        try:
            database.fail_content_queue_publication(
                item_id, type(xato).__name__, db_path=db_path
            )
        except database.DatabaseError:
            pass
        raise PublisherError(
            "Telegram yuborish natijasi noaniq. Takror yubormang; avval sinov kanalini tekshiring."
        ) from None

    message_id = getattr(natija, "message_id", None)
    if isinstance(message_id, bool) or not isinstance(message_id, int) or message_id < 1:
        try:
            database.fail_content_queue_publication(
                item_id, "TelegramMessageIdYo'q", db_path=db_path
            )
        except database.DatabaseError:
            pass
        raise PublisherError(
            "Telegram javobi xabar ID sini bermadi. Takror yubormang; sinov kanalini tekshiring."
        )
    try:
        return database.complete_content_queue_publication(
            item_id, egasi_id, version, message_id, db_path=db_path
        )
    except database.DatabaseError:
        raise PublisherError(
            "Post kanalga yuborildi, lekin ID bazaga yozilmadi. Takror yubormang; kanalni tekshiring."
        ) from None
