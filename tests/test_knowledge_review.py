import importlib
import sqlite3
import sys
import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import ai_brain
import database


def _bilim_qoshish(sinov_bazasi, nom):
    return database.add_knowledge_node(
        name=nom,
        description=f"{nom} tushunchasining sinov izohi.",
        subject="Fizika",
        source="1-ma'ruza",
        db_path=sinov_bazasi,
    )


def _sana_belgilash(sinov_bazasi, node_id, review_date, review_count=None):
    with database.connection_manager(sinov_bazasi) as conn:
        if review_count is None:
            conn.execute(
                "UPDATE knowledge_nodes SET next_review_date = ? WHERE id = ?",
                (review_date, node_id),
            )
        else:
            conn.execute(
                "UPDATE knowledge_nodes SET next_review_date = ?, review_count = ? WHERE id = ?",
                (review_date, review_count, node_id),
            )


def test_migratsiya_yangi_ustunlarni_va_ertangi_birinchi_sanani_bir_marta_qoshadi(sinov_bazasi):
    bugun = database._bugungi_sana_toshkent()
    tugun = _bilim_qoshish(sinov_bazasi, "Yangi mavzu")

    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    assert tugun["review_count"] == 0
    assert tugun["next_review_date"] == (
        date.fromisoformat(bugun) + timedelta(days=1)
    ).isoformat()
    with database.connection_manager(sinov_bazasi) as conn:
        ustunlar = {row["name"] for row in conn.execute("PRAGMA table_info(knowledge_nodes)")}
        migratsiya_soni = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?", (10,)
        ).fetchone()[0]
    assert {"next_review_date", "review_count"} <= ustunlar
    assert migratsiya_soni == 1


def test_migratsiya_oldingi_bilimlarni_idlarini_saqlab_takrorlashga_qoshadi(tmp_path):
    sinov_bazasi = tmp_path / "oldingi_baza.db"
    with sqlite3.connect(sinov_bazasi) as conn:
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT '')"
        )
        conn.executemany(
            "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
            [(version, f"eski_{version}") for version in range(1, 10)],
        )
        conn.execute(
            """
            CREATE TABLE knowledge_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                subject TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (name, subject, source)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO knowledge_nodes
                (id, name, description, subject, source, created_at, updated_at)
            VALUES (41, 'Eski tugun', 'Oldingi izoh', 'Fizika', '1-ma''ruza', '2026-12-01', '2026-12-01')
            """
        )

    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    tugun = database.get_knowledge_node(41, db_path=sinov_bazasi)
    ertaga = (date.fromisoformat(database._bugungi_sana_toshkent()) + timedelta(days=1)).isoformat()
    assert tugun["name"] == "Eski tugun"
    assert tugun["next_review_date"] == ertaga
    assert tugun["review_count"] == 0
    with database.connection_manager(sinov_bazasi) as conn:
        assert conn.execute("SELECT COUNT(*) FROM knowledge_nodes").fetchone()[0] == 1


def test_faqat_bugun_kelgan_mavzular_chiqadi_va_soni_uchtadan_oshmaydi(sinov_bazasi):
    bugun = date(2026, 12, 11)
    birinchi = _bilim_qoshish(sinov_bazasi, "Mayatnik")
    ikkinchi = _bilim_qoshish(sinov_bazasi, "Tebranish")
    ertaga = _bilim_qoshish(sinov_bazasi, "To'lqin")
    for tugun in (birinchi, ikkinchi):
        _sana_belgilash(sinov_bazasi, tugun["id"], bugun.isoformat())
    _sana_belgilash(
        sinov_bazasi,
        ertaga["id"],
        (bugun + timedelta(days=1)).isoformat(),
    )

    mavzular = ai_brain.due_for_recall(today=bugun.isoformat(), db_path=sinov_bazasi)

    assert [mavzu["name"] for mavzu in mavzular] == ["Mayatnik", "Tebranish"]
    assert all(mavzu["next_review_date"] <= bugun.isoformat() for mavzu in mavzular)
    with pytest.raises(ValueError, match="1 dan 3 tagacha"):
        database.get_due_knowledge_nodes(limit=4, today=bugun.isoformat(), db_path=sinov_bazasi)


def test_due_mavzular_uchta_bilan_cheklanadi(sinov_bazasi):
    bugun = "2026-12-11"
    tugunlar = [_bilim_qoshish(sinov_bazasi, f"Mavzu {raqam}") for raqam in range(5)]
    for tugun in tugunlar:
        _sana_belgilash(sinov_bazasi, tugun["id"], bugun)

    mavzular = database.get_due_knowledge_nodes(today=bugun, db_path=sinov_bazasi)

    assert len(mavzular) == 3


