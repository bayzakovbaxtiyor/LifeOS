import importlib
import sys
from types import SimpleNamespace

import pytest

import ai_brain
import database


@pytest.fixture
def brain_bot(monkeypatch):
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
        self.keyingi_qadam = None

    def reply_to(self, message, text, **kwargs):
        natija = SimpleNamespace(
            message_id=len(self.javoblar) + 1,
            chat=message.chat,
            text=text,
        )
        self.javoblar.append({"text": text, "message": natija, **kwargs})
        return natija

    def send_message(self, chat_id, text, **kwargs):
        natija = SimpleNamespace(
            message_id=len(self.xabarlar) + 1,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
        )
        self.xabarlar.append({"text": text, "message": natija, **kwargs})
        return natija

    def register_next_step_handler(self, message, callback, *args, **kwargs):
        self.keyingi_qadam = (callback, args)

    def edit_message_reply_markup(self, **kwargs):
        return True

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.tugma_javoblari.append({"id": callback_id, "text": text, **kwargs})


def _xabari(text, user_id=7331001):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=text,
    )


def _callback(data, message_id=1, user_id=7331001):
    return SimpleNamespace(
        id=f"cb-{data}",
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=user_id, type="private"),
            message_id=message_id,
        ),
    )


def _brain_bazaga_yollash(monkeypatch, bazasi):
    asl_saqlash = ai_brain.save_approved_knowledge
    asl_qidirish = ai_brain.search_knowledge

    def saqlash(*args, **kwargs):
        kwargs["db_path"] = bazasi
        return asl_saqlash(*args, **kwargs)

    def qidirish(*args, **kwargs):
        kwargs["db_path"] = bazasi
        return asl_qidirish(*args, **kwargs)

    monkeypatch.setattr(ai_brain, "save_approved_knowledge", saqlash)
    monkeypatch.setattr(ai_brain, "search_knowledge", qidirish)


def test_tasdiqlangan_tugunlar_manba_va_boglangan_mavzular_bilan_topiladi(sinov_bazasi):
    mayatnik = ai_brain.save_approved_knowledge(
        "Mayatnik",
        "Mayatnik muvozanat holati atrofida tebranadi.",
        "Fizika",
        "3-ma'ruza",
        db_path=sinov_bazasi,
    )
    davr = ai_brain.save_approved_knowledge(
        "Tebranish davri",
        "Bir to'liq tebranish uchun ketgan vaqt.",
        "Fizika",
        "3-ma'ruza",
        db_path=sinov_bazasi,
    )
    ai_brain.save_approved_knowledge(
        "Gravitatsiya",
        "Jismlar orasidagi tortishish hodisasi.",
        "Fizika",
        "2-ma'ruza",
        db_path=sinov_bazasi,
    )
    ai_brain.link_concepts(mayatnik["id"], davr["id"], "o'lchov", db_path=sinov_bazasi)

    natijalar = ai_brain.search_knowledge("mayatnik", db_path=sinov_bazasi)

    assert len(natijalar) == 1
    assert natijalar[0]["name"] == "Mayatnik"
    assert natijalar[0]["source"] == "3-ma'ruza"
    assert natijalar[0]["related_nodes"][0]["name"] == "Tebranish davri"


def test_tahrir_qidiruv_indeksini_yangilaydi_va_ochirish_natijani_chiqaradi(sinov_bazasi):
    tugun = ai_brain.save_approved_knowledge(
        "Mayatnik",
        "Jism tebranma harakat qiladi.",
        "Fizika",
        "3-ma'ruza",
        db_path=sinov_bazasi,
    )
    ikkinchi = ai_brain.save_approved_knowledge(
        "Tebranish davri",
        "Tebranish uchun ketadigan vaqt.",
        "Fizika",
        "3-ma'ruza",
        db_path=sinov_bazasi,
    )
    ai_brain.link_concepts(tugun["id"], ikkinchi["id"], db_path=sinov_bazasi)

    tahrirlangan = ai_brain.edit_knowledge(
        tugun["id"], name="Mexanik tebranish", db_path=sinov_bazasi
    )

    assert tahrirlangan["name"] == "Mexanik tebranish"
    assert ai_brain.search_knowledge("mayatnik", db_path=sinov_bazasi) == []
    assert ai_brain.search_knowledge("mexanik", db_path=sinov_bazasi)[0]["id"] == tugun["id"]

    ai_brain.delete_knowledge(tugun["id"], db_path=sinov_bazasi)

    assert ai_brain.search_knowledge("mexanik", db_path=sinov_bazasi) == []
    assert database.get_related_knowledge_nodes(ikkinchi["id"], db_path=sinov_bazasi) == []


def test_bekor_qilingan_qoralama_bazaga_yozilmaydi(brain_bot, sinov_bazasi, monkeypatch):
    _brain_bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(brain_bot, "bot", soxta_bot)

    brain_bot.ai_brain_oqishni_boshlash(_xabari("/learn Fizika | Mayatnik | 3-ma'ruza"))
    token = brain_bot.PENDING_BRAIN_DRAFTS[(7331001, 7331001)]["token"]
    brain_bot.ai_brain_izohini_qabul_qilish(
        _xabari("Mayatnik muvozanat holati atrofida tebranadi."), token
    )
    brain_bot.ai_brain_qoralama_tugmasi(_callback(f"kb_cancel_{token}", message_id=1))

    assert database.search_knowledge_nodes("mayatnik", db_path=sinov_bazasi) == []
    assert (7331001, 7331001) not in brain_bot.PENDING_BRAIN_DRAFTS


def test_cancel_buyruqi_izoh_kutilayotgan_qoralamani_ochiradi(
    brain_bot, sinov_bazasi, monkeypatch
):
    _brain_bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(brain_bot, "bot", soxta_bot)

    brain_bot.ai_brain_oqishni_boshlash(_xabari("/learn Fizika | Mayatnik | 3-ma'ruza"))
    token = brain_bot.PENDING_BRAIN_DRAFTS[(7331001, 7331001)]["token"]
    brain_bot.ai_brain_izohini_qabul_qilish(_xabari("/cancel"), token)

    assert (7331001, 7331001) not in brain_bot.PENDING_BRAIN_DRAFTS
    assert database.search_knowledge_nodes("mayatnik", db_path=sinov_bazasi) == []


def test_tasdiqlashdan_keyin_brain_buyrugi_manba_bilan_qidiradi(
    brain_bot, sinov_bazasi, monkeypatch
):
    _brain_bazaga_yollash(monkeypatch, sinov_bazasi)
    soxta_bot = SinovBot()
    monkeypatch.setattr(brain_bot, "bot", soxta_bot)

    brain_bot.ai_brain_oqishni_boshlash(_xabari("/learn Fizika | Mayatnik | 3-ma'ruza"))
    token = brain_bot.PENDING_BRAIN_DRAFTS[(7331001, 7331001)]["token"]
    brain_bot.ai_brain_izohini_qabul_qilish(
        _xabari("Mayatnik muvozanat holati atrofida tebranadi."), token
    )
    brain_bot.ai_brain_qoralama_tugmasi(_callback(f"kb_save_{token}", message_id=1))
    brain_bot.ai_brain_qidirish(_xabari("/brain mayatnik"))

    assert "Mayatnik" in soxta_bot.javoblar[-1]["text"]
    assert "Manba: 3-ma'ruza" in soxta_bot.javoblar[-1]["text"]
    assert database.search_knowledge_nodes("mayatnik", db_path=sinov_bazasi)[0]["name"] == "Mayatnik"
