from datetime import datetime
from zoneinfo import ZoneInfo

import daily_reminder
import database


HUDUD = ZoneInfo("Asia/Tashkent")


class SoxtaTelegram:
    def __init__(self):
        self.xabarlar = []

    def send_message(self, chat_id, text, **kwargs):
        self.xabarlar.append((chat_id, text, kwargs))


def test_72_soatlik_oyna_23_24_va_73_soatni_togri_ajratadi(sinov_bazasi, monkeypatch):
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    hozir = datetime(2026, 12, 7, 8, 0, tzinfo=HUDUD)
    bugun = hozir.date()
    tezkor = database.add_academic_deadline(
        "Matematika", "23 soatlik topshiriq", "2026-12-08", "07:00", db_path=sinov_bazasi
    )
    oddiy = database.add_academic_deadline(
        "Fizika", "24 soatlik topshiriq", "2026-12-08", "08:00", db_path=sinov_bazasi
    )
    uzoq = database.add_academic_deadline(
        "Tarix", "73 soatlik topshiriq", "2026-12-10", "09:00", db_path=sinov_bazasi
    )
    bajarilgan = database.add_academic_deadline(
        "Kimyo", "Bajarilgan topshiriq", "2026-12-07", "12:00", db_path=sinov_bazasi
    )
    database.complete_academic_deadline(bajarilgan["id"], db_path=sinov_bazasi)
    database.add_academic_deadline(
        "Ingliz tili", "Muddati o'tgan topshiriq", "2026-12-07", "07:59", db_path=sinov_bazasi
    )
    database.add_class_schedule(
        1, "09:00", "10:20", "Matematika", "Ma'ruza",
        valid_from=bugun.isoformat(), valid_until=bugun.isoformat(), db_path=sinov_bazasi,
    )

    matn, klaviatura = daily_reminder.eslatma_xabarini_tayyorlash(hozir, db_path=sinov_bazasi)

    assert "09:00-10:20 | Matematika" in matn
    assert "23 soat qoldi" in matn and "23 soatlik topshiriq" in matn
    assert "24 soat qoldi" in matn and "24 soatlik topshiriq" in matn
    assert "73 soatlik topshiriq" not in matn
    assert "Bajarilgan topshiriq" not in matn
    assert "Muddati o'tgan topshiriq" not in matn
    tugmalar = [tugma for qator in klaviatura.keyboard for tugma in qator]
    assert [t.callback_data for t in tugmalar] == [f"th_{tezkor['id']}"]
    assert oddiy["id"] != uzoq["id"]


def test_soatsiz_muddat_sana_bilan_chiqadi(sinov_bazasi, monkeypatch):
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    hozir = datetime(2026, 12, 7, 8, 0, tzinfo=HUDUD)
    database.add_academic_deadline(
        "Adabiyot", "Soatsiz muddat", "2026-12-07", db_path=sinov_bazasi
    )

    matn, klaviatura = daily_reminder.eslatma_xabarini_tayyorlash(hozir, db_path=sinov_bazasi)

    assert "2026-12-07 | Adabiyot — Soatsiz muddat" in matn
    assert "2026-12-07 23:59" not in matn
    assert klaviatura is not None


def test_vip_muddati_yaqinligi_faqat_egaga_yuboriladigan_eslatmaga_kiradi(
    sinov_bazasi, monkeypatch
):
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("VIP_EXPIRY_WARNING_DAYS", "7")
    hozir = datetime(2026, 12, 7, 8, 0, tzinfo=HUDUD)
    database.add_vip_subscriber(
        7331001, "Yaqin maxfiy obuna", "2026-12-10", db_path=sinov_bazasi
    )
    database.add_vip_subscriber(
        7331001, "Uzoq maxfiy obuna", "2026-12-20", db_path=sinov_bazasi
    )

    natija = daily_reminder.eslatmani_yuborish(
        now=hozir, db_path=sinov_bazasi, dry_run=True
    )

    assert "VIP obuna muddati yaqin (faqat egaga)" in natija["text"]
    assert "Yaqin maxfiy obuna" in natija["text"]
    assert "Uzoq maxfiy obuna" not in natija["text"]
    assert natija["status"] == "dry_run"
    assert database.get_daily_reminder_log(7331001, "2026-12-07", db_path=sinov_bazasi) is None


def test_quruq_sinov_ikki_marta_yubormaydi_va_urinishni_qayd_etmaydi(
    sinov_bazasi, monkeypatch
):
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("REMINDER_TIME", "08:00")
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    telegram = SoxtaTelegram()
    hozir = datetime(2026, 12, 7, 7, 0, tzinfo=HUDUD)

    birinchi = daily_reminder.eslatmani_yuborish(
        now=hozir, bot_client=telegram, db_path=sinov_bazasi, dry_run=True
    )
    ikkinchi = daily_reminder.eslatmani_yuborish(
        now=hozir, bot_client=telegram, db_path=sinov_bazasi, dry_run=True
    )

    assert birinchi["status"] == ikkinchi["status"] == "dry_run"
    assert "Bugungi darslar" in birinchi["text"]
    assert telegram.xabarlar == []
    assert database.get_daily_reminder_log(7331001, "2026-12-07", db_path=sinov_bazasi) is None


def test_yuborish_urinishini_bir_kunda_faqat_bir_marta_amalga_oshiradi(
    sinov_bazasi, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "sinov-token")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("REMINDER_TIME", "08:00")
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    database.set_reminder_enabled(7331001, True, db_path=sinov_bazasi)
    telegram = SoxtaTelegram()
    hozir = datetime(2026, 12, 7, 8, 0, tzinfo=HUDUD)

    birinchi = daily_reminder.eslatmani_yuborish(
        now=hozir, bot_client=telegram, db_path=sinov_bazasi
    )
    ikkinchi = daily_reminder.eslatmani_yuborish(
        now=hozir, bot_client=telegram, db_path=sinov_bazasi
    )

    assert (birinchi, ikkinchi) == ("yuborildi", "bugun_oldin_urinish_bor")
    assert len(telegram.xabarlar) == 1
    qayd = database.get_daily_reminder_log(7331001, "2026-12-07", db_path=sinov_bazasi)
    assert qayd["status"] == "sent"


def test_dry_run_buyrugida_tayyorlangan_matn_chiqariladi(monkeypatch, capsys):
    monkeypatch.setattr(
        daily_reminder,
        "eslatmani_yuborish",
        lambda dry_run=False: {"status": "dry_run", "text": "Sinov xabari", "buttons": ["Tezis tugmasi"]},
    )

    assert daily_reminder.main(["--dry-run"]) == 0
    chiqish = capsys.readouterr().out
    assert "Sinov xabari" in chiqish
    assert "Tezis tugmasi" in chiqish