def test_togri_javoblar_oraliqni_3_7_va_21_kunga_uzaytiradi(sinov_bazasi):
    bugun = date(2026, 12, 11)
    tugun = _bilim_qoshish(sinov_bazasi, "Nyuton qonuni")
    joriy_sana = bugun

    for kutilgan_bosqich, oraliq in ((1, 3), (2, 7), (3, 21)):
        _sana_belgilash(sinov_bazasi, tugun["id"], joriy_sana.isoformat())
        natija = database.record_knowledge_review(
            review_id=uuid.uuid4().hex,
            node_id=tugun["id"],
            answered_correctly=True,
            today=joriy_sana.isoformat(),
            db_path=sinov_bazasi,
        )
        joriy_sana += timedelta(days=oraliq)
        yangilangan = database.get_knowledge_node(tugun["id"], db_path=sinov_bazasi)
        assert natija["review_count_after"] == kutilgan_bosqich
        assert natija["next_review_date"] == joriy_sana.isoformat()
        assert yangilangan["review_count"] == kutilgan_bosqich
        assert yangilangan["next_review_date"] == joriy_sana.isoformat()


def test_xato_javob_hisobni_boshlangich_bosqichga_qaytarib_ertaga_belgilaydi(sinov_bazasi):
    bugun = date(2026, 12, 11)
    tugun = _bilim_qoshish(sinov_bazasi, "Energiya")
    _sana_belgilash(sinov_bazasi, tugun["id"], bugun.isoformat(), review_count=2)

    natija = ai_brain.record_recall_result(
        uuid.uuid4().hex,
        tugun["id"],
        False,
        today=bugun.isoformat(),
        db_path=sinov_bazasi,
    )

    assert natija["review_count_after"] == 0
    assert natija["next_review_date"] == (bugun + timedelta(days=1)).isoformat()
    yangilangan = database.get_knowledge_node(tugun["id"], db_path=sinov_bazasi)
    assert yangilangan["review_count"] == 0
    assert yangilangan["next_review_date"] == (bugun + timedelta(days=1)).isoformat()


def test_bitta_tugmani_qayta_bosish_natijani_ozgartirmaydi(sinov_bazasi):
    bugun = date(2026, 12, 11)
    tugun = _bilim_qoshish(sinov_bazasi, "Kuch")
    _sana_belgilash(sinov_bazasi, tugun["id"], bugun.isoformat())
    review_id = uuid.uuid4().hex

    birinchi = database.record_knowledge_review(
        review_id, tugun["id"], True, today=bugun.isoformat(), db_path=sinov_bazasi
    )
    ikkinchi = database.record_knowledge_review(
        review_id, tugun["id"], True, today=bugun.isoformat(), db_path=sinov_bazasi
    )

    assert birinchi["already_recorded"] is False
    assert ikkinchi["already_recorded"] is True
    assert ikkinchi["next_review_date"] == birinchi["next_review_date"]
    assert database.get_knowledge_node(tugun["id"], db_path=sinov_bazasi)["review_count"] == 1
    with database.connection_manager(sinov_bazasi) as conn:
        assert conn.execute("SELECT COUNT(*) FROM knowledge_reviews").fetchone()[0] == 1
    with pytest.raises(ValueError, match="boshqa javob"):
        database.record_knowledge_review(
            review_id, tugun["id"], False, today=bugun.isoformat(), db_path=sinov_bazasi
        )


class SoxtaTakrorlashBoti:
    def __init__(self):
        self.yuborilganlar = []
        self.javoblar = []

    def send_message(self, chat_id, text, **kwargs):
        xabar = SimpleNamespace(
            message_id=len(self.yuborilganlar) + 1,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
        )
        self.yuborilganlar.append({"text": text, "message": xabar, **kwargs})
        return xabar

    def reply_to(self, message, text, **kwargs):
        self.javoblar.append(text)
        return self.send_message(message.chat.id, text, **kwargs)

    def edit_message_reply_markup(self, **kwargs):
        return True

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.javoblar.append(text)


