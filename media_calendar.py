"""Kontent kalendari, haftalik tayyorlov byudjeti va band vaqtga mos joylash."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import ai_planner
import content_queue
import database
import fiscaluxe_media


TOSHKENT = ZoneInfo("Asia/Tashkent")
KUNLIK_BOSHLANISH = "08:00"
KUNLIK_TUGASH = "22:00"
_HOLAT_UZ = {
    "draft": "qoralama",
    "pending_approval": "tasdiq kutilmoqda",
    "approved": "tasdiqlangan",
    "rejected": "rad etilgan",
    "published": "e'lon qilingan",
    "cancelled": "bekor qilingan",
}
_TAYYORLOV_HOLAT_UZ = {
    "scheduled": "rejalashtirilgan",
    "completed": "bajarilgan",
    "cancelled": "bekor qilingan",
}


class MediaCalendarError(Exception):
    """Kontent kalendari uchun egaga ko'rsatiladigan xavfsiz xato."""


def _vaqtni_tekshirish(qiymat, nom):
    try:
        daqiqa = ai_planner._vaqt_daqiqasini_olish(qiymat)
    except ValueError as xato:
        raise MediaCalendarError(f"{nom}: {xato}") from None
    return daqiqa


def _oraliqni_tekshirish(matn):
    if not isinstance(matn, str) or matn.count("-") != 1:
        raise MediaCalendarError("Vaqt oralig'i HH:MM-HH:MM shaklida bo'lishi kerak.")
    boshlanish, tugash = (qism.strip() for qism in matn.split("-", 1))
    if _vaqtni_tekshirish(boshlanish, "Boshlanish vaqti") >= _vaqtni_tekshirish(tugash, "Tugash vaqti"):
        raise MediaCalendarError("Vaqt oralig'i tugashi boshlanishidan keyin bo'lishi kerak.")
    return boshlanish, tugash


def _hafta_boshi(sana):
    return (sana - timedelta(days=sana.weekday())).isoformat()


def _daqiqani_vaqtga_aylantirish(daqiqalar):
    return f"{daqiqalar // 60:02d}:{daqiqalar % 60:02d}"


def _hozir_toshkent():
    return datetime.now(TOSHKENT).replace(second=0, microsecond=0)


