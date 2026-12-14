import json
from types import SimpleNamespace

import pytest

import ai_router
import database


class _SoxtaProvayder:
    def __init__(self, javob=None, xato=None):
        self.javob = javob
        self.xato = xato
        self.sorovlar = []

    def generate(self, request):
        self.sorovlar.append(request)
        if self.xato is not None:
            raise self.xato
        return self.javob


def _asosiy_sozlamalar(monkeypatch, openai=True):
    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "gemini")
    monkeypatch.setenv("AI_SECONDARY_PROVIDER", "openai")
    monkeypatch.setenv("AI_OPENAI_OPEN_TEXT_ENABLED", "true")
    monkeypatch.setenv("LLM_API_KEY", "sinov-gemini-kaliti")
    if openai:
        monkeypatch.setenv("OPENAI_API_KEY", "sinov-openai-kaliti")
    else:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def test_gemini_uzilishi_rozilikli_ochiq_matnni_openai_ga_otkazadi(monkeypatch):
    _asosiy_sozlamalar(monkeypatch)
    gemini = _SoxtaProvayder(
        xato=ai_router.ProviderError("Gemini vaqtincha ishlamayapti.", "HTTP_503", True)
    )
    ochiq_matn = ai_router.RouterRequest(
        prompt="Ochiq sinov matni",
        task_type="open_text_test",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=True,
    )
    openai = _SoxtaProvayder(
        javob=ai_router.ProviderResponse(
            provider="openai", model="gpt-6-luna", text="Sinov javobi",
            request_id=ochiq_matn.request_id, latency_ms=12,
        )
    )

    natija = ai_router.route_request(
        ochiq_matn,
        adapters={"gemini": gemini, "openai": openai},
    )

    assert natija.provider == "openai"
    assert natija.text == "Sinov javobi"
    assert len(gemini.sorovlar) == len(openai.sorovlar) == 1


def test_maxfiy_matn_gemini_uzilganda_openai_ga_yuborilmaydi(monkeypatch):
    _asosiy_sozlamalar(monkeypatch)
    gemini = _SoxtaProvayder(
        xato=ai_router.ProviderError("Gemini vaqtincha ishlamayapti.", "HTTP_503", True)
    )
    openai = _SoxtaProvayder(
        javob=ai_router.ProviderResponse(
            provider="openai", model="gpt-6-luna", text="Yuborilmasligi kerak",
            request_id="1" * 32, latency_ms=1,
        )
    )
    request = ai_router.RouterRequest(
        prompt="Shaxsiy vazifa nomi",
        task_type="plan",
        max_output_tokens=200,
        data_classification="sensitive",
        secondary_consent=True,
    )

    with pytest.raises(ai_router.RouterError, match="Gemini"):
        ai_router.route_request(request, adapters={"gemini": gemini, "openai": openai})

    assert len(gemini.sorovlar) == 1
    assert openai.sorovlar == []


def test_ikkinchi_provayder_uchun_alohida_rozilik_shart(monkeypatch):
    _asosiy_sozlamalar(monkeypatch)
    gemini = _SoxtaProvayder(
        xato=ai_router.ProviderError("Gemini uzildi.", "NETWORK", True)
    )
    openai = _SoxtaProvayder(
        javob=ai_router.ProviderResponse(
            provider="openai", model="gpt-6-luna", text="Yuborilmasligi kerak",
            request_id="2" * 32, latency_ms=1,
        )
    )
    request = ai_router.RouterRequest(
        prompt="Ochiq matn",
        task_type="open_text_test",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=False,
    )

    with pytest.raises(ai_router.RouterError):
        ai_router.route_request(request, adapters={"gemini": gemini, "openai": openai})

    assert openai.sorovlar == []


def test_kalitsiz_provayder_imkoniyatlar_royxatida_faol_emas(monkeypatch):
    _asosiy_sozlamalar(monkeypatch, openai=False)

    imkoniyatlar = ai_router.get_provider_capabilities()

    assert imkoniyatlar["gemini"]["enabled"] is True
    assert imkoniyatlar["openai"]["enabled"] is False
    assert imkoniyatlar["openai"]["request_types"] == ["text"]
    assert "image" in imkoniyatlar["gemini"]["request_types"]
    assert "pdf" in imkoniyatlar["gemini"]["request_types"]


def test_kalitsiz_asosiy_provayder_tanlovdan_chiqib_rozilikli_ochiq_matn_zaxiraga_otadi(
    monkeypatch,
):
    _asosiy_sozlamalar(monkeypatch)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    ochiq_matn = ai_router.RouterRequest(
        prompt="Ochiq sinov matni",
        task_type="open_text_test",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=True,
    )
    gemini = _SoxtaProvayder(
        xato=ai_router.ProviderError("Gemini chaqirilmasligi kerak.", "MISSING_KEY")
    )
    openai = _SoxtaProvayder(
        javob=ai_router.ProviderResponse(
            provider="openai", model="gpt-6-luna", text="Ruxsatli javob",
            request_id=ochiq_matn.request_id, latency_ms=8,
        )
    )

    natija = ai_router.route_request(
        ochiq_matn,
        adapters={"gemini": gemini, "openai": openai},
    )

    assert natija.provider == "openai"
    assert len(gemini.sorovlar) == 0
    assert len(openai.sorovlar) == 1


