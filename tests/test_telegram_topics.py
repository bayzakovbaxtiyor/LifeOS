import importlib
import sqlite3
import sys
from types import SimpleNamespace

import pytest

import database


@pytest.fixture
def forum_bot(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("ALLOWED_FORUM_CHAT_ID", "-1001234567890")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    yield modul
    sys.modules.pop("telegram_bot", None)


class SinovBot:
    def __init__(self):
        self.javoblar = []
        self.xabarlar = []
        self.tugma_javoblari = []
        self.yaratilgan_topiklar = []
        self.yopilgan_topiklar = []

    def reply_to(self, message, text, **kwargs):
        self.javoblar.append(
            {"chat_id": message.chat.id, "text": text, "reply_markup": kwargs.get("reply_markup")}
        )
        return SimpleNamespace(message_id=len(self.javoblar), chat=message.chat, text=text)

    def send_message(self, chat_id, text, **kwargs):
        self.xabarlar.append(
            {
                "chat_id": chat_id,
                "text": text,
                "message_thread_id": kwargs.get("message_thread_id"),
            }
        )
        return SimpleNamespace(message_id=len(self.xabarlar), chat=SimpleNamespace(id=chat_id), text=text)

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.tugma_javoblari.append({"id": callback_id, "text": text, **kwargs})

    def create_forum_topic(self, chat_id, name):
        thread_id = 90 + len(self.yaratilgan_topiklar)
        self.yaratilgan_topiklar.append({"chat_id": chat_id, "name": name, "thread_id": thread_id})
        return SimpleNamespace(message_thread_id=thread_id)

    def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, username=None)

    def close_forum_topic(self, chat_id, message_thread_id):
        self.yopilgan_topiklar.append((chat_id, message_thread_id))
        return True

    def edit_message_reply_markup(self, **kwargs):
        return True


def _forum_xabari(thread_id, text, user_id=7331001, chat_id=-1001234567890):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id),
        chat=SimpleNamespace(id=chat_id, type="supergroup", is_forum=True),
        message_thread_id=thread_id,
        text=text,
    )


def _shaxsiy_xabar(text, user_id=7331001):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=text,
    )


def _topik_tugmasi(data, user_id=7331001):
    return SimpleNamespace(
        id=f"tugma-{data}",
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=user_id, type="private"),
            message_id=1,
        ),
    )


def _bazaga_yollash(monkeypatch, bazasi):
    for name in (
        "bind_telegram_topic",
        "get_telegram_topic",
        "unbind_telegram_topic",
        "get_task",
        "complete_task",
        "get_task_telegram_topic",
        "bind_task_telegram_topic",
        "archive_task_telegram_topic",
    ):
        asl_funksiyasi = getattr(database, name)

        def vaqtinchalik_bazaga_yollash(*args, _asl=asl_funksiyasi, **kwargs):
            kwargs["db_path"] = bazasi
            return _asl(*args, **kwargs)

        monkeypatch.setattr(database, name, vaqtinchalik_bazaga_yollash)


def test_forum_topigi_bir_marta_saqlanadi_va_uzilgach_nofoal_boladi(sinov_bazasi):
    birinchi = database.bind_telegram_topic(
        -1001234567890, 11, "Matematika", 7331001, db_path=sinov_bazasi
    )
    qayta_boglangan = database.bind_telegram_topic(
        -1001234567890, 11, "Oliy matematika", 7331001, db_path=sinov_bazasi
    )

    assert birinchi["id"] == qayta_boglangan["id"]
    assert qayta_boglangan["subject"] == "Oliy matematika"
    assert len(database.get_telegram_topics(-1001234567890, db_path=sinov_bazasi)) == 1

    uzilgan = database.unbind_telegram_topic(
        -1001234567890, 11, db_path=sinov_bazasi
    )
    assert uzilgan["status"] == "inactive"
    assert database.get_telegram_topic(-1001234567890, 11, db_path=sinov_bazasi) is None
    assert database.get_telegram_topic(
        -1001234567890, 11, active_only=False, db_path=sinov_bazasi
    )["status"] == "inactive"
    assert database.unbind_telegram_topic(
        -1001234567890, 11, db_path=sinov_bazasi
    ) is None


