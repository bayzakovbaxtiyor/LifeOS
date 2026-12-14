"""Ruxsatli manbalardan fayl orqali kelgan grant va yangilik metama'lumoti."""

import hashlib
import json
from urllib.parse import urlparse

import database


ENG_KATTA_FAYL = 1024 * 1024
ENG_KATTA_YOZUV = 200
_TELEGRAM_DOMENLARI = {"telegram.org", "t.me", "telegram.me"}


class SourceDigestError(Exception):
    """Manba dayjestini xavfsiz tekshirish yoki import qilish xatosi."""


def _matn(qiymat, nom, uzunlik):
    if not isinstance(qiymat, str) or not qiymat.strip():
        raise SourceDigestError(f"{nom} bo'sh bo'lmasligi kerak.")
    qiymat = qiymat.strip()
    if len(qiymat) > uzunlik:
        raise SourceDigestError(f"{nom} {uzunlik} belgidan oshmasligi kerak.")
    return qiymat


def _web_havolani_tekshirish(qiymat, nom):
    qiymat = _matn(qiymat, nom, 2000)
    parsed = urlparse(qiymat)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host:
        raise SourceDigestError(f"{nom} http yoki https havolasi bo'lishi kerak.")
    if any(host == domain or host.endswith("." + domain) for domain in _TELEGRAM_DOMENLARI):
        raise SourceDigestError(
            "Telegram postlari bu dayjest oqimida olinmaydi yoki qayta ishlanmaydi."
        )
    if parsed.username or parsed.password:
        raise SourceDigestError(f"{nom} ichida kirish ma'lumotlari bo'lmasligi kerak.")
    return qiymat


def _sana(qiymat, nom):
    if qiymat is None or qiymat == "":
        return None
    try:
        return database._sanani_tekshirish(qiymat, nom)
    except ValueError as xato:
        raise SourceDigestError(str(xato)) from xato