def _nashr_vaqtini_olish(item):
    try:
        vaqt = datetime.fromisoformat(item["scheduled_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        raise MediaCalendarError("Postning rejalashtirilgan nashr vaqti yaroqsiz.") from None
    if vaqt.tzinfo is None or vaqt.utcoffset() is None:
        raise MediaCalendarError("Post nashr vaqti vaqt mintaqasiga ega bo'lishi kerak.")
    return vaqt.astimezone(TOSHKENT)


def haftalik_byudjetni_belgilash(owner_id, week_start, budget_minutes, db_path=database.DB_PATH):
    try:
        return database.set_media_weekly_budget(
            owner_id, week_start, budget_minutes, db_path=db_path
        )
    except (ValueError, database.DatabaseError) as xato:
        raise MediaCalendarError(str(xato)) from None


def tayyorlovni_rejalashtirish(
    owner_id,
    content_id,
    duration_minutes,
    *,
    start_date=None,
    available_from=KUNLIK_BOSHLANISH,
    available_until=KUNLIK_TUGASH,
    now=None,
    db_path=database.DB_PATH,
):
    """Nashrdan oldingi bo'sh interval va haftalik media byudjetidan joy tanlaydi."""
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int):
        raise MediaCalendarError("Tayyorlov vaqti butun daqiqada kiritilishi kerak.")
    if not 1 <= duration_minutes <= 1440:
        raise MediaCalendarError("Tayyorlov vaqti 1 dan 1440 daqiqagacha bo'lishi kerak.")
    vaqt_boshi, vaqt_tugashi = _oraliqni_tekshirish(f"{available_from}-{available_until}")
    start_minute = _vaqtni_tekshirish(vaqt_boshi, "Boshlanish vaqti")
    end_minute = _vaqtni_tekshirish(vaqt_tugashi, "Tugash vaqti")
    joriy_vaqt = now.astimezone(TOSHKENT) if now is not None else _hozir_toshkent()
    try:
        birinchi_sana = date.fromisoformat(start_date) if start_date else joriy_vaqt.date()
    except (TypeError, ValueError):
        raise MediaCalendarError("Boshlang'ich sana YYYY-MM-DD shaklida bo'lishi kerak.") from None
    if birinchi_sana.isoformat() != start_date and start_date is not None:
        raise MediaCalendarError("Boshlang'ich sana YYYY-MM-DD shaklida bo'lishi kerak.")
    if birinchi_sana < joriy_vaqt.date():
        raise MediaCalendarError("Tayyorlov uchun o'tgan sana tanlanmaydi.")
    try:
        item = database.get_content_queue_item(content_id, owner_id, db_path=db_path)
    except (ValueError, database.DatabaseError) as xato:
        raise MediaCalendarError(str(xato)) from None
    if item is None:
        raise MediaCalendarError("Bu ID bilan egaga tegishli media qoralamasi topilmadi.")
    if item["status"] in {"published", "cancelled", "rejected"}:
        raise MediaCalendarError("Yakunlangan yoki bekor qilingan postga tayyorlov rejalab bo'lmaydi.")
    nashr_vaqti = _nashr_vaqtini_olish(item)
    if nashr_vaqti <= joriy_vaqt:
        raise MediaCalendarError("Tayyorlov faqat kelajakdagi nashr vaqti uchun rejalashtiriladi.")
    if birinchi_sana > nashr_vaqti.date():
        raise MediaCalendarError("Boshlang'ich sana post nashridan keyin bo'lmasligi kerak.")
    if (nashr_vaqti.date() - birinchi_sana).days > 365:
        raise MediaCalendarError("Tayyorlovni nashrdan oldingi bir yil ichida joylashtiring.")

    try:
        avvalgi = database.get_media_preparation_for_queue(owner_id, content_id, db_path=db_path)
    except database.DatabaseError as xato:
        raise MediaCalendarError(str(xato)) from None
    if avvalgi is not None and avvalgi["status"] == "completed":
        raise MediaCalendarError("Bu postning tayyorlovi allaqachon bajarilgan.")

    byudjetsiz_hafta = None
    byudjet_oshgan_holat = None
    hafta_byudjeti_topildi = False
    for kun_soni in range((nashr_vaqti.date() - birinchi_sana).days + 1):
        sana = birinchi_sana + timedelta(days=kun_soni)
        sana_matni = sana.isoformat()
        hafta = _hafta_boshi(sana)
        try:
            byudjet = database.get_media_weekly_budget(owner_id, hafta, db_path=db_path)
        except (ValueError, database.DatabaseError) as xato:
            raise MediaCalendarError(str(xato)) from None
        if byudjet is None:
            byudjetsiz_hafta = byudjetsiz_hafta or hafta
            continue
        hafta_byudjeti_topildi = True
        shu_haftadagi_oldingi = (
            avvalgi["duration_minutes"]
            if avvalgi is not None
            and avvalgi["status"] == "scheduled"
            and _hafta_boshi(date.fromisoformat(avvalgi["preparation_date"])) == hafta
            else 0
        )
        requested_total = byudjet["planned_minutes"] - shu_haftadagi_oldingi + duration_minutes
        if requested_total > byudjet["budget_minutes"]:
            byudjet_oshgan_holat = (hafta, requested_total, byudjet["budget_minutes"])
            continue

        kun_boshi = start_minute
        kun_tugashi = end_minute
        if sana == joriy_vaqt.date():
            hozir_daqiqa = joriy_vaqt.hour * 60 + joriy_vaqt.minute
            kun_boshi = max(kun_boshi, hozir_daqiqa)
        if sana == nashr_vaqti.date():
            kun_tugashi = min(kun_tugashi, nashr_vaqti.hour * 60 + nashr_vaqti.minute)
        if kun_boshi >= kun_tugashi:
            continue

        try:
            busy = database.get_busy_intervals(sana_matni, db_path=db_path)
            if avvalgi is not None:
                busy = [
                    band for band in busy
                    if not (
                        band.get("busy_type") == "media_preparation"
                        and band.get("content_queue_id") == content_id
                    )
                ]
            intervals = ai_planner.bosh_vaqt_oraliqlarini_hisoblash(
                _daqiqani_vaqtga_aylantirish(kun_boshi),
                _daqiqani_vaqtga_aylantirish(kun_tugashi),
                busy,
            )
        except (ValueError, database.DatabaseError) as xato:
            raise MediaCalendarError(str(xato)) from None

        for slot_start, slot_end in intervals:
            if slot_end - slot_start < duration_minutes:
                continue
            prepare_start = slot_start
            prepare_end = slot_start + duration_minutes
            try:
                return database.reserve_media_preparation(
                    owner_id,
                    content_id,
                    sana_matni,
                    _daqiqani_vaqtga_aylantirish(prepare_start),
                    _daqiqani_vaqtga_aylantirish(prepare_end),
                    duration_minutes,
                    db_path=db_path,
                )
            except database.ScheduleConflictError:
                continue
            except (ValueError, database.DatabaseError) as xato:
                raise MediaCalendarError(str(xato)) from None

    if byudjet_oshgan_holat is not None:
        hafta, rejalangan, chegara = byudjet_oshgan_holat
        raise MediaCalendarError(
            f"{hafta} haftasida media byudjeti oshadi: {rejalangan}/{chegara} daqiqa. "
            "Vaqt bloki saqlanmadi; byudjetni yoki davomiylikni o'zgartiring."
        )
    if byudjetsiz_hafta is not None and not hafta_byudjeti_topildi:
        raise MediaCalendarError(
            f"{byudjetsiz_hafta} haftasi uchun media byudjeti belgilanmagan. "
            "Avval /media_budget buyrug'ini ishlating."
        )
    raise MediaCalendarError(
        f"Nashr vaqtidan oldin {duration_minutes} daqiqalik bo'sh interval topilmadi. "
        "Keyingi sana, kengroq vaqt oralig'i yoki nashr vaqtini tanlang."
    )


def kontent_kalendarini_olish(owner_id, week_date=None, db_path=database.DB_PATH):
    try:
        return database.get_content_calendar(owner_id, week_date, db_path=db_path)
    except (ValueError, database.DatabaseError) as xato:
        raise MediaCalendarError(str(xato)) from None


def kalendar_matnini_tuzish(kalendar):
    hafta = date.fromisoformat(kalendar["week_start"])
    yil, hafta_raqami, _ = hafta.isocalendar()
    qatorlar = [
        f"Kontent kalendari: {yil}-yil, {hafta_raqami}-hafta "
        f"({kalendar['week_start']} — {kalendar['week_end']}; Asia/Tashkent)."
    ]
    byudjet = kalendar["budget"]
    if byudjet is None:
        qatorlar.append(
            f"Media tayyorlov byudjeti belgilanmagan. Sozlash: /media_budget {kalendar['week_start']} | daqiqa"
        )
    else:
        qatorlar.append(
            f"Tayyorlov byudjeti: {byudjet['planned_minutes']}/{byudjet['budget_minutes']} daqiqa."
        )
        if byudjet["over_budget_minutes"]:
            qatorlar.append(
                f"Byudjet {byudjet['over_budget_minutes']} daqiqaga oshgan; yangi tayyorlov joylanmaydi."
            )
        else:
            qatorlar.append(f"Qolgan tayyorlov vaqti: {byudjet['remaining_minutes']} daqiqa.")
    if not kalendar["items"]:
        qatorlar.append("Bu haftada rejalashtirilgan kontent topilmadi.")
        return "\n".join(qatorlar)

    for item in kalendar["items"]:
        nashr = _nashr_vaqtini_olish(item)
        holat_nomi = _HOLAT_UZ.get(item["status"], "noma'lum")
        qatorlar.extend(
            [
                "",
                f"#{item['id']} | {item['brand']} | {item['platform']} | {item['destination']}",
                f"Nashr: {nashr.strftime('%Y-%m-%d %H:%M')} (Asia/Tashkent) | "
                f"Holat: {holat_nomi}",
            ]
        )
        if item.get("preparation_id") is None:
            qatorlar.append("Tayyorlov: rejalashtirilmagan.")
        else:
            tayyorlov_holati = _TAYYORLOV_HOLAT_UZ.get(item["preparation_status"], "noma'lum")
            qatorlar.append(
                f"Tayyorlov: {item['preparation_date']} {item['preparation_start']}–"
                f"{item['preparation_end']} ({item['preparation_minutes']} daqiqa, "
                f"{tayyorlov_holati})."
            )
    return "\n".join(qatorlar)


def nashr_vaqtini_kochirish(owner_id, content_id, scheduled_at, *, now=None, db_path=database.DB_PATH):
    """Post vaqtini o'zgartirib, oldingi tasdiqni bekor va yangisini talab qiladi."""
    try:
        item = database.get_content_queue_item(content_id, owner_id, db_path=db_path)
    except (ValueError, database.DatabaseError) as xato:
        raise MediaCalendarError(str(xato)) from None
    if item is None:
        raise MediaCalendarError("Bu ID bilan egaga tegishli post topilmadi.")
    try:
        new_datetime = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise MediaCalendarError("Yangi nashr vaqti vaqt mintaqasi bilan ISO shaklida bo'lishi kerak.") from None
    if new_datetime.tzinfo is None or new_datetime.utcoffset() is None:
        raise MediaCalendarError("Yangi nashr vaqtida +05:00 kabi vaqt mintaqasi bo'lishi kerak.")
    joriy_vaqt = now.astimezone(TOSHKENT) if now is not None else _hozir_toshkent()
    if new_datetime.astimezone(TOSHKENT) <= joriy_vaqt:
        raise MediaCalendarError("Yangi nashr vaqti kelajakda bo'lishi kerak.")

    preparation = database.get_media_preparation_for_queue(owner_id, content_id, db_path=db_path)
    if preparation is not None and preparation["status"] == "scheduled":
        tayyorlov_tugashi = datetime.combine(
            date.fromisoformat(preparation["preparation_date"]),
            datetime.strptime(preparation["end_time"], "%H:%M").time(),
            tzinfo=TOSHKENT,
        )
        if tayyorlov_tugashi > new_datetime.astimezone(TOSHKENT):
            raise MediaCalendarError(
                "Yangi nashr vaqti tayyorlov blokidan oldin. Avval /media_prepare bilan tayyorlovni ko'chiring."
            )

    if item.get("brand") == "Fiscaluxe":
        try:
            campaign = database.get_fiscaluxe_media_campaign_for_queue(
                content_id, owner_id, db_path=db_path
            )
        except (ValueError, database.DatabaseError) as xato:
            raise MediaCalendarError(str(xato)) from None
        if campaign is None or not campaign.get("source_valid"):
            raise MediaCalendarError("Fiscaluxe manbasi o'zgargan yoki ruxsati amaldagi emas.")
        try:
            fiscaluxe_media.tahrirlangan_matnni_tekshirish(
                item["public_fields"].get("body", ""), campaign
            )
        except fiscaluxe_media.FiscaluxeMediaError as xato:
            raise MediaCalendarError(str(xato)) from None

    try:
        return content_queue.qoralamani_tahrirlash(
            content_id,
            egasi_id=owner_id,
            expected_version=item["version"],
            brend=item["brand"],
            platforma=item["platform"],
            manzil=item["destination"],
            reja_vaqti=scheduled_at,
            ommaviy_maydonlar=item["public_fields"],
            kanal_turi=item.get("channel_type"),
            db_path=db_path,
        )
    except (ValueError, database.DatabaseError) as xato:
        raise MediaCalendarError(str(xato)) from None