@pytest.fixture
def recall_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    monkeypatch.setenv("ALLOWED_FORUM_CHAT_ID", "")
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    soxta_bot = SoxtaTakrorlashBoti()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    monkeypatch.setattr(database, "DB_PATH", sinov_bazasi)

    asl_olish = ai_brain.due_for_recall
    asl_belgilash = ai_brain.record_recall_result

    def olish(*args, **kwargs):
        kwargs["db_path"] = sinov_bazasi
        return asl_olish(*args, **kwargs)

    def belgilash(*args, **kwargs):
        kwargs["db_path"] = sinov_bazasi
        return asl_belgilash(*args, **kwargs)

    monkeypatch.setattr(ai_brain, "due_for_recall", olish)
    monkeypatch.setattr(ai_brain, "record_recall_result", belgilash)
    yield modul, soxta_bot
    sys.modules.pop("telegram_bot", None)


def _shaxsiy_xabar(text, user_id=7331001):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=text,
    )


def _takrorlash_callback(data, user_id=7331001):
    return SimpleNamespace(
        id=f"sinov-{data}",
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=user_id, type="private"),
            message_id=1,
        ),
    )


def test_recall_egasiga_ikki_mavzu_berib_ertangi_mavzuni_chiqarmaydi(
    recall_bot, sinov_bazasi
):
    modul, soxta_bot = recall_bot
    bugun = database._bugungi_sana_toshkent()
    ertaga = (date.fromisoformat(bugun) + timedelta(days=1)).isoformat()
    birinchi = _bilim_qoshish(sinov_bazasi, "Mayatnik")
    ikkinchi = _bilim_qoshish(sinov_bazasi, "Tebranish")
    kelajak = _bilim_qoshish(sinov_bazasi, "To'lqin")
    _sana_belgilash(sinov_bazasi, birinchi["id"], bugun)
    _sana_belgilash(sinov_bazasi, ikkinchi["id"], bugun)
    _sana_belgilash(sinov_bazasi, kelajak["id"], ertaga)

    modul.takrorlashni_boshlash(_shaxsiy_xabar("/recall"))

    assert len(soxta_bot.yuborilganlar) == 2
    assert "Mayatnik" in soxta_bot.yuborilganlar[0]["text"]
    assert "Tebranish" in soxta_bot.yuborilganlar[1]["text"]
    assert all("To'lqin" not in item["text"] for item in soxta_bot.yuborilganlar)
    assert all(item["reply_markup"] for item in soxta_bot.yuborilganlar)


def test_recall_javob_ochib_bahoni_saqlaydi_va_eski_tugma_idempotent(
    recall_bot, sinov_bazasi
):
    modul, soxta_bot = recall_bot
    bugun = database._bugungi_sana_toshkent()
    tugun = _bilim_qoshish(sinov_bazasi, "Mayatnik")
    _sana_belgilash(sinov_bazasi, tugun["id"], bugun)

    modul.takrorlashni_boshlash(_shaxsiy_xabar("/recall"))
    karta = soxta_bot.yuborilganlar[0]
    korsatish = karta["reply_markup"].keyboard[0][0].callback_data
    modul.takrorlash_javobini_belgilash(_takrorlash_callback(korsatish))

    javob_xabari = soxta_bot.yuborilganlar[-1]
    assert tugun["description"] in javob_xabari["text"]
    baholash = javob_xabari["reply_markup"].keyboard[0][0].callback_data
    tugma = _takrorlash_callback(baholash)
    modul.takrorlash_javobini_belgilash(tugma)
    modul.takrorlash_javobini_belgilash(tugma)

    yangilangan = database.get_knowledge_node(tugun["id"], db_path=sinov_bazasi)
    assert yangilangan["review_count"] == 1
    assert yangilangan["next_review_date"] == (
        date.fromisoformat(bugun) + timedelta(days=3)
    ).isoformat()
    assert "hisoblagich o'zgarmadi" in soxta_bot.yuborilganlar[-1]["text"]


def test_recall_buyruqi_begona_foydalanuvchiga_mavzularni_bermaydi(recall_bot, sinov_bazasi):
    modul, soxta_bot = recall_bot
    tugun = _bilim_qoshish(sinov_bazasi, "Maxfiy mavzu")
    _sana_belgilash(sinov_bazasi, tugun["id"], database._bugungi_sana_toshkent())

    modul.takrorlashni_boshlash(_shaxsiy_xabar("/recall", user_id=9876543))

    assert len(soxta_bot.yuborilganlar) == 1
    assert soxta_bot.yuborilganlar[0]["text"] == "Ruxsat yo'q"
    assert not any("Maxfiy mavzu" in item["text"] for item in soxta_bot.yuborilganlar)
