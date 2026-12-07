import json
from pathlib import Path

import pytest

import database
import hemis_sync


SAMPLE_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "samples"
    / "hemis_export_sample.json"
)


def _sample_data():
    return SAMPLE_PATH.read_bytes()


def _small_export():
    return {
        "format": "lifeos-hemis-json",
        "version": 1,
        "source": {"key": "otm-sinov", "name": "Sinov OTM eksporti"},
        "schedule": [
            {
                "identity": {
                    "course_code": "MAT-101",
                    "group_code": "241-23",
                    "lesson_code": "1",
                    "semester_code": "2026-1",
                },
                "weekday": 1,
                "start_time": "09:00",
                "end_time": "10:20",
                "subject": "Oliy matematika",
                "lesson_type": "Ma'ruza",
                "room": "204",
                "valid_from": "2026-09-01",
                "valid_until": "2027-01-31",
            }
        ],
        "deadlines": [
            {
                "identity": {
                    "course_code": "MAT-101",
                    "assignment_code": "AMALIY-01",
                },
                "subject": "Oliy matematika",
                "title": "1-amaliy ish",
                "due_date": "2026-12-20",
                "due_time": "18:00",
            }
        ],
    }


def _payload(hujjat):
    return json.dumps(hujjat, ensure_ascii=False).encode("utf-8")


def test_namunaviy_fayl_qayta_import_qilinganda_ozgarmaydi(sinov_bazasi):
    birinchi = hemis_sync.import_file(SAMPLE_PATH, db_path=sinov_bazasi)
    ikkinchi = hemis_sync.import_file(SAMPLE_PATH, db_path=sinov_bazasi)

    assert (birinchi["schedule_added"], birinchi["deadlines_added"]) == (2, 2)
    assert (
        ikkinchi["schedule_added"],
        ikkinchi["schedule_updated"],
        ikkinchi["schedule_unchanged"],
    ) == (0, 0, 2)
    assert (
        ikkinchi["deadlines_added"],
        ikkinchi["deadlines_updated"],
        ikkinchi["deadlines_unchanged"],
    ) == (0, 0, 2)
    holat = database.get_latest_academic_sync(sinov_bazasi)
    assert holat["live_check_status"] == "not_tested"
    assert holat["schedule_unchanged"] == 2


def test_ozgargan_vaqt_va_muddat_aynan_bitta_idni_yangilaydi(sinov_bazasi):
    boshlangich = _small_export()
    birinchi = hemis_sync.import_payload(_payload(boshlangich), db_path=sinov_bazasi)
    eski_dars = database.get_class_schedule(
        weekday=1, on_date="2026-12-07", db_path=sinov_bazasi
    )[0]
    eski_muddat = database.get_academic_deadlines(db_path=sinov_bazasi)[0]
    database.complete_academic_deadline(eski_muddat["id"], sinov_bazasi)

    yangisi = _small_export()
    yangisi["schedule"][0]["start_time"] = "10:30"
    yangisi["schedule"][0]["end_time"] = "11:50"
    yangisi["deadlines"][0]["due_date"] = "2026-12-22"
    ikkinchi = hemis_sync.import_payload(_payload(yangisi), db_path=sinov_bazasi)

    yangi_dars = database.get_class_schedule(
        weekday=1, on_date="2026-12-07", db_path=sinov_bazasi
    )[0]
    yangi_muddat = database.get_academic_deadline(eski_muddat["id"], sinov_bazasi)
    assert birinchi["schedule_added"] == 1
    assert ikkinchi["schedule_added"] == 0
    assert ikkinchi["schedule_updated"] == 1
    assert ikkinchi["deadlines_updated"] == 1
    assert yangi_dars["id"] == eski_dars["id"]
    assert yangi_dars["start_time"] == "10:30"
    assert yangi_muddat["due_date"] == "2026-12-22"
    assert yangi_muddat["status"] == "done"


def test_buzuq_fayl_oldingi_jadval_va_sinxron_holatini_saqlaydi(sinov_bazasi):
    hemis_sync.import_file(SAMPLE_PATH, db_path=sinov_bazasi)
    oldingi_holat = database.get_latest_academic_sync(sinov_bazasi)
    eski_son = len(database.get_class_schedule(
        weekday=1, on_date="2026-12-07", db_path=sinov_bazasi
    ))
    buzilgan = _small_export()
    buzilgan["schedule"][0]["start_time"] = "25:00"

    with pytest.raises(hemis_sync.HemisImportError, match="Jadval 1-yozuv"):
        hemis_sync.import_payload(_payload(buzilgan), db_path=sinov_bazasi)

    assert len(database.get_class_schedule(
        weekday=1, on_date="2026-12-07", db_path=sinov_bazasi
    )) == eski_son
    assert database.get_latest_academic_sync(sinov_bazasi)["last_success_at"] == oldingi_holat["last_success_at"]


def test_noaniq_yoki_takror_identity_importni_rad_etadi(sinov_bazasi):
    hujjat = _small_export()
    del hujjat["schedule"][0]["identity"]
    with pytest.raises(hemis_sync.HemisImportError, match="mosligi noaniq"):
        hemis_sync.import_payload(_payload(hujjat), db_path=sinov_bazasi)

    hujjat = _small_export()
    hujjat["schedule"].append(dict(hujjat["schedule"][0]))
    with pytest.raises(hemis_sync.HemisImportError, match="takrorlangan"):
        hemis_sync.import_payload(_payload(hujjat), db_path=sinov_bazasi)

    assert database.get_latest_academic_sync(sinov_bazasi) is None
    assert database.get_class_schedule(
        weekday=1, on_date="2026-12-07", db_path=sinov_bazasi
    ) == []


def test_buzuq_json_va_hajm_chegarasi_bazada_ozgarish_qilmaydi(sinov_bazasi):
    with pytest.raises(hemis_sync.HemisImportError, match="JSON sintaksisi"):
        hemis_sync.import_payload(b"{", db_path=sinov_bazasi)
    with pytest.raises(hemis_sync.HemisImportError, match="2 MB"):
        hemis_sync.import_payload(b" " * (hemis_sync.BAKS_ENG_KATTA + 1), db_path=sinov_bazasi)
    assert database.get_latest_academic_sync(sinov_bazasi) is None
