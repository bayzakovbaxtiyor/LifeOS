import importlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import content_queue
import database
import publisher
import pytest


EGASI_ID = 7331001
REJA_VAQTI = "2027-01-15T19:00:00+05:00"


def _qoralama(db_path, **maydonlar):
    qiymatlar = {
        "created_by": EGASI_ID,
        "brand": "Hisobot",
        "platform": "telegram",
        "destination": "@hisobot_kanali",
        "scheduled_at": REJA_VAQTI,
        "public_fields": {"title": "Hafta", "body": "Tasdiqlangan ochiq matn."},
        "db_path": db_path,
    }
    qiymatlar.update(maydonlar)
    return database.create_content_queue_draft(**qiymatlar)


class SoxtaBot:
    def __init__(self):
        self.javoblar = []
        self.xabarlar = []
        self.callback_javoblari = []

    def reply_to(self, message, text, **kwargs):
        result = SimpleNamespace(
            message_id=len(self.javoblar) + 1,
            chat=message.chat,
            text=text,
            reply_markup=kwargs.get("reply_markup"),
        )
        self.javoblar.append(result)
        return result

    def send_message(self, chat_id, text, **kwargs):
        result = SimpleNamespace(
            message_id=len(self.xabarlar) + 1,
            chat=SimpleNamespace(id=chat_id, type="private"),
            chat_id=chat_id,
            text=text,
            reply_markup=kwargs.get("reply_markup"),
        )
        self.xabarlar.append(result)
        return result

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.callback_javoblari.append((callback_id, text, kwargs))

    def edit_message_reply_markup(self, **kwargs):
        return None


@pytest.fixture
def telegram_moduli(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    monkeypatch.setenv("HISOBOT_TEST_CHANNEL_ID", "@lifeos_hisobot_test")
    monkeypatch.setenv("DOMINANT_FX_OPEN_TEST_CHANNEL_ID", "@dominant_open_test")
    monkeypatch.setenv("DOMINANT_FX_VIP_TEST_CHANNEL_ID", "@dominant_vip_test")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "DB_PATH", sinov_bazasi)
    bot = SoxtaBot()
    monkeypatch.setattr(module, "bot", bot)
    yield module, bot
    sys.modules.pop("telegram_bot", None)


def _xabar(matn, user_id=EGASI_ID, chat_id=None, chat_type="private"):
    return SimpleNamespace(
        text=matn,
        from_user=SimpleNamespace(id=user_id, first_name="Sinovchi"),
        chat=SimpleNamespace(id=chat_id if chat_id is not None else user_id, type=chat_type),
    )


def _kunlik_hisobot_tasdiqini_olish(module, db_path):
    module.hisobot_kunlik_qoralamasini_yaratish(
        _xabar("/hisobot_kunlik Ochiq sinov yutug'i")
    )
    preview = module.bot.javoblar[-1]
    item = database.list_content_queue(EGASI_ID, db_path=db_path)[0]
    approval = next(
        button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
        if button.text == "Tasdiqlash"
    )
    return item, preview, approval


def test_migratsiya_takror_bajarilganda_vazifa_idlarini_saqlaydi(sinov_bazasi):
    vazifa = database.add_task("Eski vazifa", "Shaxsiy", db_path=sinov_bazasi)

    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    assert database.get_task(vazifa["id"], db_path=sinov_bazasi)["title"] == "Eski vazifa"
    with database.connection_manager(sinov_bazasi) as conn:
        migration_soni = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?", (23,)
        ).fetchone()[0]
        qoralama_soni = conn.execute("SELECT COUNT(*) FROM content_queue").fetchone()[0]
    assert migration_soni == 1
    assert qoralama_soni == 0


def test_dominant_fx_migratsiyasi_qayta_ishga_tushganda_bitta_qoladi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    with database.connection_manager(sinov_bazasi) as conn:
        migration_soni = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?", (24,)
        ).fetchone()[0]
        ustunlar = {
            row["name"] for row in conn.execute("PRAGMA table_info(content_queue)")
        }
        jadval = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            ("vip_subscribers",),
        ).fetchone()

    assert migration_soni == 1
    assert "channel_type" in ustunlar
    assert jadval is not None


def test_v16_nashr_natijasi_migratsiyasi_takror_bajarilganda_bitta_qoladi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    with database.connection_manager(sinov_bazasi) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = 28"
        ).fetchone()[0]
        history = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name = 'content_publication_attempt_history'"
        ).fetchone()
        attempt_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(content_publication_attempts)")
        }

    assert count == 1
    assert history is not None
    assert "attempt_no" in attempt_columns


def test_ruxsat_royxatidan_tashqari_maydon_olib_tashlanadi_va_dublikat_yaratilmaydi(
    sinov_bazasi,
):
    maydonlar = {
        "title": "Ochiq sarlavha",
        "body": "Ochiq matn",
        "hashtags": ["LifeOS"],
        "private_test_field": "maxfiy qayd ko'rinmasin",
    }
    birinchi = database.create_content_queue_draft(
        created_by=EGASI_ID,
        brand="Hisobot",
        platform="telegram",
        destination="@hisobot_kanali",
        scheduled_at=REJA_VAQTI,
        public_fields=maydonlar,
        db_path=sinov_bazasi,
    )
    ikkinchi = database.create_content_queue_draft(
        created_by=EGASI_ID,
        brand="Hisobot",
        platform="telegram",
        destination="@HISOBOT_KANALI",
        scheduled_at=REJA_VAQTI,
        public_fields={**maydonlar, "internal_note": "boshqa maxfiy matn"},
        db_path=sinov_bazasi,
    )

    assert birinchi["id"] == ikkinchi["id"]
    assert "private_test_field" not in birinchi["public_fields"]
    assert "maxfiy qayd" not in birinchi["content"]
    with database.connection_manager(sinov_bazasi) as conn:
        raw = conn.execute(
            "SELECT public_fields_json, content FROM content_queue WHERE id = ?",
            (birinchi["id"],),
        ).fetchone()
    assert "maxfiy" not in json.dumps(tuple(raw), ensure_ascii=False)

    item = database.request_content_queue_approval(
        birinchi["id"], EGASI_ID, birinchi["version"], db_path=sinov_bazasi
    )
    preview = content_queue.tasdiq_matnini_korsatish(item)
    assert "@hisobot_kanali" in preview
    assert "2027-01-15 19:00" in preview
    assert "Ochiq matn" in preview
    assert "maxfiy" not in preview