def test_kalitsiz_ikkilamchi_provayder_asosiy_uzilganda_chaqirilmaydi(monkeypatch):
    _asosiy_sozlamalar(monkeypatch, openai=False)
    request = ai_router.RouterRequest(
        prompt="Ochiq sinov matni",
        task_type="open_text_test",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=True,
    )
    gemini = _SoxtaProvayder(
        xato=ai_router.ProviderError("Gemini uzildi.", "HTTP_503", True)
    )
    openai = _SoxtaProvayder(
        javob=ai_router.ProviderResponse(
            provider="openai", model="gpt-6-luna", text="Yuborilmasligi kerak",
            request_id=request.request_id, latency_ms=1,
        )
    )

    with pytest.raises(ai_router.RouterError, match="Gemini"):
        ai_router.route_request(
            request,
            adapters={"gemini": gemini, "openai": openai},
        )

    assert len(gemini.sorovlar) == 1
    assert openai.sorovlar == []


def test_openai_xarajat_chegarasi_tarmoqdan_oldin_tekshiriladi(monkeypatch, sinov_bazasi):
    _asosiy_sozlamalar(monkeypatch)
    monkeypatch.setenv("AI_OPENAI_MAX_INPUT_CHARS", "100")
    tarmoq_sorovlari = []
    monkeypatch.setattr(ai_router, "urlopen", lambda *args, **kwargs: tarmoq_sorovlari.append(args))
    request = ai_router.RouterRequest(
        prompt="x" * 101,
        task_type="open_text_test",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=True,
        db_path=sinov_bazasi,
    )

    with pytest.raises(ai_router.ProviderError, match="hajm chegarasi"):
        ai_router.OpenAIProvider().generate(request)

    assert tarmoq_sorovlari == []