def test_oltinchi_migratsiya_oldingi_forum_boglanishini_saqlaydi(tmp_path):
    db_path = tmp_path / "avvalgi_sxema.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """
        )
        conn.executemany(
            "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
            [(versiya, f"sinov_{versiya}") for versiya in range(1, 6)],
        )
        conn.execute(
            """
            CREATE TABLE telegram_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL CHECK (chat_id < 0),
                thread_id INTEGER NOT NULL CHECK (thread_id > 0),
                subject TEXT NOT NULL,
                topic_type TEXT NOT NULL DEFAULT 'subject',
                status TEXT NOT NULL DEFAULT 'active',
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (chat_id, thread_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX idx_telegram_topics_chat_status
            ON telegram_topics(chat_id, status, subject)
            """
        )
        conn.execute(
            """
            INSERT INTO telegram_topics (
                id, chat_id, thread_id, subject, topic_type, status,
                created_by, created_at, updated_at
            ) VALUES (7, -1001234567890, 11, 'Matematika', 'subject',
                      'active', 7331001, 'yaratildi', 'yangilandi')
            """
        )

    database.initialize_database(db_path)
    topik = database.get_telegram_topic(
        -1001234567890, 11, active_only=False, db_path=db_path
    )
    assert topik["id"] == 7
    assert topik["subject"] == "Matematika"
    assert topik["status"] == "active"
    assert topik["task_id"] is None
    assert topik["topic_link"] is None


def test_ikki_fan_javobi_kelgan_topikda_qoladi(
    forum_bot, sinov_bazasi, monkeypatch
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.telegram_topigini_boglash(_forum_xabari(11, "/topic_bind Matematika"))
    forum_bot.telegram_topigini_boglash(_forum_xabari(12, "/topic_bind Fizika"))
    forum_bot.boglangan_forum_topigiga_javob(_forum_xabari(11, "Hosila nima?"))
    forum_bot.boglangan_forum_topigiga_javob(_forum_xabari(12, "Kuch nima?"))

    assert [xabar["message_thread_id"] for xabar in soxta_bot.xabarlar] == [11, 12, 11, 12]
    assert "Matematika" in soxta_bot.xabarlar[2]["text"]
    assert "Fizika" in soxta_bot.xabarlar[3]["text"]
    assert "Hosila nima?" not in soxta_bot.xabarlar[2]["text"]
    assert "Kuch nima?" not in soxta_bot.xabarlar[3]["text"]


def test_egasi_boshqa_guruh_yoki_topikdan_foydalana_olmaydi(
    forum_bot, sinov_bazasi, monkeypatch
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.telegram_topigini_boglash(
        _forum_xabari(21, "/topic_bind Fizika", chat_id=-1009999999999)
    )
    forum_bot.boglangan_forum_topigiga_javob(_forum_xabari(22, "Bog'lanmagan mavzu"))

    assert database.get_telegram_topics(-1001234567890, db_path=sinov_bazasi) == []
    assert len(soxta_bot.xabarlar) == 1
    assert soxta_bot.xabarlar[0]["text"] == "Bu forum guruhiga LifeOS ruxsat bermagan."
    assert soxta_bot.xabarlar[0]["message_thread_id"] == 21


def test_begona_a_zoga_topikni_boglash_ruxsat_berilmaydi(
    forum_bot, sinov_bazasi, monkeypatch
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.telegram_topigini_boglash(
        _forum_xabari(31, "/topic_bind Yashirin fan", user_id=8111222)
    )
    forum_bot.telegram_topigini_boglash(_forum_xabari(31, "/topic_bind Matematika"))
    forum_bot.boglangan_forum_topigiga_javob(
        _forum_xabari(31, "Begona xabar", user_id=8111222)
    )

    topics = database.get_telegram_topics(-1001234567890, db_path=sinov_bazasi)
    assert len(topics) == 1
    assert topics[0]["subject"] == "Matematika"
    assert database.get_telegram_topic(-1001234567890, 31, db_path=sinov_bazasi) is not None
    assert soxta_bot.javoblar[-1]["text"] == "Ruxsat yo'q"
    assert len(soxta_bot.xabarlar) == 1
    assert "Begona xabar" not in soxta_bot.xabarlar[0]["text"]


def test_guruhdagi_shaxsiy_buyruq_va_tugma_malumot_ochmaydi(
    forum_bot, monkeypatch
):
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)
    monkeypatch.setattr(
        database,
        "get_tasks",
        lambda **_kwargs: pytest.fail("Guruhda shaxsiy vazifalar bazasiga murojaat qilindi"),
    )
    monkeypatch.setattr(
        database,
        "toggle_task_status",
        lambda *_args, **_kwargs: pytest.fail("Guruhdagi tugma vazifani o'zgartirdi"),
    )

    forum_bot.vazifalar_royxati(_forum_xabari(41, "/tasks"))
    tugma = SimpleNamespace(
        id="guruh-tugmasi",
        data="toggle_1",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=-1001234567890, type="supergroup"),
            message_id=1,
        ),
    )
    forum_bot.tugma_bosilganda(tugma)

    assert "faqat bot bilan shaxsiy chatda" in soxta_bot.javoblar[-1]["text"]
    assert soxta_bot.tugma_javoblari[-1]["show_alert"] is True


