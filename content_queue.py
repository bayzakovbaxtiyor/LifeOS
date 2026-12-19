"""Ommaviy kontent qoralamalari va tasdiq ko'rinishini boshqaradi."""

from datetime import datetime
from zoneinfo import ZoneInfo

import database

TOSHKENT = ZoneInfo("Asia/Tashkent")
HOLAT_NOMLARI = {
    "draft": "qoralama",
    "pending_approval": "tasdiq kutilmoqda",
    "approved": "tasdiqlangan",
    "rejected": "rad etilgan",
    "published": "e'lon qilingan",
    "cancelled": "bekor qilingan",
}


def qoralamani_yaratish(
    *, egasi_id, brend, platforma, manzil, reja_vaqti, ommaviy_maydonlar,
    manba_turi="manual", manba_korsatkichi=None, manba_kaliti=None,
    kanal_turi=None, db_path=database.DB_PATH
):
    """Qoralamani saqlaydi va yangi versiya uchun tasdiq tugmasini tayyorlaydi."""
    item = database.create_content_queue_draft(
        created_by=egasi_id,
        brand=brend,
        platform=platforma,
        destination=manzil,
        scheduled_at=reja_vaqti,
        public_fields=ommaviy_maydonlar,
        source_type=manba_turi,
        source_reference=manba_korsatkichi,
        source_key=manba_kaliti,
        channel_type=kanal_turi,
        db_path=db_path,
    )
    if item["status"] == "draft":
        item = database.request_content_queue_approval(
            item["id"], egasi_id, item["version"], db_path=db_path
        )
    return item


def qoralamani_tahrirlash(
    item_id,
    *,
    egasi_id,
    expected_version,
    brend,
    platforma,
    manzil,
    reja_vaqti,
    ommaviy_maydonlar,
    kanal_turi=None,
    db_path=database.DB_PATH,
):
    item = database.update_content_queue_draft(
        item_id,
        egasi_id,
        expected_version,
        brand=brend,
        platform=platforma,
        destination=manzil,
        scheduled_at=reja_vaqti,
        public_fields=ommaviy_maydonlar,
        channel_type=kanal_turi,
        db_path=db_path,
    )
    if item["status"] == "draft":
        item = database.request_content_queue_approval(
            item["id"], egasi_id, item["version"], db_path=db_path
        )
    return item


def tasdiq_matnini_korsatish(item):
    """Telegram ko'rinishini faqat ommaviy ruxsat etilgan maydonlardan tuzadi."""
    vaqt = datetime.fromisoformat(item["scheduled_at"].replace("Z", "+00:00"))
    mahalliy_vaqt = vaqt.astimezone(TOSHKENT).strftime("%Y-%m-%d %H:%M")
    kanal_turi = ""
    if item.get("brand") == "Dominant FX" and item.get("channel_type") in {"open", "vip"}:
        tur_nomi = "Ochiq test kanali" if item["channel_type"] == "open" else "VIP test kanali (yopiq)"
        kanal_turi = f"Kanal turi: {tur_nomi}\n"
    platforma = "Ichki qoralama" if item["platform"] == "internal" else item["platform"]
    matn_turi = "Ichki saqlanadigan matn" if item["platform"] == "internal" else "Ommaga chiqadigan matn"
    sarlavha = "Ichki kontent qoralamasi" if item["platform"] == "internal" else "Nashr qoralamasi"
    return (
        f"📝 {sarlavha} #{item['id']}\n"
        f"Brend: {item['brand']}\n"
        f"{kanal_turi}"
        f"Platforma: {platforma}\n"
        f"Kanal yoki manzil: {item['destination']}\n"
        f"Reja vaqti: {mahalliy_vaqt} (Toshkent)\n"
        f"Versiya: {item['version']}\n\n"
        f"{matn_turi}:\n"
        f"{item['content']}"
    )


def navbat_matnini_tuzish(items):
    if not items:
        return "Kontent navbatida qoralama yo'q."
    qatorlar = ["Kontent navbati:"]
    for item in items:
        urinish_holati = item.get("publication_attempt_status")
        if urinish_holati in {"sending", "failed"}:
            urinish_raqami = item.get("publication_attempt_no") or 1
            holat = (
                f"tekshirish kerak, urinish {urinish_raqami}; "
                f"/post_check {item['id']}"
            )
        elif item.get("last_publication_resolution") == "owner_confirmed_not_sent":
            holat = (
                "yuborilmadi deb tekshirildi; "
                f"/post_retry {item['id']} bilan qayta yuborish mumkin"
            )
        else:
            holat = HOLAT_NOMLARI.get(item["status"], item["status"])
        xabar_id = item.get("external_message_id")
        id_qismi = f" | xabar ID: {xabar_id}" if xabar_id else ""
        qatorlar.append(
            f"#{item['id']} | {item['brand']} | {item['destination']} | "
            f"{holat} | {item['version']}-versiya{id_qismi}"
        )
    return "\n".join(qatorlar)