def test_openai_xarajat_taxmini_kop_baytli_matnni_kam_baholamaydi(monkeypatch):
    monkeypatch.setenv("AI_OPENAI_MAX_INPUT_CHARS", "10000")
    monkeypatch.setenv("AI_OPENAI_MAX_OUTPUT_TOKENS", "10")
    monkeypatch.setenv("AI_OPENAI_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("AI_OPENAI_OUTPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("AI_OPENAI_MAX_ESTIMATED_COST_USD", "1")
    prompt = "o‘qish " * 100
    system_instruction = "faqat ochiq matn"

    taxmin = ai_router._openai_taxminiy_xarajat(prompt, system_instruction, 1)
    eng_kam_taxmin = (
        len(prompt.encode("utf-8")) + len(system_instruction.encode("utf-8"))
    ) / 1_000_000

    assert taxmin >= eng_kam_taxmin


def test_openai_javob_va_tokenlar_jurnallanadi_lekin_matn_saqlanmaydi(
    monkeypatch, sinov_bazasi
):
    _asosiy_sozlamalar(monkeypatch)
    yuklangan_sorov = {}
    javob_matni = {
        "output_text": "Ochiq matn uchun sinov javobi",
        "usage": {"input_tokens": 31, "output_tokens": 12},
    }

    class _SoxtaJavob:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(javob_matni).encode("utf-8")

    def _urlopen(sorov, timeout):
        yuklangan_sorov["body"] = json.loads(sorov.data.decode("utf-8"))
        yuklangan_sorov["timeout"] = timeout
        return _SoxtaJavob()

    monkeypatch.setattr(ai_router, "urlopen", _urlopen)
    request = ai_router.RouterRequest(
        prompt="Ochiq maxfiy bo'lmagan matn",
        task_type="open_text_test",
        system_instruction="Qisqa javob ber.",
        max_output_tokens=200,
        data_classification="open",
        secondary_consent=True,
        db_path=sinov_bazasi,
    )

    natija = ai_router.OpenAIProvider().generate(request)
    qaydlar = database.get_llm_usage_logs(request.request_id, db_path=sinov_bazasi)

    assert natija.provider == "openai"
    assert natija.text == "Ochiq matn uchun sinov javobi"
    assert yuklangan_sorov["body"]["store"] is False
    assert yuklangan_sorov["timeout"] == 20
    assert len(qaydlar) == 1
    assert qaydlar[0]["input_tokens"] == 31
    assert qaydlar[0]["output_tokens"] == 12
    assert "prompt" not in qaydlar[0]
    assert "Ochiq maxfiy bo'lmagan matn" not in str(qaydlar)
    assert "sinov-openai-kaliti" not in str(qaydlar)


def test_gemini_flash_zanjiri_urinishlarni_va_sarfni_qayd_etadi(monkeypatch, sinov_bazasi):
    _asosiy_sozlamalar(monkeypatch)
    monkeypatch.setattr(ai_router.time, "sleep", lambda _soniya: None)
    chaqiruvlar = []

    class _GeminiXatosi(Exception):
        code = 503

    class _Modellar:
        def count_tokens(self, **kwargs):
            assert kwargs["model"] == ai_router.GEMINI_MODELS[0]
            return SimpleNamespace(total_tokens=100)

        def generate_content(self, **kwargs):
            chaqiruvlar.append(kwargs["model"])
            if len(chaqiruvlar) == 1:
                raise _GeminiXatosi("maxfiy matn logga chiqmasligi kerak")
            return SimpleNamespace(
                text='{"tayyor": true}',
                usage_metadata=SimpleNamespace(prompt_token_count=22, candidates_token_count=7),
            )

    class _SoxtaMijoz:
        def __init__(self, **_kwargs):
            self.models = _Modellar()

        def close(self):
            return None

    class _SoxtaTurlar:
        HttpOptions = lambda **kwargs: kwargs
        HttpRetryOptions = lambda **kwargs: kwargs
        GenerateContentConfig = lambda **kwargs: kwargs
        CountTokensConfig = lambda **kwargs: kwargs

    monkeypatch.setattr(ai_router, "genai", SimpleNamespace(Client=_SoxtaMijoz))
    monkeypatch.setattr(ai_router, "genai_types", _SoxtaTurlar)
    request = ai_router.RouterRequest(
        prompt="Shaxsiy matn jurnalda bo'lmasin",
        task_type="plan",
        response_json_schema={"type": "object"},
        db_path=sinov_bazasi,
    )

    natija = ai_router.route_request(request)
    qaydlar = database.get_llm_usage_logs(request.request_id, db_path=sinov_bazasi)

    assert natija.provider == "gemini"
    assert chaqiruvlar == list(ai_router.GEMINI_MODELS[:2])
    assert [qayd["status"] for qayd in qaydlar] == ["failure", "success"]
    assert qaydlar[0]["error_code"] == "HTTP_503"
    assert qaydlar[1]["input_tokens"] == 22
    assert qaydlar[1]["output_tokens"] == 7
    assert qaydlar[1]["estimated_cost_usd"] > 0
    assert "Shaxsiy matn" not in str(qaydlar)


def test_gemini_xarajat_chegarasi_oshsa_modelga_yubormaydi(monkeypatch, sinov_bazasi):
    _asosiy_sozlamalar(monkeypatch)
    monkeypatch.setenv("AI_GEMINI_MAX_ESTIMATED_COST_USD", "0.0001")
    chaqiruvlar = []

    class _Modellar:
        def count_tokens(self, **_kwargs):
            return SimpleNamespace(total_tokens=1000)

        def generate_content(self, **kwargs):
            chaqiruvlar.append(kwargs)
            return SimpleNamespace(text="javob")

    class _SoxtaMijoz:
        def __init__(self, **_kwargs):
            self.models = _Modellar()

        def close(self):
            return None

    class _SoxtaTurlar:
        HttpOptions = lambda **kwargs: kwargs
        HttpRetryOptions = lambda **kwargs: kwargs
        GenerateContentConfig = lambda **kwargs: kwargs
        CountTokensConfig = lambda **kwargs: kwargs

    monkeypatch.setattr(ai_router, "genai", SimpleNamespace(Client=_SoxtaMijoz))
    monkeypatch.setattr(ai_router, "genai_types", _SoxtaTurlar)
    request = ai_router.RouterRequest(
        prompt="Xarajati cheklanadigan matn",
        task_type="plan",
        max_output_tokens=100,
        db_path=sinov_bazasi,
    )

    with pytest.raises(ai_router.ProviderError, match="xarajat chegarasidan oshadi"):
        ai_router.GeminiProvider().generate(request)

    assert chaqiruvlar == []


def test_manual_natija_alohida_provayder_sifatida_qayd_etiladi(sinov_bazasi):
    natija = ai_router.import_manual_response(
        "Muharrirda olingan javob",
        "tashqi-model",
        task_type="open_text_test",
        db_path=sinov_bazasi,
    )
    qaydlar = database.get_llm_usage_logs(natija.request_id, db_path=sinov_bazasi)

    assert natija.manual_import is True
    assert natija.provider == "manual_import"
    assert natija.text == "Muharrirda olingan javob"
    assert qaydlar[0]["status"] == "manual_import"
    assert qaydlar[0]["input_tokens"] is None
    assert "Muharrirda olingan javob" not in str(qaydlar)