@pytest.mark.parametrize("ozgarish_turi", ["matn", "manzil", "vaqt"])
def test_tahrirdan_keyin_oldingi_tasdiq_yaroqsiz_boladi(ozgarish_turi, sinov_bazasi):
    item = content_queue.qoralamani_yaratish(
        egasi_id=EGASI_ID,
        brend="Dominant FX",
        platforma="telegram",
        manzil="@fx_kanali",
        reja_vaqti=REJA_VAQTI,
        ommaviy_maydonlar={"title": "Savdo o'quvi", "body": "Demo mashqi."},
        db_path=sinov_bazasi,
    )
    eski_token = item["confirmation_token"]
    eski_versiya = item["version"]
    maydonlar = dict(item["public_fields"])
    manzil = item["destination"]
    vaqt = item["scheduled_at"]
    if ozgarish_turi == "matn":
        maydonlar["body"] = "Tahrirlangan demo matni."
    elif ozgarish_turi == "manzil":
        manzil = "@yangi_fx_kanali"
    else:
        vaqt = "2027-01-16T19:00:00+05:00"

    yangisi = content_queue.qoralamani_tahrirlash(
        item["id"],
        egasi_id=EGASI_ID,
        expected_version=eski_versiya,
        brend=item["brand"],
        platforma=item["platform"],
        manzil=manzil,
        reja_vaqti=vaqt,
        ommaviy_maydonlar=maydonlar,
        db_path=sinov_bazasi,
    )

    assert yangisi["version"] == eski_versiya + 1
    assert yangisi["status"] == "pending_approval"
    with pytest.raises(database.ContentQueueConflictError, match="eskirgan"):
        database.approve_content_queue_item(
            item["id"], EGASI_ID, eski_versiya, eski_token, db_path=sinov_bazasi
        )
    with pytest.raises(database.ContentQueueConflictError, match="Tasdiqlanmagan"):
        database.get_approved_content_payload(item["id"], EGASI_ID, db_path=sinov_bazasi)

    tasdiq = database.approve_content_queue_item(
        item["id"], EGASI_ID, yangisi["version"], yangisi["confirmation_token"],
        db_path=sinov_bazasi,
    )
    payload = database.get_approved_content_payload(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert tasdiq["status"] == "approved"
    assert payload["content"] == yangisi["content"]
    assert payload["destination"] == manzil
    assert payload["scheduled_at"] == yangisi["scheduled_at"]


def test_rad_etilgan_qoralama_nashr_uchun_olinmaydi_va_keyin_qayta_yaratiladi(sinov_bazasi):
    item = content_queue.qoralamani_yaratish(
        egasi_id=EGASI_ID,
        brend="Fiscaluxe",
        platforma="instagram",
        manzil="https://example.com/fiscaluxe",
        reja_vaqti=REJA_VAQTI,
        ommaviy_maydonlar={"body": "Sinov matni."},
        db_path=sinov_bazasi,
    )
    rejected = database.reject_content_queue_item(
        item["id"], EGASI_ID, item["version"], item["confirmation_token"],
        db_path=sinov_bazasi,
    )

    assert rejected["status"] == "rejected"
    with pytest.raises(database.ContentQueueConflictError, match="Tasdiqlanmagan"):
        database.get_approved_content_payload(item["id"], EGASI_ID, db_path=sinov_bazasi)
    qayta = _qoralama(
        sinov_bazasi,
        brand="Fiscaluxe",
        platform="instagram",
        destination="https://example.com/fiscaluxe",
        public_fields={"body": "Sinov matni."},
    )
    assert qayta["id"] != item["id"]


def test_navbat_va_tasdiq_boshqa_egaga_ochilmaydi(sinov_bazasi):
    qoralama = _qoralama(sinov_bazasi)
    item = database.request_content_queue_approval(
        qoralama["id"], EGASI_ID, qoralama["version"], db_path=sinov_bazasi
    )

    assert database.get_content_queue_item(item["id"], 7331002, db_path=sinov_bazasi) is None
    with pytest.raises(database.ContentQueueConflictError, match="topilmadi"):
        database.approve_content_queue_item(
            item["id"], 7331002, item["version"], item["confirmation_token"],
            db_path=sinov_bazasi,
        )


def test_telegramdagi_eskirgan_tugma_yuborish_harakatini_boshlamaydi(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    message = _xabar(
        "/post_draft Hisobot | telegram | @hisobot_kanali | "
        "2027-01-15T19:00:00+05:00 | Haftalik | Ochiq qoralama matni"
    )
    module.kontent_qoralamasini_yaratish(message)
    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    old_button = bot.javoblar[-1].reply_markup.keyboard[0][0].callback_data
    old_message = bot.javoblar[-1]

    module.kontent_qoralamasini_tahrirlash(
        _xabar(
            f"/post_edit {item['id']} | @yangi_hisobot | "
            "2027-01-16T20:00:00+05:00 | Yangi sarlavha | Yangi matn"
        )
    )
    assert "Yangi versiya tayyor" in bot.javoblar[-1].text
    yangi_item = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert yangi_item["version"] == item["version"] + 1
    assert yangi_item["confirmation_token"] != item["confirmation_token"]
    callback = SimpleNamespace(
        id="eski-tugma",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=old_message,
        data=old_button,
    )
    module.tugma_bosilganda(callback)

    joriy = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert joriy["status"] == "pending_approval"
    assert joriy["destination"] == "@yangi_hisobot"
    assert joriy["content"] == "Yangi sarlavha\n\nYangi matn"
    assert bot.callback_javoblari[-1][2].get("show_alert") is True
    assert "eskirgan" in bot.callback_javoblari[-1][1]
    assert bot.xabarlar == []
    with pytest.raises(database.ContentQueueConflictError):
        database.get_approved_content_payload(item["id"], EGASI_ID, db_path=sinov_bazasi)


def test_nashr_buyruqlari_egasining_shaxsiy_chatiga_cheklangan(telegram_moduli, sinov_bazasi):
    module, bot = telegram_moduli
    message = _xabar(
        "/post_draft Hisobot | telegram | @kanal | "
        "2027-01-15T19:00:00+05:00 | Sarlavha | Matn",
        user_id=42,
    )

    module.kontent_qoralamasini_yaratish(message)

    assert bot.javoblar[-1].text == "Ruxsat yo'q"
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def test_tasdiq_tugmasi_begona_foydalanuvchiga_ochilmaydi(telegram_moduli, sinov_bazasi):
    module, bot = telegram_moduli
    item = content_queue.qoralamani_yaratish(
        egasi_id=EGASI_ID,
        brend="Bayzak0f",
        platforma="telegram",
        manzil="@bayzak0f",
        reja_vaqti=REJA_VAQTI,
        ommaviy_maydonlar={"body": "Tasdiq uchun matn."},
        db_path=sinov_bazasi,
    )
    callback = SimpleNamespace(
        id="begona-tugma",
        from_user=SimpleNamespace(id=42),
        message=SimpleNamespace(chat=SimpleNamespace(id=42, type="private")),
        data=(
            f"cq:a:{item['id']}:{item['version']}:{item['confirmation_token']}"
        ),
    )

    module.tugma_bosilganda(callback)

    current = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert current["status"] == "pending_approval"
    assert bot.callback_javoblari[-1][1] == "Bu tugma faqat egasining shaxsiy chatida ishlaydi."
    assert bot.xabarlar == []


def test_kunlik_post_uchta_vazifani_sanaydi_va_tasdiqda_bitta_xabar_id_saqlaydi(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    for tartib in range(1, 4):
        vazifa = database.add_task(
            f"Bugungi bajarilgan vazifa {tartib}", db_path=sinov_bazasi
        )
        database.complete_task(vazifa["id"], db_path=sinov_bazasi)
    database.save_daily_note(
        "Bu maxfiy xom qayd postga tushmasin", db_path=sinov_bazasi
    )

    module.hisobot_kunlik_qoralamasini_yaratish(
        _xabar("/hisobot_kunlik Imtihon mavzusini yakunladim | Uchta mashqni bajardim")
    )
    preview = bot.javoblar[-1]
    assert "3 ta vazifa bajarildi" in preview.text
    assert "maxfiy xom qayd" not in preview.text
    assert all(x.chat_id != "@lifeos_hisobot_test" for x in bot.xabarlar)
    labels = [button.text for row in preview.reply_markup.keyboard for button in row]
    assert labels == ["Tahrirlash", "Tasdiqlash", "Bekor qilish"]
    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    tasdiq = next(
        button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
        if button.text == "Tasdiqlash"
    )
    callback = SimpleNamespace(
        id="tasdiq-1",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=preview,
        data=tasdiq,
    )
    module.tugma_bosilganda(callback)

    published = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert published["status"] == "published"
    assert published["external_message_id"] == "1"
    with database.connection_manager(sinov_bazasi) as conn:
        urinish = conn.execute(
            "SELECT status, telegram_message_id FROM content_publication_attempts WHERE content_queue_id = ?",
            (item["id"],),
        ).fetchone()
    assert tuple(urinish) == ("sent", published["external_message_id"])
    assert len(bot.xabarlar) == 2
    assert bot.xabarlar[0].chat_id == "@lifeos_hisobot_test"
    assert "sinov kanaliga bitta post" in bot.xabarlar[-1].text
    assert published["external_message_id"] in bot.xabarlar[-1].text

    module.tugma_bosilganda(
        SimpleNamespace(
            id="takror-tasdiq",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=tasdiq,
        )
    )
    assert len([x for x in bot.xabarlar if x.chat_id == "@lifeos_hisobot_test"]) == 1


def test_bekor_qilingan_kunlik_qoralama_kanalga_yuborilmaydi(telegram_moduli, sinov_bazasi):
    module, bot = telegram_moduli
    module.hisobot_kunlik_qoralamasini_yaratish(
        _xabar("/hisobot_kunlik Birinchi yutuq")
    )
    preview = bot.javoblar[-1]
    bekor_qilish = next(
        button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
        if button.text == "Bekor qilish"
    )
    module.tugma_bosilganda(
        SimpleNamespace(
            id="bekor-1",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=bekor_qilish,
        )
    )

    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    assert item["status"] == "cancelled"
    assert all(x.chat_id != "@lifeos_hisobot_test" for x in bot.xabarlar)


def test_tahrirlash_tugmasi_eski_tasdiqni_bekor_qiladi(telegram_moduli, sinov_bazasi):
    module, bot = telegram_moduli
    module.hisobot_kunlik_qoralamasini_yaratish(
        _xabar("/hisobot_kunlik Boshlang'ich yutuq")
    )
    preview = bot.javoblar[-1]
    eski_tugmalar = {
        button.text: button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
    }
    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    module.tugma_bosilganda(
        SimpleNamespace(
            id="edit-1",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=eski_tugmalar["Tahrirlash"],
        )
    )
    qoralama = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert qoralama["status"] == "draft"
    assert qoralama["confirmation_token"] is None
    assert "avvalgi tasdiq bekor qilindi" in bot.xabarlar[-1].text
    assert all(x.chat_id != "@lifeos_hisobot_test" for x in bot.xabarlar)

    module.kontent_qoralamasini_tahrirlash(
        _xabar(
            f"/post_edit {item['id']} | {item['destination']} | {item['scheduled_at']} | "
            "Yangi sarlavha | Tahrirdan keyingi ommaviy matn"
        )
    )
    yangi = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert yangi["status"] == "pending_approval"
    assert yangi["version"] == item["version"] + 1
    assert "Tahrirdan keyingi ommaviy matn" in bot.javoblar[-1].text

    module.tugma_bosilganda(
        SimpleNamespace(
            id="old-approve",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=eski_tugmalar["Tasdiqlash"],
        )
    )
    assert yangi["status"] == "pending_approval"
    assert all(x.chat_id != "@lifeos_hisobot_test" for x in bot.xabarlar)


def test_noaniq_telegram_xatosidan_keyin_ikkinchi_yuborish_urinishiga_yol_qoyilmaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    module.hisobot_kunlik_qoralamasini_yaratish(
        _xabar("/hisobot_kunlik Xavfsiz sinov")
    )
    preview = bot.javoblar[-1]
    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    tasdiq = next(
        button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
        if button.text == "Tasdiqlash"
    )
    old_send = bot.send_message
    channel_urinishlari = []

    def xatoli_yuborish(chat_id, text, **kwargs):
        if chat_id == "@lifeos_hisobot_test":
            channel_urinishlari.append(chat_id)
            raise TimeoutError("tarmoq javobi noaniq")
        return old_send(chat_id, text, **kwargs)

    monkeypatch.setattr(bot, "send_message", xatoli_yuborish)
    callback = SimpleNamespace(
        id="timeout-1",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=preview,
        data=tasdiq,
    )
    module.tugma_bosilganda(callback)
    qoralama = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert qoralama["status"] == "approved"
    assert qoralama["publication_attempt_status"] == "failed"
    assert channel_urinishlari == ["@lifeos_hisobot_test"]
    assert "Takror yubormang" in bot.xabarlar[-1].text
    assert "tekshirish kerak" in content_queue.navbat_matnini_tuzish(
        database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)
    )
    with pytest.raises(database.ContentQueueConflictError, match="uchun nashr allaqachon boshlangan"):
        database.get_approved_content_payload(item["id"], EGASI_ID, db_path=sinov_bazasi)

    module.tugma_bosilganda(
        SimpleNamespace(
            id="timeout-double-click",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=tasdiq,
        )
    )
    assert channel_urinishlari == ["@lifeos_hisobot_test"]
    assert "Tasdiq eskirgan" in bot.callback_javoblari[-1][1]

    module.kontent_nashr_natijasini_tekshirish(_xabar(f"/post_check {item['id']}"))
    assert f"/post_check {item['id']} | 1 | yuborildi | xabar_ID" in bot.javoblar[-1].text
    assert "maxfiy" not in bot.javoblar[-1].text.casefold()


def test_egasi_yuborilgan_xabar_id_sini_qoralamaga_boglaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    item, preview, tasdiq = _kunlik_hisobot_tasdiqini_olish(module, sinov_bazasi)
    old_send = bot.send_message

    def javobdan_keyin_uzilish(chat_id, text, **kwargs):
        natija = old_send(chat_id, text, **kwargs)
        if chat_id == "@lifeos_hisobot_test":
            raise TimeoutError("aloqa javobi yo'qoldi")
        return natija

    monkeypatch.setattr(bot, "send_message", javobdan_keyin_uzilish)
    module.tugma_bosilganda(
        SimpleNamespace(
            id="yetkazildi-lekin-timeout",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=tasdiq,
        )
    )
    qoralama = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert qoralama["status"] == "approved"
    assert qoralama["publication_attempt_status"] == "failed"
    assert len([x for x in bot.xabarlar if x.chat_id == "@lifeos_hisobot_test"]) == 1

    module.kontent_nashr_natijasini_tekshirish(
        _xabar(f"/post_check {item['id']} | 1 | yuborildi | 1")
    )

    yakun = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert yakun["status"] == "published"
    assert yakun["external_message_id"] == "1"
    with database.connection_manager(sinov_bazasi) as conn:
        tarix = conn.execute(
            """SELECT outcome, telegram_message_id, confirmed_by
            FROM content_publication_attempt_history WHERE content_queue_id = ?""",
            (item["id"],),
        ).fetchone()
    assert tuple(tarix) == ("owner_confirmed_sent", "1", EGASI_ID)


def test_egasi_yuborilmadi_deb_tekshirsa_qayta_yuborish_alohida_boshlanadi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    item, preview, tasdiq = _kunlik_hisobot_tasdiqini_olish(module, sinov_bazasi)
    old_send = bot.send_message
    channel_urinishlari = []

    def birinchi_urinishda_uzilish(chat_id, text, **kwargs):
        if chat_id == "@lifeos_hisobot_test":
            channel_urinishlari.append(chat_id)
            if len(channel_urinishlari) == 1:
                raise TimeoutError("natija noma'lum")
        return old_send(chat_id, text, **kwargs)

    monkeypatch.setattr(bot, "send_message", birinchi_urinishda_uzilish)
    module.tugma_bosilganda(
        SimpleNamespace(
            id="qayta-tekshir-1",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=tasdiq,
        )
    )
    module.kontent_nashr_natijasini_tekshirish(
        _xabar(f"/post_check {item['id']} | 1 | yuborilmadi")
    )
    tekshirilgan = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert tekshirilgan["status"] == "approved"
    assert tekshirilgan["publication_attempt_status"] is None
    assert tekshirilgan["last_publication_resolution"] == "owner_confirmed_not_sent"
    assert channel_urinishlari == ["@lifeos_hisobot_test"]

    module.kontent_nashrini_qayta_urinish(_xabar(f"/post_retry {item['id']}"))

    yakun = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert yakun["status"] == "published"
    assert yakun["publication_attempt_no"] == 2
    assert channel_urinishlari == ["@lifeos_hisobot_test", "@lifeos_hisobot_test"]
    assert len([x for x in bot.xabarlar if x.chat_id == "@lifeos_hisobot_test"]) == 1
    with pytest.raises(database.ContentQueueConflictError, match="Urinish raqami eskirgan"):
        database.resolve_content_publication_attempt(
            item["id"], EGASI_ID, 1, "not_sent", db_path=sinov_bazasi
        )


def test_parallel_yuborishdan_faqat_bitta_jarayon_navbatni_band_qiladi(sinov_bazasi):
    reja_vaqti = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    draft = database.create_content_queue_draft(
        created_by=EGASI_ID,
        brand="Hisobot",
        platform="telegram",
        destination="@lifeos_hisobot_test",
        scheduled_at=reja_vaqti,
        public_fields={"body": "Bir marta yuboriladigan sinov matni."},
        source_type="daily_report",
        source_reference="sinov",
        source_key="parallel-yuborish-sinovi",
        db_path=sinov_bazasi,
    )
    waiting = database.request_content_queue_approval(
        draft["id"], EGASI_ID, draft["version"], db_path=sinov_bazasi
    )
    approved = database.approve_content_queue_item(
        waiting["id"], EGASI_ID, waiting["version"], waiting["confirmation_token"],
        db_path=sinov_bazasi,
    )
    start = Barrier(2)

    def band_qilish():
        start.wait()
        try:
            database.claim_content_queue_publication(
                approved["id"], EGASI_ID, approved["version"],
                expected_destination="@lifeos_hisobot_test", db_path=sinov_bazasi,
            )
            return "band qildi"
        except database.ContentQueueConflictError:
            return "rad etildi"

    with ThreadPoolExecutor(max_workers=2) as pool:
        natijalar = list(pool.map(lambda _: band_qilish(), range(2)))

    assert sorted(natijalar) == ["band qildi", "rad etildi"]
    with database.connection_manager(sinov_bazasi) as conn:
        urinishlar = conn.execute(
            "SELECT COUNT(*) FROM content_publication_attempts WHERE content_queue_id = ?",
            (draft["id"],),
        ).fetchone()[0]
    assert urinishlar == 1


def test_nashr_natijasini_tekshirish_buyruqlari_faqat_egasining_shaxsiy_chatida(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli

    module.kontent_nashr_natijasini_tekshirish(_xabar("/post_check 1", user_id=42))
    module.kontent_nashrini_qayta_urinish(_xabar("/post_retry 1", chat_type="group"))

    assert [reply.text for reply in bot.javoblar] == [
        "Ruxsat yo'q",
        "Kontent navbati faqat egasining shaxsiy chatida ishlaydi.",
    ]
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def test_haftalik_post_faqat_tasdiqlangan_review_xulosasini_ishlatadi(
    monkeypatch, sinov_bazasi
):
    monkeypatch.setenv("HISOBOT_TEST_CHANNEL_ID", "@lifeos_hisobot_test")
    tasdiqlanadigan = database.save_weekly_review_draft(
        "2026-12-08",
        "2026-12-14",
        {str(n): f"Maxfiy javob {n}" for n in range(1, 6)},
        "Ushbu hafta uchta asosiy vazifa yakunlandi.",
        db_path=sinov_bazasi,
    )
    database.confirm_weekly_review(tasdiqlanadigan["id"], db_path=sinov_bazasi)
    database.save_weekly_review_draft(
        "2026-12-15",
        "2026-12-21",
        {str(n): f"Yangi maxfiy javob {n}" for n in range(1, 6)},
        "Bu hali tasdiqlanmagan xulosa.",
        db_path=sinov_bazasi,
    )

    item = publisher.haftalik_qoralama_yaratish(EGASI_ID, db_path=sinov_bazasi)
    assert item["source_type"] == "weekly_review"
    assert "uchta asosiy vazifa yakunlandi" in item["content"]
    assert "Maxfiy javob" not in item["content"]
    assert "hali tasdiqlanmagan" not in item["content"]


def test_kunlik_manba_kaliti_bir_kunda_qayta_qoralama_qoshmaydi(
    monkeypatch, sinov_bazasi
):
    monkeypatch.setenv("HISOBOT_TEST_CHANNEL_ID", "@lifeos_hisobot_test")
    birinchi = publisher.kunlik_qoralama_yaratish(
        EGASI_ID, ["Bugungi o'quv yutug'i"], db_path=sinov_bazasi, kun="2026-12-16"
    )
    ikkinchi = publisher.kunlik_qoralama_yaratish(
        EGASI_ID, ["Boshqa matn"], db_path=sinov_bazasi, kun="2026-12-16"
    )
    assert birinchi["id"] == ikkinchi["id"]
    assert "Bugungi o'quv yutug'i" in ikkinchi["content"]


def test_vip_demo_posti_faqat_vip_test_kanaliga_yuboriladi_va_yetishmagan_maydonlar_qoshilmaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli

    def soxta_ai_sorovi(request):
        return SimpleNamespace(
            text=json.dumps(
                {
                    "edited_observation": "Muallif hajm oshganini kuzatgan.",
                    "edited_learning_note": "Hajm va narxni solishtirish kerak.",
                },
                ensure_ascii=False,
            ),
            model="sinov-model",
        )

    monkeypatch.setattr(module.dominant_fx.ai_router, "route_request", soxta_ai_sorovi)
    module.dominant_fx_demo_qoralamasini_yaratish(
        _xabar(
            "/dfx_demo vip | EURUSD | hajm tahlili | "
            "2026-12-16T18:30:00+05:00 | muallif demo qaydi | "
            "Hajm oshganini kuzatdim | Hajm va narxni solishtirishni o'rgandim | - | -"
        )
    )

    preview = bot.javoblar[-1]
    assert "VIP test kanali (yopiq)" in preview.text
    assert "Dominant FX — VIP demo kuzatuv" in preview.text
    assert "kirish narxi" not in preview.text.casefold()
    assert "yo'nalishi" not in preview.text.casefold()
    assert "real savdo qarori yoki tavsiya emas" in preview.text
    assert bot.xabarlar == []
    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    assert item["channel_type"] == "vip"
    assert item["destination"] == "@dominant_vip_test"

    tasdiq = next(
        tugma.callback_data
        for qator in preview.reply_markup.keyboard
        for tugma in qator
        if tugma.text == "Tasdiqlash"
    )
    module.tugma_bosilganda(
        SimpleNamespace(
            id="vip-demo-tasdiq",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=tasdiq,
        )
    )

    published = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert published["status"] == "published"
    assert published["external_message_id"] == "1"
    assert bot.xabarlar[0].chat_id == "@dominant_vip_test"
    assert all(x.chat_id != "@dominant_open_test" for x in bot.xabarlar)
    assert "VIP test kanaliga" in bot.xabarlar[-1].text


def test_vip_obunalar_faqat_egaga_korinadi_va_ommaviy_qoralamaga_kirmaydi(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    tugash = (datetime.now(ZoneInfo("Asia/Tashkent")).date() + timedelta(days=4)).isoformat()
    row = database.add_vip_subscriber(
        EGASI_ID, "Maxfiy obunachi yorlig'i", tugash, db_path=sinov_bazasi
    )

    module.vip_obunalarini_korsatish(_xabar("/vip_list"))
    assert "Maxfiy obunachi yorlig'i" in bot.javoblar[-1].text
    assert "muddati yaqin" in bot.javoblar[-1].text
    outsider = _xabar("/vip_list", user_id=7331002)
    module.vip_obunalarini_korsatish(outsider)
    assert bot.javoblar[-1].text == "Ruxsat yo'q"
    module.vip_obunalarini_korsatish(_xabar("/vip_list", chat_type="group"))
    assert "faqat egasining shaxsiy chatida" in bot.javoblar[-1].text
    module.vip_obunasini_yangilash(
        _xabar(f"/vip_update {row['id']} | {tugash} | to'xtat")
    )
    assert "yangilandi" in bot.javoblar[-1].text
    assert database.get_vip_subscribers(EGASI_ID, db_path=sinov_bazasi)[0]["status"] == "paused"

    item = content_queue.qoralamani_yaratish(
        egasi_id=EGASI_ID,
        brend="Dominant FX",
        platforma="telegram",
        manzil="@dominant_vip_test",
        reja_vaqti=REJA_VAQTI,
        ommaviy_maydonlar={"title": "VIP demo", "body": "Faqat demo o'quv kuzatuvi."},
        manba_turi="manual",
        manba_korsatkichi="egasi demo qaydi",
        manba_kaliti="dominant_fx:vip:maxfiylik_sinovi",
        kanal_turi="vip",
        db_path=sinov_bazasi,
    )
    assert row["subscriber_label"] not in item["content"]
    assert row["subscriber_label"] not in content_queue.tasdiq_matnini_korsatish(item)


def test_ochiq_va_vip_sozlamalari_bir_xil_manzilga_ruxsat_bermaydi(monkeypatch):
    monkeypatch.setenv("DOMINANT_FX_OPEN_TEST_CHANNEL_ID", "@dominant_same_test")
    monkeypatch.setenv("DOMINANT_FX_VIP_TEST_CHANNEL_ID", "@dominant_same_test")

    with pytest.raises(publisher.PublisherError, match="farq qilishi"):
        publisher.dominant_fx_sinov_kanali_olish("vip")


def test_ai_tahriri_muallif_kiritmagan_raqamni_qabul_qilmaydi(monkeypatch, telegram_moduli):
    module, _ = telegram_moduli

    def soxta_ai_sorovi(_request):
        return SimpleNamespace(
            text=json.dumps(
                {
                    "edited_observation": "10 daraja yuqoriga harakat bo'ldi.",
                    "edited_learning_note": "Kuzatuvni takrorlash kerak.",
                }
            ),
            model="sinov-model",
        )

    monkeypatch.setattr(module.dominant_fx.ai_router, "route_request", soxta_ai_sorovi)
    with pytest.raises(module.dominant_fx.DominantFXError, match="muallif kiritmagan raqam"):
        module.dominant_fx._ai_javobini_olish(
            "EURUSD", "hajm tahlili", "Hajm oshganini kuzatdim", "Kuzatuvni qayd etdim"
        )


def test_konfiguratsiyasiz_post_yuborish_ochilmaydi(monkeypatch, sinov_bazasi):
    monkeypatch.delenv("HISOBOT_TEST_CHANNEL_ID", raising=False)
    with pytest.raises(publisher.PublisherError, match="HISOBOT_TEST_CHANNEL_ID"):
        publisher.kunlik_qoralama_yaratish(
            EGASI_ID, ["Yutuq"], db_path=sinov_bazasi, kun="2026-12-16"
        )
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def _bayzak0f_uchta_namuna(module):
    namuna_matnlari = (
        "Xullas, bugun yangi loyiha ustida ishladim va natijani yozib qo'ydim.",
        "Xullas, yangi mashq qildim va bugungi fikrlarimni tartibladim.",
        "Menimcha, bugun kichik qadam tashladim va keyingi ishni belgiladim.",
    )
    for namuna in namuna_matnlari:
        module.bayzak0f_uslub_namunasini_qabul_qilish(
            _xabar(f"/uslub_namuna {namuna}")
        )
    return namuna_matnlari


def test_bayzak0f_uch_namunadan_faqat_umumiy_uslub_belgilarini_saqlaydi(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    namunalar = _bayzak0f_uchta_namuna(module)
    profil = database.get_voice_style_profile(EGASI_ID, db_path=sinov_bazasi)

    assert profil["sample_count"] == 3
    assert profil["profile"]["murojaat"] == "Bevosita murojaat aniqlanmadi"
    assert "xullas" in profil["profile"]["odatiy_sozlar"]
    assert profil["profile"]["jumla_uzunligi"]["kamida_soz"] > 0
    assert "xom postlar saqlanmadi" in bot.javoblar[-1].text.casefold()
    with database.connection_manager(sinov_bazasi) as conn:
        saqlangan = conn.execute(
            "SELECT profile_json, sample_count FROM voice_style_profiles WHERE owner_id = ?",
            (EGASI_ID,),
        ).fetchone()
    assert saqlangan["sample_count"] == 3
    profile_json = saqlangan["profile_json"]
    assert all(namuna not in profile_json for namuna in namunalar)
    assert "yangi loyiha" not in profile_json


def test_bayzak0f_postni_tahrirlash_eski_tasdiqni_bekor_qilib_aynan_tahrirlanganini_saqlaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    namunalar = _bayzak0f_uchta_namuna(module)
    sorovlar = []

    def soxta_ai_sorovi(request):
        sorovlar.append(request)
        return SimpleNamespace(
            text=json.dumps({"draft": "Bugun birinchi botimni sinadim."}, ensure_ascii=False),
            model="sinov-model",
        )

    monkeypatch.setattr(module.voice_card.ai_router, "route_request", soxta_ai_sorovi)
    module.bayzak0f_post_qoralamasini_yaratish(
        _xabar("/post bayzak0f Bugun birinchi botimni sinadim")
    )
    preview = bot.javoblar[-1]
    assert "Ichki qoralama" in preview.text
    assert "ommaga yuborilmaydi" in preview.text
    assert "Bugun birinchi botimni sinadim." in preview.text
    assert "Ommaga chiqadigan matn" not in preview.text
    assert sorovlar[0].data_classification == "sensitive"
    assert sorovlar[0].secondary_consent is False
    assert all(namuna not in sorovlar[0].prompt for namuna in namunalar)

    item = database.list_content_queue(EGASI_ID, db_path=sinov_bazasi)[0]
    assert item["brand"] == "Bayzak0f"
    assert item["platform"] == "internal"
    assert item["destination"] == "Bayzak0f ichki arxivi"
    assert item["content"] == "Bugun birinchi botimni sinadim."
    tugmalar = {
        tugma.text: tugma.callback_data
        for qator in preview.reply_markup.keyboard
        for tugma in qator
    }
    assert list(tugmalar) == ["Tahrirlash", "Tasdiqlash", "Bekor qilish"]

    module.tugma_bosilganda(
        SimpleNamespace(
            id="bayzak0f-edit", from_user=SimpleNamespace(id=EGASI_ID),
            message=preview, data=tugmalar["Tahrirlash"],
        )
    )
    tahrirlangan = "Bugun birinchi botimni sinadim va natijasini yozdim."
    module.kontent_qoralamasini_tahrirlash(
        _xabar(f"/post_edit {item['id']} | {tahrirlangan}")
    )
    yangi_preview = bot.javoblar[-1]
    yangi = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert yangi["version"] == item["version"] + 1
    assert yangi["content"] == tahrirlangan
    assert yangi["status"] == "pending_approval"

    module.tugma_bosilganda(
        SimpleNamespace(
            id="bayzak0f-old-approval", from_user=SimpleNamespace(id=EGASI_ID),
            message=preview, data=tugmalar["Tasdiqlash"],
        )
    )
    assert "eskirgan" in bot.callback_javoblari[-1][1]
    assert database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)["status"] == "pending_approval"

    yangi_tasdiq = next(
        tugma.callback_data
        for qator in yangi_preview.reply_markup.keyboard
        for tugma in qator
        if tugma.text == "Tasdiqlash"
    )
    module.tugma_bosilganda(
        SimpleNamespace(
            id="bayzak0f-new-approval", from_user=SimpleNamespace(id=EGASI_ID),
            message=yangi_preview, data=yangi_tasdiq,
        )
    )
    tasdiqlangan = database.get_content_queue_item(item["id"], EGASI_ID, db_path=sinov_bazasi)
    assert tasdiqlangan["status"] == "approved"
    assert tasdiqlangan["content"] == tahrirlangan
    assert "ichki arxivga saqlandi" in bot.xabarlar[-1].text
    assert "Ommaga yuborilmadi" in bot.xabarlar[-1].text
    assert all(x.chat_id not in {"@hisobot_kanali", "@dominant_open_test", "@dominant_vip_test"} for x in bot.xabarlar)
    with database.connection_manager(sinov_bazasi) as conn:
        urinishlar = conn.execute(
            "SELECT COUNT(*) FROM content_publication_attempts WHERE content_queue_id = ?",
            (item["id"],),
        ).fetchone()[0]
    assert urinishlar == 0


def test_bayzak0f_ai_yangi_voqeani_qoshsa_qoralama_yaratilmaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    _bayzak0f_uchta_namuna(module)
    monkeypatch.setattr(
        module.voice_card.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(
            text=json.dumps(
                {"draft": "Bugun birinchi botimni sinadim. Bu juda katta yutuq bo'ldi."},
                ensure_ascii=False,
            ),
            model="sinov-model",
        ),
    )

    module.bayzak0f_post_qoralamasini_yaratish(
        _xabar("/post bayzak0f Bugun birinchi botimni sinadim")
    )

    assert "yangi voqea qo'shilmasligi uchun rad etildi" in bot.javoblar[-1].text
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def test_bayzak0f_uslub_va_post_buyruqlari_faqat_egasining_shaxsiy_chatida(
    telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    module.bayzak0f_uslub_namunasini_qabul_qilish(
        _xabar("/uslub_namuna Bu matn boshqa odam yuborgan uslub namunasi bo'lib qoladi.", user_id=42)
    )
    module.bayzak0f_post_qoralamasini_yaratish(
        _xabar("/post bayzak0f Bugun birinchi botimni sinadim", chat_type="group")
    )

    assert [javob.text for javob in bot.javoblar] == [
        "Ruxsat yo'q",
        "Kontent navbati faqat egasining shaxsiy chatida ishlaydi.",
    ]
    assert database.get_voice_style_profile(EGASI_ID, db_path=sinov_bazasi) is None
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def _fiscaluxe_maqolani_import_qilish(db_path):
    natija = database.import_authorized_digest(
        {
            "source_key": "fiscaluxe-sinov-manbasi",
            "source_kind": "owner_file",
            "publisher": "Sinov iqtisodiy nashriyoti",
            "original_url": None,
            "platform_permission_status": "not_applicable",
            "platform_permission_source": "mahalliy fayl; platforma sharti qo'llanilmaydi",
            "content_permission_status": "approved",
            "content_permission_source": "Muallif taqdim etgan va qayta ishlashga ruxsat bergan sinov fayli",
            "acquisition_method": "owner_provided_file",
        },
        [
            {
                "external_id": "fiscaluxe-news-01",
                "item_type": "news",
                "title": "Inflyatsiya bo'yicha sinov xabari",
                "original_url": "https://example.org/fiscaluxe-news-01",
                "published_date": "2026-12-15",
                "deadline": None,
                "importance_reason": "Iqtisodiy ko'rsatkichdagi o'zgarishni tushuntirish uchun sinov manbasi.",
                "summary": (
                    "Manbada yillik inflyatsiya ko'rsatkichi qayd etilgan.\n"
                    "Tekshirilgan raqamlar: 12.5 foiz; 3 mlrd so'm."
                ),
            }
        ],
        confirmed_by=EGASI_ID,
        cursor="fiscaluxe-sinov-kursori",
        db_path=db_path,
    )
    assert natija["added"] == 1
    return database.get_digest_items("news", db_path=db_path)[0]


def _fiscaluxe_ai_javobi(*, telegram_number="12.5"):
    return json.dumps(
        {
            "telegram_post": (
                f"Manbada inflyatsiya {telegram_number} foiz deb qayd etilgan. "
                "Bu ko'rsatkich iqtisodiy vaziyatni kuzatishga yordam beradi."
            ),
            "instagram_carousel": [
                "Manbada inflyatsiya 12.5 foiz deb qayd etilgan.",
                "Xabar iqtisodiy ko'rsatkichga e'tibor qaratadi.",
                "Raqam manba xulosasidan olingan.",
                "Talqin qilishda manba davrini hisobga oling.",
                "Asl manbani post havolasidan tekshiring.",
            ],
            "youtube_script": {
                "kirish": "Bugun iqtisodiy xabardagi ko'rsatkichni ko'rib chiqamiz.",
                "tekshirilgan_fakt": "Manbada yillik inflyatsiya 12.5 foiz deb berilgan.",
                "tahlil": "Bu ko'rsatkichni faqat manbada ko'rsatilgan davr doirasida talqin qilish kerak.",
                "xulosa": "Batafsil ma'lumot uchun asl manba havolasini oching.",
            },
        },
        ensure_ascii=False,
    )


def test_fiscaluxe_bitta_manbadan_uchta_mustaqil_platforma_qoralamasi_yaratadi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    sorovlar = []

    def soxta_ai_sorovi(request):
        sorovlar.append(request)
        return SimpleNamespace(text=_fiscaluxe_ai_javobi(), model="sinov-model")

    monkeypatch.setattr(module.fiscaluxe_media.ai_router, "route_request", soxta_ai_sorovi)
    module.fiscaluxe_media_buyrugini_bajarish(
        _xabar(
            f"/media {source['id']} | karusel | shorts | "
            "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
            "2026-12-20T21:00:00+05:00"
        )
    )

    assert len(sorovlar) == 1
    assert sorovlar[0].data_classification == "open"
    assert sorovlar[0].secondary_consent is False
    assert source["original_url"] in sorovlar[0].prompt
    assert source["content_permission_source"] in sorovlar[0].prompt
    with database.connection_manager(sinov_bazasi) as conn:
        campaign_row = conn.execute(
            "SELECT * FROM fiscaluxe_media_campaigns WHERE owner_id = ?",
            (EGASI_ID,),
        ).fetchone()
    campaign = database.get_fiscaluxe_media_campaign(campaign_row["id"], EGASI_ID, sinov_bazasi)
    assert campaign["source_valid"] is True
    assert campaign["published_date"] == "2026-12-15"
    assert campaign["source_url"] == source["original_url"]
    assert campaign["content_permission_source"] == source["content_permission_source"]
    assert campaign["verified_figures"] == ["12.5", "3"]
    assert campaign["instagram_format"] == "karusel"
    assert campaign["youtube_format"] == "shorts"
    assert set(campaign["posts"]) == {"telegram", "instagram", "youtube"}
    assert {post["platform"] for post in campaign["posts"].values()} == {
        "telegram", "instagram", "youtube"
    }
    assert all(post["status"] == "pending_approval" for post in campaign["posts"].values())
    assert all(source["original_url"] in post["content"] for post in campaign["posts"].values())
    assert all("12.5" in post["content"] for post in campaign["posts"].values())
    assert all(post["brand"] == "Fiscaluxe" for post in campaign["posts"].values())
    assert len(re.findall(r"\d-slayd:", campaign["posts"]["instagram"]["content"])) == 5
    assert "Kirish:" in campaign["posts"]["youtube"]["content"]
    assert len({post["scheduled_at"] for post in campaign["posts"].values()}) == 3
    assert "karusel" in bot.javoblar[0].text
    assert "Nashr sanasi: 2026-12-15" in bot.javoblar[0].text
    assert len([x for x in bot.xabarlar if x.reply_markup is not None]) == 3

    telegram_post = campaign["posts"]["telegram"]
    preview = next(x for x in bot.xabarlar if f"#{telegram_post['id']}" in x.text)
    approval = next(
        button.callback_data
        for row in preview.reply_markup.keyboard
        for button in row
        if button.text == "Tasdiqlash"
    )
    module.tugma_bosilganda(
        SimpleNamespace(
            id="fiscaluxe-telegram-approval",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=preview,
            data=approval,
        )
    )
    result = database.get_fiscaluxe_media_campaign(campaign["id"], EGASI_ID, sinov_bazasi)
    assert result["posts"]["telegram"]["status"] == "approved"
    assert result["posts"]["instagram"]["status"] == "pending_approval"
    assert result["posts"]["youtube"]["status"] == "pending_approval"
    assert "Faqat shu platformaning holati o'zgardi" in bot.xabarlar[-1].text
    with database.connection_manager(sinov_bazasi) as conn:
        assert conn.execute("SELECT COUNT(*) FROM content_publication_attempts").fetchone()[0] == 0
    assert all(x.chat_id not in {
        "Fiscaluxe Telegram manzili sozlanmagan",
        "Fiscaluxe Instagram manzili sozlanmagan",
        "Fiscaluxe YouTube manzili sozlanmagan",
    } for x in bot.xabarlar)


def test_fiscaluxe_manbada_bolmagan_raqamni_ai_qoshsa_uchala_qoralama_saqlanmaydi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    monkeypatch.setattr(
        module.fiscaluxe_media.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(
            text=_fiscaluxe_ai_javobi(telegram_number="999"),
            model="sinov-model",
        ),
    )
    module.fiscaluxe_media_buyrugini_bajarish(
        _xabar(
            f"/media {source['id']} | karusel | shorts | "
            "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
            "2026-12-20T21:00:00+05:00"
        )
    )

    assert "manbada tasdiqlanmagan raqam" in bot.javoblar[-1].text
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []
    with database.connection_manager(sinov_bazasi) as conn:
        assert conn.execute("SELECT COUNT(*) FROM fiscaluxe_media_campaigns").fetchone()[0] == 0


def test_fiscaluxe_reels_va_besh_daqiqalik_youtube_formatlarini_qabul_qiladi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    reels = (
        "Kadr: iqtisodiy ko'rsatkich sarlavhasi. Ovoz: manbada 12.5 foiz qayd etilgan. "
        "Bu raqamni manbaning davri bilan birga ko'ring. Tafsilot uchun asl manbani oching. "
    ) * 3
    qism = (
        "Manbada 12.5 foiz qayd etilgan. Raqam faqat manbaning o'z davri doirasida "
        "izohlanadi. Boshqa taxmin qo'shilmaydi. "
    ) * 5 + " Fakt chegarasi saqlanadi."
    javob = {
        "telegram_post": "Manbada inflyatsiya 12.5 foiz deb qayd etilgan. Asl manbani ko'ring.",
        "instagram_reels": reels,
        "youtube_script": {
            "kirish": qism,
            "tekshirilgan_fakt": qism,
            "tahlil": qism,
            "xulosa": qism,
        },
    }
    monkeypatch.setattr(
        module.fiscaluxe_media.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(
            text=json.dumps(javob, ensure_ascii=False), model="sinov-model"
        ),
    )
    module.fiscaluxe_media_buyrugini_bajarish(
        _xabar(
            f"/media {source['id']} | reels | video5 | "
            "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
            "2026-12-20T21:00:00+05:00"
        )
    )

    assert "Reels" in bot.javoblar[0].text
    assert "5 daqiqalik video" in bot.javoblar[0].text
    with database.connection_manager(sinov_bazasi) as conn:
        rows = conn.execute(
            "SELECT content FROM content_queue WHERE brand = 'Fiscaluxe' ORDER BY platform"
        ).fetchall()
    reel_post = next(row["content"] for row in rows if "Reels" in row["content"])
    youtube_post = next(row["content"] for row in rows if "YouTube" in row["content"])
    assert 350 <= len(reels) <= 850
    assert "Kadr:" in reel_post
    assert 2400 <= len(youtube_post.split("Manba:", 1)[0]) <= 2700


def test_fiscaluxe_uch_platformada_turli_tekshirilgan_raqamlar_tanlansa_rad_etiladi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    javob = json.loads(_fiscaluxe_ai_javobi())
    javob["instagram_carousel"] = ["3 mlrd so'm bo'yicha xabar."] * 5
    javob["youtube_script"] = {
        "kirish": "3 mlrd so'm haqidagi qisqa sharh.",
        "tekshirilgan_fakt": "Manbada 3 mlrd so'm ko'rsatilgan.",
        "tahlil": "Bu raqam manba xulosasidan olingan.",
        "xulosa": "Tafsilot uchun asl manbaga qarang.",
    }
    monkeypatch.setattr(
        module.fiscaluxe_media.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(
            text=json.dumps(javob, ensure_ascii=False), model="sinov-model"
        ),
    )
    module.fiscaluxe_media_buyrugini_bajarish(
        _xabar(
            f"/media {source['id']} | karusel | shorts | "
            "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
            "2026-12-20T21:00:00+05:00"
        )
    )

    assert "bir xil tekshirilgan raqam" in bot.javoblar[-1].text
    assert database.list_content_queue(EGASI_ID, db_path=sinov_bazasi) == []


def test_fiscaluxe_dublikat_buyruq_bitta_kampaniya_va_uchta_queue_id_qoldiradi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    monkeypatch.setattr(
        module.fiscaluxe_media.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(text=_fiscaluxe_ai_javobi(), model="sinov-model"),
    )
    monkeypatch.setattr(module, "ai_sorovga_ruxsat_olish", lambda _user_id: (True, 0))
    monkeypatch.setattr(module, "ai_sorov_yakunlandi", lambda _user_id: None)
    buyruq = (
        f"/media {source['id']} | karusel | shorts | "
        "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
        "2026-12-20T21:00:00+05:00"
    )
    module.fiscaluxe_media_buyrugini_bajarish(_xabar(buyruq))
    module.fiscaluxe_media_buyrugini_bajarish(_xabar(buyruq))

    with database.connection_manager(sinov_bazasi) as conn:
        campaign_count = conn.execute("SELECT COUNT(*) FROM fiscaluxe_media_campaigns").fetchone()[0]
        queue_count = conn.execute(
            "SELECT COUNT(*) FROM content_queue WHERE brand = 'Fiscaluxe'"
        ).fetchone()[0]
        assert campaign_count == 1, [reply.text for reply in bot.javoblar]
        assert queue_count == 3, [reply.text for reply in bot.javoblar]


def test_fiscaluxe_manba_ruxsati_olib_tashlansa_tasdiq_rad_etiladi(
    monkeypatch, telegram_moduli, sinov_bazasi
):
    module, bot = telegram_moduli
    source = _fiscaluxe_maqolani_import_qilish(sinov_bazasi)
    monkeypatch.setattr(
        module.fiscaluxe_media.ai_router,
        "route_request",
        lambda _request: SimpleNamespace(text=_fiscaluxe_ai_javobi(), model="sinov-model"),
    )
    module.fiscaluxe_media_buyrugini_bajarish(
        _xabar(
            f"/media {source['id']} | karusel | shorts | "
            "2026-12-20T19:00:00+05:00 | 2026-12-20T20:00:00+05:00 | "
            "2026-12-20T21:00:00+05:00"
        )
    )
    campaign = database.get_fiscaluxe_media_campaign(1, EGASI_ID, sinov_bazasi)
    assert campaign is not None, [reply.text for reply in bot.javoblar]
    queue_item = campaign["posts"]["telegram"]
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute(
            "UPDATE digest_sources SET content_permission_status = 'denied' WHERE source_key = ?",
            (source["source_key"],),
        )
    telegram_preview = next(
        x for x in bot.xabarlar if f"#{queue_item['id']}" in x.text
    )
    approval = next(
        button.callback_data
        for row in telegram_preview.reply_markup.keyboard
        for button in row
        if button.text == "Tasdiqlash"
    )

    module.tugma_bosilganda(
        SimpleNamespace(
            id="fiscaluxe-denied-source",
            from_user=SimpleNamespace(id=EGASI_ID),
            message=telegram_preview,
            data=approval,
        )
    )

    current = database.get_content_queue_item(queue_item["id"], EGASI_ID, sinov_bazasi)
    assert current["status"] == "pending_approval"
    assert "manbasi o'zgargan yoki ruxsati amaldagi emas" in bot.callback_javoblari[-1][1]