def test_task_topic_buyrughi_topikni_faqat_bir_marta_yaratadi(
    forum_bot, sinov_bazasi, monkeypatch
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    vazifa = database.add_task("Hisobotni yakunlash", "Universitet", db_path=sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.vazifa_topigini_ochish(_shaxsiy_xabar(f"/task_topic {vazifa['id']}"))
    forum_bot.vazifa_topigini_ochish(_shaxsiy_xabar(f"/task_topic {vazifa['id']}"))

    boglanish = database.get_task_telegram_topic(vazifa["id"], db_path=sinov_bazasi)
    assert len(soxta_bot.yaratilgan_topiklar) == 1
    assert soxta_bot.javoblar[0]["text"].startswith(f"#{vazifa['id']} vazifasi uchun yangi topik")
    assert soxta_bot.javoblar[1]["text"].startswith(f"#{vazifa['id']} vazifasining mavjud topigi")
    assert boglanish["status"] == "active"
    assert boglanish["topic_link"] == "https://t.me/c/1234567890/90/90"


def test_task_topic_boyicha_mavjud_bolmagan_id_tushunarli_javob_beradi(
    forum_bot, sinov_bazasi, monkeypatch
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.vazifa_topigini_ochish(_shaxsiy_xabar("/task_topic 999"))

    assert "Bunday ID li vazifa topilmadi" in soxta_bot.javoblar[-1]["text"]
    assert soxta_bot.yaratilgan_topiklar == []


@pytest.mark.parametrize(
    "tanlov, kutilgan_holat, yopilishi_kerak",
    [("tk", "active", False), ("tc", "closed", True)],
)
def test_done_tasdigida_topik_yopiladi_yoki_ochiq_qoladi(
    forum_bot, sinov_bazasi, monkeypatch, tanlov, kutilgan_holat, yopilishi_kerak
):
    _bazaga_yollash(monkeypatch, sinov_bazasi)
    vazifa = database.add_task("Konspekt yozish", "O'qish", db_path=sinov_bazasi)
    boglanish = database.bind_task_telegram_topic(
        task_id=vazifa["id"],
        chat_id=-1001234567890,
        thread_id=91,
        subject=f"#{vazifa['id']} Konspekt yozish",
        created_by=7331001,
        topic_link="https://t.me/c/1234567890/91/91",
        db_path=sinov_bazasi,
    )
    soxta_bot = SinovBot()
    monkeypatch.setattr(forum_bot, "bot", soxta_bot)

    forum_bot.vazifa_bajarildi_tg(_shaxsiy_xabar(f"/done {vazifa['id']}"))
    assert soxta_bot.javoblar[-1]["reply_markup"] is not None
    forum_bot.tugma_bosilganda(_topik_tugmasi(f"{tanlov}_{vazifa['id']}"))

    yakuniy = database.get_task_telegram_topic(vazifa["id"], db_path=sinov_bazasi)
    assert yakuniy["status"] == kutilgan_holat
    assert yakuniy["topic_link"] == boglanish["topic_link"]
    assert bool(soxta_bot.yopilgan_topiklar) is yopilishi_kerak
    if yopilishi_kerak:
        assert yakuniy["closed_at"] is not None
        assert "Havola: https://t.me/c/1234567890/91/91" in soxta_bot.xabarlar[-1]["text"]
    else:
        assert yakuniy["closed_at"] is None
