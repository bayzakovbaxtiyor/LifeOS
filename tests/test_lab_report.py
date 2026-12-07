import base64
import importlib
import sys
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document

import lab_report


@pytest.fixture
def kichik_png():
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4d8AAAAASUVORK5CYII="
    )


def _hujjat_matni(hujjat):
    return "\n".join(qator.text for qator in hujjat.paragraphs)


def test_hisobot_wordda_ochiladi_va_berilgan_natijani_saqlaydi(tmp_path, kichik_png):
    yoli = lab_report.create_lab_report(
        "Fizika",
        "Mayatnik davrini o'lchash",
        goal="Mayatnik tebranish davrini o'lchash",
        result="O'lchangan davr: 2.4 sekund",
        images=[kichik_png],
        output_dir=tmp_path,
    )

    hujjat = Document(yoli)
    matn = _hujjat_matni(hujjat)
    assert "AMALIY ISH HISOBOTI" in matn
    assert "Fizika" in matn
    assert "Mayatnik davrini o'lchash" in matn
    assert "O'lchangan davr: 2.4 sekund" in matn
    assert "Talaba to'ldiradi" in matn
    assert len(hujjat.inline_shapes) == 1
    assert hujjat.styles["Normal"].font.size.pt == 14
    assert hujjat.styles["Normal"].paragraph_format.line_spacing == 1.5


def test_hisobotlar_noyob_manzilga_yoziladi(tmp_path):
    birinchi = lab_report.create_lab_report("Fizika", "Sinov", output_dir=tmp_path)
    ikkinchi = lab_report.create_lab_report("Fizika", "Sinov", output_dir=tmp_path)

    assert birinchi != ikkinchi
    assert birinchi.exists() and ikkinchi.exists()
    assert Document(birinchi).paragraphs
    assert Document(ikkinchi).paragraphs


@pytest.fixture
def bot_moduli(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    return importlib.import_module("telegram_bot")


class SoxtaBot:
    def __init__(self):
        self.xabarlar = []
        self.hujjatlar = []
        self.javoblar = []
        self.keyingi_id = 1

    def _xabar(self, chat_id, matn, reply_markup=None):
        xabar = SimpleNamespace(
            message_id=self.keyingi_id,
            chat=SimpleNamespace(id=chat_id, type="private"),
            matn=matn,
            reply_markup=reply_markup,
        )
        self.keyingi_id += 1
        self.xabarlar.append(xabar)
        return xabar

    def reply_to(self, message, matn, **kwargs):
        return self._xabar(message.chat.id, matn, kwargs.get("reply_markup"))

    def send_message(self, chat_id, matn, **kwargs):
        return self._xabar(chat_id, matn, kwargs.get("reply_markup"))

    def edit_message_reply_markup(self, **kwargs):
        self.javoblar.append(("tugmalar", kwargs))

    def answer_callback_query(self, callback_id, matn="", **kwargs):
        self.javoblar.append((callback_id, matn))

    def send_document(self, chat_id, fayl, **kwargs):
        self.hujjatlar.append((chat_id, fayl.name, fayl.read(), kwargs))


def _foydalanuvchi_xabari(user_id, matn):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinovchi"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=matn,
    )


def _callback(user_id, token, message_id, amal="ok"):
    return SimpleNamespace(
        id="callback-sinov",
        data=f"lr_{amal}_{token}",
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            message_id=message_id,
            chat=SimpleNamespace(id=user_id, type="private"),
        ),
    )


def test_bot_faqat_oxirgi_korilgan_qoralamani_tasdiqlaydi(bot_moduli, monkeypatch, tmp_path):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli.lab_report, "EXPORT_DIR", tmp_path)

    bot_moduli.amaliy_hisobotni_boshlash(
        _foydalanuvchi_xabari(7331001, "/labreport Fizika | Mayatnik davrini o'lchash")
    )
    pending_key = (7331001, 7331001)
    eski_token = bot_moduli.PENDING_LAB_REPORTS[pending_key]["token"]
    assert soxta_bot.hujjatlar == []
    assert "Talaba to'ldiradi" in soxta_bot.xabarlar[-1].matn

    bot_moduli.amaliy_hisobot_maydonini_toldirish(
        _foydalanuvchi_xabari(7331001, "/labset natija | O'lchangan davr: 2.4 sekund")
    )
    yangi_token = bot_moduli.PENDING_LAB_REPORTS[pending_key]["token"]
    assert yangi_token != eski_token

    bot_moduli.tugma_bosilganda(_callback(7331001, eski_token, soxta_bot.xabarlar[-2].message_id))
    assert soxta_bot.hujjatlar == []

    bot_moduli.tugma_bosilganda(_callback(7331001, yangi_token, soxta_bot.xabarlar[-1].message_id))
    assert len(soxta_bot.hujjatlar) == 1
    yuborilgan = Document(BytesIO(soxta_bot.hujjatlar[0][2]))
    assert "O'lchangan davr: 2.4 sekund" in _hujjat_matni(yuborilgan)
    assert pending_key not in bot_moduli.PENDING_LAB_REPORTS


def test_begona_foydalanuvchi_hisobot_qoralamasini_ocholmaydi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)

    bot_moduli.amaliy_hisobotni_boshlash(
        _foydalanuvchi_xabari(7331002, "/labreport Fizika | Sinov")
    )

    assert not bot_moduli.PENDING_LAB_REPORTS
    assert "Ruxsat yo'q" in soxta_bot.xabarlar[-1].matn