def json_faylni_import_qilish(fayl_baytlari, confirmed_by, db_path=database.DB_PATH):
    """JSON metadata faylini tekshiradi, keyin bitta tranzaksiyada import qiladi.

    Bu modul internetga ulanmaydi va ai_router ni chaqirmaydi. Egasi fayl
    importidan oldin ruxsatni alohida buyruq bilan tasdiqlashi kerak.
    """
    if not isinstance(fayl_baytlari, (bytes, bytearray)):
        raise SourceDigestError("JSON fayl bayt ko'rinishida bo'lishi kerak.")
    fayl_baytlari = bytes(fayl_baytlari)
    if not 1 <= len(fayl_baytlari) <= ENG_KATTA_FAYL:
        raise SourceDigestError("JSON fayl hajmi 1 baytdan 1 megabaytgacha bo'lishi kerak.")
    try:
        payload = json.loads(fayl_baytlari.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as xato:
        raise SourceDigestError("Fayl UTF-8 kodlangan to'g'ri JSON bo'lishi kerak.") from xato
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise SourceDigestError("JSON faylda schema_version: 1 bo'lishi kerak.")

    source = payload.get("source")
    if not isinstance(source, dict):
        raise SourceDigestError("JSON faylda source bo'limi bo'lishi kerak.")
    source_kind = source.get("source_kind")
    if source_kind not in {"official_page", "official_feed", "owner_file"}:
        raise SourceDigestError("Manba turi rasmiy sahifa, rasmiy tasma yoki egasi bergan fayl bo'lishi kerak.")
    source_key = _matn(source.get("source_key"), "Manba kaliti", 255)
    publisher = _matn(source.get("publisher"), "Nashriyot nomi", 200)
    original_url = source.get("original_url")
    if source_kind == "owner_file":
        if original_url not in (None, ""):
            raise SourceDigestError("Egasi bergan mahalliy faylning original_url maydoni bo'sh bo'lishi kerak.")
        original_url = None
        expected_platform_status = "not_applicable"
        expected_platform_method = "owner_provided_file"
    else:
        original_url = _web_havolani_tekshirish(original_url, "Rasmiy manba havolasi")
        expected_platform_status = "reviewed_and_allowed"
        expected_platform_method = (
            "manual_metadata" if source_kind == "official_page" else "official_feed_export"
        )

    platform_status = source.get("platform_permission_status")
    if platform_status != expected_platform_status:
        raise SourceDigestError("Platformadan foydalanish sharti ko'rsatilgan manba turiga mos emas.")
    platform_source = _matn(source.get("platform_permission_source"), "Platforma sharti manbasi", 1000)
    if source_kind != "owner_file":
        platform_source = _web_havolani_tekshirish(platform_source, "Platforma sharti havolasi")
    elif platform_source.casefold() not in {
        "mahalliy fayl; platforma sharti qo'llanilmaydi",
        "mahalliy fayl; platforma sharti qo'llanilmaydi.",
    }:
        raise SourceDigestError("Mahalliy faylda platforma sharti qo'llanilmasligi aniq yozilsin.")

    if source.get("content_permission_status") != "approved":
        raise SourceDigestError("Kontent egasi ruxsati JSON da approved deb belgilanmagan.")
    content_source = _matn(
        source.get("content_permission_source"), "Kontent egasi ruxsati manbasi", 1000
    )
    acquisition = source.get("acquisition_method")
    if acquisition != expected_platform_method:
        raise SourceDigestError("Materialni olish usuli manba turiga mos kelmaydi.")

    items = payload.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= ENG_KATTA_YOZUV:
        raise SourceDigestError("JSON faylda 1 dan 200 tagacha items yozuvi bo'lishi kerak.")
    checked_items = []
    seen_ids = set()
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise SourceDigestError(f"{index}-e'lon maydonlardan tuzilgan bo'lishi kerak.")
        external_id = _matn(item.get("external_id"), "E'lon ID si", 255)
        if external_id in seen_ids:
            raise SourceDigestError(f"{index}-e'lon takroriy ID ishlatgan.")
        seen_ids.add(external_id)
        item_type = item.get("item_type")
        if item_type not in {"grant", "ad", "news"}:
            raise SourceDigestError(f"{index}-e'lon turi grant, ad yoki news bo'lishi kerak.")
        item_url = _web_havolani_tekshirish(item.get("original_url"), "E'lon havolasi")
        checked_items.append({
            "external_id": external_id,
            "item_type": item_type,
            "title": _matn(item.get("title"), "E'lon sarlavhasi", 300),
            "original_url": item_url,
            "published_date": _sana(item.get("published_date"), "E'lon sanasi"),
            "deadline": _sana(item.get("deadline"), "E'lon muddati"),
            "importance_reason": _matn(item.get("importance_reason"), "Ahamiyat sababi", 1000),
            "summary": item.get("summary", ""),
        })

    source_row = {
        "source_key": source_key,
        "source_kind": source_kind,
        "publisher": publisher,
        "original_url": original_url,
        "platform_permission_status": platform_status,
        "platform_permission_source": platform_source,
        "content_permission_status": "approved",
        "content_permission_source": content_source,
        "acquisition_method": acquisition,
    }
    cursor = source.get("cursor")
    if cursor is None or not str(cursor).strip():
        cursor = "sha256:" + hashlib.sha256(fayl_baytlari).hexdigest()
    else:
        cursor = _matn(str(cursor), "Import belgisi", 500)
    try:
        return database.import_authorized_digest(
            source_row,
            checked_items,
            confirmed_by=confirmed_by,
            cursor=cursor,
            db_path=db_path,
        )
    except (database.DatabaseError, ValueError) as xato:
        raise SourceDigestError(str(xato)) from xato


def manbalarni_korish(db_path=database.DB_PATH):
    """Telegram katalogini qaytaradi; bu funksiya post yoki kanalga ulanmaydi."""
    return database.get_channels_registry(db_path)


def dayjestni_korish(item_type="grant", limit=50, db_path=database.DB_PATH):
    """Faqat qayta ishlash ruxsati tasdiqlangan dayjest yozuvlarini ko'rsatadi."""
    return database.get_digest_items(item_type=item_type, limit=limit, db_path=db_path)
