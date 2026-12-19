from datetime import datetime
from zoneinfo import ZoneInfo

import ai_planner
import content_queue
import database
import media_calendar
import pytest


EGASI_ID = 7331001
SINOV_SANASI = "2026-12-16"
HOZIR = datetime(2026, 12, 16, 8, 0, tzinfo=ZoneInfo("Asia/Tashkent"))


def _post_yaratish(db_path, scheduled_at="2026-12-16T12:00:00+05:00"):
    return content_queue.qoralamani_yaratish(
        egasi_id=EGASI_ID,
        brend="Hisobot",
        platforma="telegram",
        manzil="@lifeos_sinov",
        reja_vaqti=scheduled_at,
        ommaviy_maydonlar={"title": "Media sinovi", "body": "Ochiq sinov matni."},
        db_path=db_path,
    )


def _haftalik_byudjet(db_path, minutes=120):
    return database.set_media_weekly_budget(
        EGASI_ID, "2026-12-14", minutes, db_path=db_path
    )


def test_tayyorlov_dars_vaqtidan_keyingi_bosh_oraliqqa_joylashadi(
    sinov_bazasi,
):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi)
    database.add_class_schedule(
        weekday=3,
        start_time="08:00",
        end_time="09:00",
        subject="Matematika",
        lesson_type="Ma'ruza",
        valid_from=SINOV_SANASI,
        db_path=sinov_bazasi,
    )

    block = media_calendar.tayyorlovni_rejalashtirish(
        EGASI_ID,
        post["id"],
        30,
        start_date=SINOV_SANASI,
        available_from="08:00",
        available_until="12:00",
        now=HOZIR,
        db_path=sinov_bazasi,
    )

    assert block["preparation_date"] == SINOV_SANASI
    assert block["start_time"] == "09:00"
    assert block["end_time"] == "09:30"
    assert block["duration_minutes"] == 30
    assert block["planned_minutes"] == 30
    busy = database.get_busy_intervals(SINOV_SANASI, db_path=sinov_bazasi)
    assert any(
        band.get("busy_type") == "media_preparation"
        and band["content_queue_id"] == post["id"]
        for band in busy
    )
    assert ai_planner.bosh_vaqt_oraliqlarini_hisoblash(
        "08:00", "12:00", busy
    ) == [(570, 720)]


def test_byudjet_oshishi_yangi_tayyorlovni_saqlamaydi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi, minutes=20)

    with pytest.raises(media_calendar.MediaCalendarError, match="byudjeti oshadi"):
        media_calendar.tayyorlovni_rejalashtirish(
            EGASI_ID,
            post["id"],
            30,
            start_date=SINOV_SANASI,
            now=HOZIR,
            db_path=sinov_bazasi,
        )

    assert database.get_media_preparation_for_queue(
        EGASI_ID, post["id"], db_path=sinov_bazasi
    ) is None
    budget = database.get_media_weekly_budget(
        EGASI_ID, "2026-12-14", db_path=sinov_bazasi
    )
    assert budget["planned_minutes"] == 0
    assert budget["budget_minutes"] == 20


def test_kalendar_nashr_va_tayyorlov_vaqtini_alohida_korsatadi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi)
    media_calendar.tayyorlovni_rejalashtirish(
        EGASI_ID,
        post["id"],
        30,
        start_date=SINOV_SANASI,
        available_from="08:00",
        available_until="12:00",
        now=HOZIR,
        db_path=sinov_bazasi,
    )

    calendar = media_calendar.kontent_kalendarini_olish(
        EGASI_ID, SINOV_SANASI, db_path=sinov_bazasi
    )
    text = media_calendar.kalendar_matnini_tuzish(calendar)

    assert calendar["week_start"] == "2026-12-14"
    assert calendar["budget"]["planned_minutes"] == 30
    assert "Nashr: 2026-12-16 12:00 (Asia/Tashkent)" in text
    assert "Tayyorlov: 2026-12-16 08:00–08:30 (30 daqiqa, rejalashtirilgan)." in text
    assert "Holat: tasdiq kutilmoqda" in text


