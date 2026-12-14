from datetime import date

import pytest

import ai_planner
import database


SINOV_SANASI = "2027-03-15"  # Dushanba, sana ataylab o'zgarmas qilib belgilangan.


def _dars_qosh(db_path, start_time, end_time, subject):
    return database.add_class_schedule(
        weekday=1,
        start_time=start_time,
        end_time=end_time,
        subject=subject,
        lesson_type="Ma'ruza",
        valid_from=SINOV_SANASI,
        valid_until=SINOV_SANASI,
        db_path=db_path,
    )


def test_vaqt_bloklari_migratsiyasi_qayta_bajarilishga_chidaydi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        versiya = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?", (3,)
        ).fetchone()[0]
        jadvallar = {
            qator[0]
            for qator in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert versiya == 1
    assert {"busy_intervals", "daily_plan_blocks"} <= jadvallar


def test_qisqa_oraliqdan_keyingi_sigadigan_oraliq_tanlanadi(sinov_bazasi):
    _dars_qosh(sinov_bazasi, "08:00", "10:20", "Birinchi dars")
    _dars_qosh(sinov_bazasi, "10:40", "14:00", "Ikkinchi dars")
    _dars_qosh(sinov_bazasi, "15:00", "18:00", "Uchinchi dars")

    bandlar = ai_planner._kunlik_band_vaqtlarni_olish(SINOV_SANASI, sinov_bazasi)
    oraliqlar = ai_planner.bosh_vaqt_oraliqlarini_hisoblash("08:00", "18:00", bandlar)
    assert oraliqlar == [(620, 640), (840, 900)]

    bloklar, sigmagan = ai_planner.vazifalarni_bosh_oraliqlarga_joylashtirish(
        [{"task_id": 14, "task_title": "Yarim soatlik vazifa", "duration_minutes": 30}],
        oraliqlar,
    )
    assert not sigmagan
    assert bloklar == [{
        "task_id": 14,
        "task_title": "Yarim soatlik vazifa",
        "duration_minutes": 30,
        "start_time": "14:00",
        "end_time": "14:30",
    }]


def test_ai_reja_vazifani_real_dars_oraliqlariga_joylaydi(sinov_bazasi, monkeypatch):
    _dars_qosh(sinov_bazasi, "08:00", "10:20", "Birinchi dars")
    _dars_qosh(sinov_bazasi, "10:40", "14:00", "Ikkinchi dars")
    _dars_qosh(sinov_bazasi, "15:00", "18:00", "Uchinchi dars")
    task = database.add_task("Yarim soatlik vazifa", "Universitet", db_path=sinov_bazasi)
    monkeypatch.setattr(ai_planner, "_bugungi_sana", lambda _zona: date.fromisoformat(SINOV_SANASI))
    monkeypatch.setattr(ai_planner, "_profilni_oqish", lambda: {})
    monkeypatch.setattr(
        ai_planner,
        "_geminidan_json_olish",
        lambda _sorov, _byudjet, **_kwargs: ({
            "tasks": [{
                "task_id": task["id"],
                "duration_minutes": 30,
                "reason": "Muhim vazifa",
            }],
            "total_minutes": 30,
            "summary": "Sinov xulosasi",
        }, "gemini-sinov"),
    )

    taklif = ai_planner.reja_taklifini_tuzish(
        available_minutes=60,
        db_path=sinov_bazasi,
        available_from="08:00",
        available_until="18:00",
    )
    assert taklif.task_blocks[0]["start_time"] == "14:00"
    assert taklif.task_blocks[0]["end_time"] == "14:30"
    assert "14:00-14:30" in taklif.content


def test_joylashtirish_qayta_tartiblash_bilan_kop_vazifani_sigdiradi():
    bloklar, sigmagan = ai_planner.vazifalarni_bosh_oraliqlarga_joylashtirish(
        [
            {"task_id": 1, "task_title": "Qisqa vazifa", "duration_minutes": 30},
            {"task_id": 2, "task_title": "Uzun vazifa", "duration_minutes": 40},
        ],
        [(600, 640), (700, 730)],
    )
    assert not sigmagan
    assert [(b["task_id"], b["start_time"], b["end_time"]) for b in bloklar] == [
        (2, "10:00", "10:40"),
        (1, "11:40", "12:10"),
    ]


def test_qolda_kiritilgan_band_vaqt_bosh_oraliqdan_ayiriladi(sinov_bazasi):
    database.add_busy_interval(SINOV_SANASI, "09:00", "09:30", "Shaxsiy ish", db_path=sinov_bazasi)
    bandlar = ai_planner._kunlik_band_vaqtlarni_olish(SINOV_SANASI, sinov_bazasi)
    assert ai_planner.bosh_vaqt_oraliqlarini_hisoblash("08:00", "10:00", bandlar) == [
        (480, 540), (570, 600)
    ]


def test_kun_toliq_band_bolsa_reja_saqlanmaydi(sinov_bazasi):
    _dars_qosh(sinov_bazasi, "08:00", "18:00", "To'liq kunlik dars")
    bandlar = ai_planner._kunlik_band_vaqtlarni_olish(SINOV_SANASI, sinov_bazasi)
    oraliqlar = ai_planner.bosh_vaqt_oraliqlarini_hisoblash("08:00", "18:00", bandlar)
    assert oraliqlar == []
    bloklar, _ = ai_planner.vazifalarni_bosh_oraliqlarga_joylashtirish(
        [{"task_id": 1, "task_title": "Vazifa", "duration_minutes": 30}], oraliqlar
    )
    assert bloklar == []

    with pytest.raises(ValueError, match="kamida bitta vaqt bloki"):
        database.save_daily_plan_with_blocks(
            "Bo'sh reja", "sinov", SINOV_SANASI, bloklar, db_path=sinov_bazasi
        )
    assert database.get_daily_plan(SINOV_SANASI, db_path=sinov_bazasi) is None


def test_tasdiqdan_oldin_qoshilgan_dars_rejani_boshqa_oraliqqa_kochirtiradi(sinov_bazasi):
    task = database.add_task("Tayyorgarlik", "Universitet", db_path=sinov_bazasi)
    _dars_qosh(sinov_bazasi, "08:00", "10:20", "Birinchi dars")
    _dars_qosh(sinov_bazasi, "10:50", "14:00", "Ikkinchi dars")
    _dars_qosh(sinov_bazasi, "15:00", "18:00", "Uchinchi dars")

    vazifa = {
        "task_id": task["id"],
        "task_title": task["title"],
        "domain": task["domain"],
        "deadline": None,
        "reason": "Muhim vazifa",
        "duration_minutes": 30,
    }
    dastlabki = ai_planner.vazifalarni_bosh_oraliqlarga_joylashtirish(
        [{"task_id": vazifa["task_id"], "task_title": vazifa["task_title"], "duration_minutes": 30}],
        ai_planner.bosh_vaqt_oraliqlarini_hisoblash(
            "08:00", "18:00", ai_planner._kunlik_band_vaqtlarni_olish(SINOV_SANASI, sinov_bazasi)
        ),
    )[0]
    assert dastlabki[0]["start_time"] == "10:20"

    taklif = ai_planner.PlanTaklifi(
        content="Dastlabki taklif",
        model="sinov",
        plan_date=SINOV_SANASI,
        available_minutes=60,
        total_minutes=30,
        task_ids=(task["id"],),
        available_from="08:00",
        available_until="18:00",
        task_blocks=tuple(dastlabki),
        task_details=(vazifa,),
        progress_summary="0/1 bajarildi (0.0 foiz)",
        summary="Sinov xulosasi",
    )

    _dars_qosh(sinov_bazasi, "10:20", "10:30", "Yangi qo'shilgan dars")
    with pytest.raises(database.ScheduleConflictError):
        database.save_daily_plan_with_blocks(
            taklif.content,
            model=taklif.model,
            plan_date=taklif.plan_date,
            blocks=list(taklif.task_blocks),
            db_path=sinov_bazasi,
        )
    assert database.get_daily_plan(SINOV_SANASI, db_path=sinov_bazasi) is None

    yangilangan = ai_planner.reja_vaqtlarini_qayta_hisoblash(taklif, sinov_bazasi)
    assert yangilangan is not None
    assert yangilangan.task_blocks[0]["start_time"] == "14:00"
    assert "14:00-14:30" in yangilangan.content

    database.save_daily_plan_with_blocks(
        yangilangan.content,
        model=yangilangan.model,
        plan_date=yangilangan.plan_date,
        blocks=list(yangilangan.task_blocks),
        db_path=sinov_bazasi,
    )
    saqlangan = database.get_daily_plan(SINOV_SANASI, db_path=sinov_bazasi)
    bloklar = database.get_daily_plan_blocks(SINOV_SANASI, db_path=sinov_bazasi)
    assert "14:00-14:30" in saqlangan["content"]
    assert bloklar[0]["start_time"] == "14:00"