def test_nashr_vaqtini_kochirish_eski_tasdiqni_bekor_qiladi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    eski_token = post["confirmation_token"]
    old_version = post["version"]
    approved = database.approve_content_queue_item(
        post["id"], EGASI_ID, old_version, eski_token, db_path=sinov_bazasi
    )
    assert approved["status"] == "approved"

    changed = media_calendar.nashr_vaqtini_kochirish(
        EGASI_ID,
        post["id"],
        "2026-12-16T13:00:00+05:00",
        now=HOZIR,
        db_path=sinov_bazasi,
    )

    assert changed["status"] == "pending_approval"
    assert changed["version"] == old_version + 1
    assert changed["scheduled_at"] == "2026-12-16T08:00:00Z"
    assert changed["approved_scheduled_at"] is None
    with pytest.raises(database.ContentQueueConflictError, match="Tasdiq eskirgan"):
        database.approve_content_queue_item(
            post["id"], EGASI_ID, old_version, eski_token, db_path=sinov_bazasi
        )


def test_nashrni_tayyorlovdan_oldinga_kochirib_bolmaydi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi)
    database.add_class_schedule(
        weekday=3,
        start_time="08:00",
        end_time="09:00",
        subject="Matematika",
        lesson_type="Ma'ruza",
        valid_from=SINOV_SANASI,
        db_path=sinov_bazasi,
    )
    media_calendar.tayyorlovni_rejalashtirish(
        EGASI_ID,
        post["id"],
        30,
        start_date=SINOV_SANASI,
        available_from="08:00",
        available_until="12:00",
        now=HOZIR,
        db_path=sinov_bazasi,
    )

    with pytest.raises(media_calendar.MediaCalendarError, match="tayyorlov blokidan oldin"):
        media_calendar.nashr_vaqtini_kochirish(
            EGASI_ID,
            post["id"],
            "2026-12-16T09:15:00+05:00",
            now=HOZIR,
            db_path=sinov_bazasi,
        )


def test_rad_etilgan_post_tayyorlov_vaqtini_byudjetdan_boshatadi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi)
    media_calendar.tayyorlovni_rejalashtirish(
        EGASI_ID, post["id"], 30, start_date=SINOV_SANASI,
        available_from="08:00", available_until="12:00", now=HOZIR, db_path=sinov_bazasi,
    )

    database.reject_content_queue_item(
        post["id"], EGASI_ID, post["version"], post["confirmation_token"],
        db_path=sinov_bazasi,
    )

    block = database.get_media_preparation_for_queue(EGASI_ID, post["id"], db_path=sinov_bazasi)
    budget = database.get_media_weekly_budget(EGASI_ID, "2026-12-14", db_path=sinov_bazasi)
    busy = database.get_busy_intervals(SINOV_SANASI, db_path=sinov_bazasi)
    assert block["status"] == "cancelled"
    assert budget["planned_minutes"] == 0
    assert not any(item.get("content_queue_id") == post["id"] for item in busy)


def test_bekor_qilingan_post_tayyorlov_vaqtini_byudjetdan_boshatadi(sinov_bazasi):
    post = _post_yaratish(sinov_bazasi)
    _haftalik_byudjet(sinov_bazasi)
    media_calendar.tayyorlovni_rejalashtirish(
        EGASI_ID, post["id"], 30, start_date=SINOV_SANASI,
        available_from="08:00", available_until="12:00", now=HOZIR, db_path=sinov_bazasi,
    )

    database.cancel_content_queue_item(
        post["id"], EGASI_ID, post["version"], post["confirmation_token"],
        db_path=sinov_bazasi,
    )

    block = database.get_media_preparation_for_queue(EGASI_ID, post["id"], db_path=sinov_bazasi)
    budget = database.get_media_weekly_budget(EGASI_ID, "2026-12-14", db_path=sinov_bazasi)
    busy = database.get_busy_intervals(SINOV_SANASI, db_path=sinov_bazasi)
    assert block["status"] == "cancelled"
    assert budget["planned_minutes"] == 0
    assert not any(item.get("content_queue_id") == post["id"] for item in busy)
