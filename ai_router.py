"""LifeOS AI provayderlarini ruxsat, imkoniyat va byudjet bilan boshqaradi."""

from dataclasses import dataclass, field
import argparse
import json
import logging
import math
import os
import re
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None

LOGGER = logging.getLogger("lifeos.ai_router")
GEMINI_MODELS = (
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
)
PROVIDER_CAPABILITIES = {
    "gemini": frozenset({"text", "image", "pdf", "audio", "video"}),
    "openai": frozenset({"text"}),
}
ALLOWED_REQUEST_TYPES = frozenset(PROVIDER_CAPABILITIES["gemini"])
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"


class RouterError(Exception):
    """AI so'rovining foydalanuvchiga ko'rsatiladigan xavfsiz xatosi."""


class ProviderError(Exception):
    """Provayder xatosi; xabarida kalit yoki so'rov matni bo'lmaydi."""

    def __init__(self, safe_message, error_code="PROVIDER_ERROR", retryable=False):
        super().__init__(safe_message)
        self.safe_message = safe_message
        self.error_code = error_code
        self.retryable = bool(retryable)


@dataclass(frozen=True)
class RouterRequest:
    """Provayderga yuboriladigan cheklangan va tasniflangan so'rov."""

    prompt: str
    task_type: str = "matn"
    request_type: str = "text"
    system_instruction: str = ""
    response_json_schema: dict | None = None
    contents: object | None = None
    max_output_tokens: int = 1200
    timeout_seconds: int | None = None
    temperature: float = 0.2
    data_classification: str = "private"
    secondary_consent: bool = False
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    db_path: str | os.PathLike | None = None

    def __post_init__(self):
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("AI so'rovi uchun matn bo'sh bo'lmasligi kerak.")
        if not isinstance(self.system_instruction, str):
            raise ValueError("AI tizim ko'rsatmasi matn bo'lishi kerak.")
        if not isinstance(self.task_type, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.task_type):
            raise ValueError("AI vazifa turi noto'g'ri.")
        if not isinstance(self.request_type, str) or self.request_type not in ALLOWED_REQUEST_TYPES:
            raise ValueError("AI so'rovi turi qo'llab-quvvatlanmaydi.")
        if self.response_json_schema is not None and not isinstance(self.response_json_schema, dict):
            raise ValueError("AI javob sxemasi lug'at ko'rinishida bo'lishi kerak.")
        if self.data_classification not in {"open", "private", "sensitive"}:
            raise ValueError("AI ma'lumotlar tasnifi noto'g'ri.")
        if (
            isinstance(self.max_output_tokens, bool)
            or not isinstance(self.max_output_tokens, int)
            or not 1 <= self.max_output_tokens <= 10000
        ):
            raise ValueError("AI javob tokenlari 1 dan 10000 gacha bo'lishi kerak.")
        if self.timeout_seconds is not None and (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, int)
            or not 1 <= self.timeout_seconds <= 180
        ):
            raise ValueError("AI kutish muddati 1 dan 180 soniyagacha bo'lishi kerak.")
        if (
            isinstance(self.temperature, bool)
            or not isinstance(self.temperature, (int, float))
            or not math.isfinite(self.temperature)
            or not 0 <= self.temperature <= 2
        ):
            raise ValueError("AI harorat sozlamasi 0 dan 2 gacha bo'lishi kerak.")
        if not re.fullmatch(r"[0-9a-f]{32}", self.request_id):
            raise ValueError("AI so'rov raqami noto'g'ri.")


@dataclass(frozen=True)
class ProviderResponse:
    """Matn javobi va maxfiy bo'lmagan foydalanish metama'lumotlari."""

    provider: str
    model: str
    text: str
    request_id: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    manual_import: bool = False


def _env_butun(nom, odatiy, eng_kam=1, eng_kop=100000):
    qiymat = os.getenv(nom, str(odatiy)).strip()
    try:
        son = int(qiymat)
    except (TypeError, ValueError) as xato:
        raise RouterError(f"{nom} butun son bo'lishi kerak.") from xato
    if not eng_kam <= son <= eng_kop:
        raise RouterError(f"{nom} qiymati belgilangan chegaradan tashqarida.")
    return son


def _env_float(nom, odatiy, eng_kam=0.0, eng_kop=1000.0):
    qiymat = os.getenv(nom, str(odatiy)).strip()
    try:
        son = float(qiymat)
    except (TypeError, ValueError) as xato:
        raise RouterError(f"{nom} son bo'lishi kerak.") from xato
    if not math.isfinite(son) or not eng_kam <= son <= eng_kop:
        raise RouterError(f"{nom} qiymati belgilangan chegaradan tashqarida.")
    return son


def _bool_sozlama(nom, odatiy=False):
    qiymat = os.getenv(nom)
    if qiymat is None:
        return odatiy
    return qiymat.strip().casefold() in {"1", "true", "yes", "on", "ha"}


def _kutish_muddati(request):
    if request.timeout_seconds is not None:
        return request.timeout_seconds
    return _env_butun("AI_REQUEST_TIMEOUT_SECONDS", 20, 1, 180)


def get_provider_capabilities():
    """Kalit qiymatlarini qaytarmasdan faollashgan imkoniyatlarni ko'rsatadi."""
    return {
        "gemini": {
            "enabled": (
                bool(os.getenv("LLM_API_KEY", "").strip())
                and genai is not None
                and genai_types is not None
            ),
            "request_types": sorted(PROVIDER_CAPABILITIES["gemini"]),
        },
        "openai": {
            "enabled": (
                bool(os.getenv("OPENAI_API_KEY", "").strip())
                and _bool_sozlama("AI_OPENAI_OPEN_TEXT_ENABLED", False)
            ),
            "request_types": sorted(PROVIDER_CAPABILITIES["openai"]),
        },
    }


def _foydalanuvchi_roziligi_bormi(request, provider):
    if provider == "gemini":
        return True
    return (
        provider == "openai"
        and request.request_type == "text"
        and request.response_json_schema is None
        and request.data_classification == "open"
        and request.secondary_consent is True
        and _bool_sozlama("AI_OPENAI_OPEN_TEXT_ENABLED", False)
    )


def _provider_imkoniyati_bormi(provider, request):
    if request.request_type not in PROVIDER_CAPABILITIES.get(provider, frozenset()):
        return False
    if provider == "openai" and request.response_json_schema is not None:
        return False
    return True


def _xato_kodini_himoyalash(qiymat):
    if not isinstance(qiymat, str):
        return "PROVIDER_ERROR"
    tozalangan = re.sub(r"[^A-Z0-9_]", "_", qiymat.upper())[:40].strip("_")
    return tozalangan or "PROVIDER_ERROR"


def _usage_qaydini_yozish(request, *, attempt, provider, model, latency_ms,
                          input_tokens=None, output_tokens=None,
                          estimated_cost_usd=None, status="success", error_code=None):
    try:
        database.record_llm_usage(
            request_id=request.request_id,
            attempt_number=attempt,
            provider=provider,
            model=model,
            task_type=request.task_type,
            request_type=request.request_type,
            latency_ms=max(0, int(latency_ms)),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost_usd,
            status=status,
            error_code=_xato_kodini_himoyalash(error_code) if error_code else None,
            db_path=request.db_path or database.DB_PATH,
        )
    except Exception as xato:
        LOGGER.warning("AI sarf jurnali yozilmadi: xato_turi=%s", type(xato).__name__)


def _status_olish(xato):
    for nom in ("code", "status_code"):
        qiymat = getattr(xato, nom, None)
        try:
            qiymat = int(qiymat)
        except (TypeError, ValueError):
            continue
        if 100 <= qiymat <= 599:
            return qiymat
    status = getattr(xato, "status", None)
    return status.upper() if isinstance(status, str) else None


def _gemini_xatosini_tasniflash(xato):
    status = _status_olish(xato)
    nom = type(xato).__name__.casefold()
    if status in (401, 403, "UNAUTHENTICATED", "PERMISSION_DENIED"):
        return "Gemini API kaliti yoki ruxsatini tekshiring.", "AUTH", False
    if status in (429, "RESOURCE_EXHAUSTED"):
        return "Gemini API kvotasi yoki so'rov chegarasiga yetildi.", "QUOTA", False
    if status in (404, "NOT_FOUND"):
        return "Gemini modeli topilmadi.", "NOT_FOUND", True
    if isinstance(status, int) and 500 <= status <= 599:
        return "Gemini API serveri vaqtincha ishlamayapti.", f"HTTP_{status}", True
    if status in {"INTERNAL", "UNAVAILABLE", "SERVER_ERROR"} or "servererror" in nom:
        return "Gemini API serveri vaqtincha ishlamayapti.", "SERVER_ERROR", True
    if status == "DEADLINE_EXCEEDED" or "timeout" in nom or "timedout" in nom:
        return "Gemini API javobi belgilangan vaqtda kelmadi.", "TIMEOUT", True
    if isinstance(xato, (ConnectionError, OSError)) or any(
        belgi in nom for belgi in ("connect", "network", "transport", "requesterror")
    ):
        return "Internet yoki Gemini API ga ulanishda muammo bor.", "NETWORK", True
    return "Gemini API so'rovini bajarib bo'lmadi.", "PROVIDER_ERROR", False


def _gemini_xarajat_sozlamalari():
    """Gemini zanjiri uchun ehtiyotkor birlik narxlari va jami chegara."""
    return (
        _env_float("AI_GEMINI_INPUT_USD_PER_MILLION", 1.50),
        _env_float("AI_GEMINI_OUTPUT_USD_PER_MILLION", 9.00),
        _env_float("AI_GEMINI_MAX_ESTIMATED_COST_USD", 0.50, 0.000001, 1000),
    )


def _gemini_kirish_tokenlarini_hisoblash(client, request, contents):
    """Matn va media kirishini hisoblaydi; sxema va qo'shimcha xarajatga zaxira qo'shadi."""
    oxirgi_xato = None
    for model in GEMINI_MODELS:
        try:
            config = genai_types.CountTokensConfig(
                system_instruction=request.system_instruction or None,
            )
            javob = client.models.count_tokens(
                model=model,
                contents=contents,
                config=config,
            )
            tokenlar = getattr(javob, "total_tokens", None)
            if isinstance(tokenlar, bool) or not isinstance(tokenlar, int) or tokenlar < 0:
                raise ProviderError("Gemini kirish hajmini hisoblab bo'lmadi.", "TOKEN_COUNT_INVALID")
            sxema_hajmi = 0
            if request.response_json_schema is not None:
                sxema_matni = json.dumps(
                    request.response_json_schema,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                # Sxema count_tokens natijasiga kirmaydi; UTF-8 baytlarini qo'shimcha zaxira deb olamiz.
                sxema_hajmi = len(sxema_matni.encode("utf-8"))
            # API hisoblagichi taxmin beradi; multimodal va protokol ustamasi uchun 25 foiz, kamida 128 token zaxira.
            ehtiyotkor_kirish = math.ceil((tokenlar + sxema_hajmi) * 1.25) + 128
            return model, tokenlar, ehtiyotkor_kirish
        except ProviderError:
            raise
        except Exception as xato:
            safe, code, retryable = _gemini_xatosini_tasniflash(xato)
            LOGGER.warning(
                "Gemini kirish hajmi hisoblanmadi: model=%s, status=%s, xato_turi=%s",
                model, code, type(xato).__name__,
            )
            oxirgi_xato = ProviderError(safe, code, retryable)
            # Noma'lum modelda keyingi modelni sinash mumkin; boshqa xatoda xarajatni oldindan tasdiqlab bo'lmaydi.
            if code != "NOT_FOUND":
                raise ProviderError(
                    "Gemini so'rovi uchun xarajatni oldindan hisoblab bo'lmadi.",
                    "COST_PREFLIGHT",
                    retryable,
                ) from None
    raise ProviderError(
        "Gemini so'rovi uchun kirish hajmini hisoblaydigan model topilmadi.",
        "COST_PREFLIGHT",
        bool(oxirgi_xato and oxirgi_xato.retryable),
    ) from None


def _gemini_urinish_xarajati(kirish_tokenlari, chiqish_tokenlari):
    input_rate, output_rate, _limit = _gemini_xarajat_sozlamalari()
    return (
        max(0, int(kirish_tokenlari or 0)) * input_rate
        + max(0, int(chiqish_tokenlari or 0)) * output_rate
    ) / 1_000_000


class GeminiProvider:
    """Matn va multimodal so'rovlarni Gemini Flash modellari bilan bajaradi."""

    def generate(self, request):
        if genai is None or genai_types is None:
            raise ProviderError("google-genai kutubxonasi o'rnatilmagan.", "SDK_MISSING")
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            raise ProviderError("LLM_API_KEY sozlanmagan.", "MISSING_KEY")
        try:
            client = genai.Client(
                api_key=api_key,
                http_options=genai_types.HttpOptions(
                    timeout=_kutish_muddati(request) * 1000,
                    retry_options=genai_types.HttpRetryOptions(attempts=1),
                ),
            )
        except Exception as xato:
            safe, code, _retryable = _gemini_xatosini_tasniflash(xato)
            LOGGER.warning("Gemini ulanishi ochilmadi: xato_turi=%s", type(xato).__name__)
            raise ProviderError(safe, code) from None

        try:
            config_qiymatlari = {
                "system_instruction": request.system_instruction or None,
                "temperature": request.temperature,
                "max_output_tokens": request.max_output_tokens,
            }
            if request.response_json_schema is not None:
                config_qiymatlari["response_mime_type"] = "application/json"
                config_qiymatlari["response_json_schema"] = request.response_json_schema
            config = genai_types.GenerateContentConfig(**config_qiymatlari)
            contents = request.contents if request.contents is not None else request.prompt
            try:
                _count_model, _measured_tokens, safe_input_tokens = _gemini_kirish_tokenlarini_hisoblash(
                    client, request, contents
                )
            except ProviderError:
                raise
            input_rate, output_rate, cost_limit = _gemini_xarajat_sozlamalari()
            attempt_ceiling = (
                safe_input_tokens * input_rate
                + request.max_output_tokens * output_rate
            ) / 1_000_000
            full_chain_ceiling = attempt_ceiling * len(GEMINI_MODELS)
            if full_chain_ceiling > cost_limit:
                LOGGER.warning(
                    "Gemini so'rovi xarajat chegarasidan oshdi: hisob=%s, chegara=%s",
                    round(full_chain_ceiling, 6), round(cost_limit, 6),
                )
                raise ProviderError(
                    "Gemini so'rovi barcha model urinishlari uchun belgilangan xarajat chegarasidan oshadi.",
                    "COST_LIMIT",
                )
            oxirgi_xato = ProviderError("Gemini modellari vaqtincha ishlamayapti.", "UNAVAILABLE", True)
            for tartib, model in enumerate(GEMINI_MODELS, 1):
                boshlanish = time.monotonic()
                try:
                    javob = client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=config,
                    )
                    text = getattr(javob, "text", None)
                    latency = int((time.monotonic() - boshlanish) * 1000)
                    if not isinstance(text, str) or not text.strip():
                        xato = ProviderError("Gemini bo'sh javob qaytardi.", "EMPTY_RESPONSE")
                        _usage_qaydini_yozish(
                            request, attempt=tartib, provider="gemini", model=model,
                            latency_ms=latency, estimated_cost_usd=attempt_ceiling,
                            status="failure", error_code=xato.error_code,
                        )
                        raise xato
                    usage = getattr(javob, "usage_metadata", None)
                    input_tokens = getattr(usage, "prompt_token_count", None)
                    output_tokens = getattr(usage, "candidates_token_count", None)
                    actual_cost = (
                        _gemini_urinish_xarajati(input_tokens, output_tokens)
                        if isinstance(input_tokens, int) and isinstance(output_tokens, int)
                        else attempt_ceiling
                    )
                    _usage_qaydini_yozish(
                        request, attempt=tartib, provider="gemini", model=model,
                        latency_ms=latency, input_tokens=input_tokens,
                        output_tokens=output_tokens, estimated_cost_usd=actual_cost,
                    )
                    return ProviderResponse(
                        provider="gemini", model=model, text=text.strip(),
                        request_id=request.request_id, latency_ms=latency,
                        input_tokens=input_tokens, output_tokens=output_tokens,
                        estimated_cost_usd=actual_cost,
                    )
                except ProviderError:
                    raise
                except Exception as xato:
                    latency = int((time.monotonic() - boshlanish) * 1000)
                    safe, code, retryable = _gemini_xatosini_tasniflash(xato)
                    _usage_qaydini_yozish(
                        request, attempt=tartib, provider="gemini", model=model,
                        latency_ms=latency, estimated_cost_usd=attempt_ceiling,
                        status="failure", error_code=code,
                    )
                    LOGGER.warning(
                        "Gemini modeli ishlamadi: model=%s, status=%s, xato_turi=%s",
                        model, code, type(xato).__name__,
                    )
                    oxirgi_xato = ProviderError(safe, code, retryable)
                    if retryable and tartib < len(GEMINI_MODELS):
                        time.sleep(0.5)
                        continue
                    raise oxirgi_xato from None
            raise oxirgi_xato
        finally:
            try:
                client.close()
            except Exception as cleanup_error:
                LOGGER.debug(
                    "Gemini mijozini yopish muvaffaqiyatsiz: xato_turi=%s",
                    type(cleanup_error).__name__,
                )


def _openai_taxminiy_xarajat(prompt, system_instruction, max_output_tokens):
    max_chars = _env_butun("AI_OPENAI_MAX_INPUT_CHARS", 8000, 100, 100000)
    matn_hajmi = len(prompt) + len(system_instruction)
    if matn_hajmi > max_chars:
        raise ProviderError("OpenAI uchun matn belgilangan hajm chegarasidan oshdi.", "INPUT_LIMIT")
    token_chegarasi = _env_butun("AI_OPENAI_MAX_OUTPUT_TOKENS", 500, 1, 10000)
    if max_output_tokens > token_chegarasi:
        raise ProviderError("OpenAI javobi belgilangan token chegarasidan oshdi.", "OUTPUT_LIMIT")
    input_rate = _env_float("AI_OPENAI_INPUT_USD_PER_MILLION", 0.20)
    output_rate = _env_float("AI_OPENAI_OUTPUT_USD_PER_MILLION", 1.00)
    cost_limit = _env_float("AI_OPENAI_MAX_ESTIMATED_COST_USD", 0.01, 0.000001, 1000)
    input_bytes = len(prompt.encode("utf-8")) + len(system_instruction.encode("utf-8"))
    # UTF-8 baytlar soni token sonidan yuqori chegara bo'lib, ko'p baytli matnda xarajatni kam baholamaydi.
    input_tokens_estimate = input_bytes
    estimate = (
        input_tokens_estimate * input_rate
        + max_output_tokens * output_rate
    ) / 1_000_000
    if estimate > cost_limit:
        raise ProviderError("OpenAI so'rovi belgilangan xarajat chegarasidan oshadi.", "COST_LIMIT")
    return estimate


class OpenAIProvider:
    """Faqat ochiq matn so'rovlari uchun OpenAI Responses API adapteri."""

    def generate(self, request):
        if not _foydalanuvchi_roziligi_bormi(request, "openai"):
            raise ProviderError("Ochiq matn uchun OpenAI ga yuborish roziligi yo'q.", "CONSENT_REQUIRED")
        if request.request_type != "text" or request.response_json_schema is not None:
            raise ProviderError("OpenAI adapteri faqat ochiq matn so'roviga ruxsat beradi.", "CAPABILITY")
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ProviderError("OPENAI_API_KEY sozlanmagan.", "MISSING_KEY")
        model = os.getenv("OPENAI_MODEL", "gpt-6-luna").strip()
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", model):
            raise ProviderError("OPENAI_MODEL qiymati noto'g'ri.", "INVALID_MODEL")
        system_instruction = request.system_instruction.strip()
        estimated_cost = _openai_taxminiy_xarajat(
            request.prompt, system_instruction, request.max_output_tokens
        )
        payload = {
            "model": model,
            "instructions": system_instruction,
            "input": request.prompt,
            "max_output_tokens": request.max_output_tokens,
            "store": False,
        }
        http_request = Request(
            OPENAI_RESPONSES_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        boshlanish = time.monotonic()
        try:
            with urlopen(http_request, timeout=_kutish_muddati(request)) as javob:  # nosec B310
                body = json.loads(javob.read().decode("utf-8"))
        except HTTPError as xato:
            latency = int((time.monotonic() - boshlanish) * 1000)
            status = getattr(xato, "code", None)
            code = "HTTP_ERROR"
            safe = "OpenAI API so'rovini bajara olmadi."
            if status in (401, 403):
                safe, code = "OpenAI API kaliti yoki ruxsatini tekshiring.", "AUTH"
            elif status == 429:
                safe, code = "OpenAI API kvotasi yoki so'rov chegarasiga yetildi.", "QUOTA"
            elif isinstance(status, int) and 500 <= status <= 599:
                safe, code = "OpenAI API serveri vaqtincha ishlamayapti.", f"HTTP_{status}"
            _usage_qaydini_yozish(
                request, attempt=1, provider="openai", model=model,
                latency_ms=latency, estimated_cost_usd=estimated_cost,
                status="failure", error_code=code,
            )
            LOGGER.warning("OpenAI so'rovi bajarilmadi: model=%s, status=%s", model, code)
            raise ProviderError(safe, code, isinstance(status, int) and status >= 500) from None
        except (TimeoutError, URLError, OSError) as xato:
            latency = int((time.monotonic() - boshlanish) * 1000)
            _usage_qaydini_yozish(
                request, attempt=1, provider="openai", model=model,
                latency_ms=latency, estimated_cost_usd=estimated_cost,
                status="failure", error_code="NETWORK_OR_TIMEOUT",
            )
            LOGGER.warning("OpenAI so'rovi uzildi: model=%s, xato_turi=%s", model, type(xato).__name__)
            raise ProviderError("OpenAI API ga ulanish yoki kutish vaqti bilan muammo bor.", "NETWORK_OR_TIMEOUT", True) from None
        except (UnicodeError, json.JSONDecodeError, ValueError) as xato:
            latency = int((time.monotonic() - boshlanish) * 1000)
            _usage_qaydini_yozish(
                request, attempt=1, provider="openai", model=model,
                latency_ms=latency, estimated_cost_usd=estimated_cost,
                status="failure", error_code="INVALID_RESPONSE",
            )
            LOGGER.warning("OpenAI javobi o'qilmadi: xato_turi=%s", type(xato).__name__)
            raise ProviderError("OpenAI javobini o'qib bo'lmadi.", "INVALID_RESPONSE") from None

        if not isinstance(body, dict):
            _usage_qaydini_yozish(
                request, attempt=1, provider="openai", model=model,
                latency_ms=int((time.monotonic() - boshlanish) * 1000),
                estimated_cost_usd=estimated_cost, status="failure",
                error_code="INVALID_RESPONSE",
            )
            raise ProviderError("OpenAI javobi obyekt shaklida emas.", "INVALID_RESPONSE")

        text = body.get("output_text") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            parts = []
            if isinstance(body, dict) and isinstance(body.get("output"), list):
                for item in body["output"]:
                    if not isinstance(item, dict) or not isinstance(item.get("content"), list):
                        continue
                    for piece in item["content"]:
                        if isinstance(piece, dict) and piece.get("type") == "output_text":
                            value = piece.get("text")
                            if isinstance(value, str) and value.strip():
                                parts.append(value.strip())
            text = "\n".join(parts)
        latency = int((time.monotonic() - boshlanish) * 1000)
        if not isinstance(text, str) or not text.strip():
            _usage_qaydini_yozish(
                request, attempt=1, provider="openai", model=model,
                latency_ms=latency, estimated_cost_usd=estimated_cost,
                status="failure", error_code="EMPTY_RESPONSE",
            )
            raise ProviderError("OpenAI bo'sh javob qaytardi.", "EMPTY_RESPONSE")

        usage = body.get("usage") if isinstance(body, dict) else None
        input_tokens = usage.get("input_tokens") if isinstance(usage, dict) else None
        output_tokens = usage.get("output_tokens") if isinstance(usage, dict) else None
        actual_estimate = estimated_cost
        if isinstance(input_tokens, int) and isinstance(output_tokens, int):
            input_rate = _env_float("AI_OPENAI_INPUT_USD_PER_MILLION", 0.20)
            output_rate = _env_float("AI_OPENAI_OUTPUT_USD_PER_MILLION", 1.00)
            actual_estimate = (
                input_tokens * input_rate + output_tokens * output_rate
            ) / 1_000_000
        _usage_qaydini_yozish(
            request, attempt=1, provider="openai", model=model,
            latency_ms=latency, input_tokens=input_tokens,
            output_tokens=output_tokens, estimated_cost_usd=actual_estimate,
        )
        return ProviderResponse(
            provider="openai", model=model, text=text.strip(),
            request_id=request.request_id, latency_ms=latency,
            input_tokens=input_tokens, output_tokens=output_tokens,
            estimated_cost_usd=actual_estimate,
        )


def _adapter_olish(provider, adapters=None):
    if adapters is not None and provider in adapters:
        return adapters[provider]
    if provider == "gemini":
        return GeminiProvider()
    if provider == "openai":
        return OpenAIProvider()
    raise RouterError("So'rov uchun ruxsat etilgan AI provayderi topilmadi.")


def route_request(request, adapters=None):
    """So'rovni asosiy provayderga yuboradi, ruxsat bo'lsa matnni zaxiraga o'tkazadi."""
    if not isinstance(request, RouterRequest):
        raise TypeError("RouterRequest obyektini yuborish kerak.")
    max_output_tokens = _env_butun("AI_MAX_OUTPUT_TOKENS", 6000, 1, 10000)
    if request.max_output_tokens > max_output_tokens:
        raise RouterError("AI javobi umumiy token chegarasidan oshdi.")
    primary = os.getenv("AI_PRIMARY_PROVIDER", "gemini").strip().casefold()
    secondary = os.getenv("AI_SECONDARY_PROVIDER", "openai").strip().casefold()
    if primary not in PROVIDER_CAPABILITIES:
        raise RouterError("AI_PRIMARY_PROVIDER gemini yoki openai bo'lishi kerak.")
    if secondary not in PROVIDER_CAPABILITIES:
        secondary = ""

    capabilities = get_provider_capabilities()
    sozlangan_tartib = [primary]
    if secondary and secondary != primary:
        sozlangan_tartib.append(secondary)
    ruxsatli_provayderlar = [
        provider
        for provider in sozlangan_tartib
        if capabilities[provider]["enabled"]
        and _foydalanuvchi_roziligi_bormi(request, provider)
        and _provider_imkoniyati_bormi(provider, request)
    ]

    if not ruxsatli_provayderlar:
        if not capabilities[primary]["enabled"]:
            raise RouterError(
                f"{primary} provayderining kaliti yoki kerakli kutubxonasi sozlanmagan."
            )
        if not _foydalanuvchi_roziligi_bormi(request, primary):
            raise RouterError(
                "Bu ma'lumotni tanlangan provayderga yuborish uchun alohida ochiq matn roziligi kerak."
            )
        if not _provider_imkoniyati_bormi(primary, request):
            raise RouterError(
                f"{primary} provayderi {request.request_type} turini yoki javob shaklini qo'llab-quvvatlamaydi."
            )
        raise RouterError("So'rov uchun faol va ruxsatli AI provayderi topilmadi.")

    tanlangan = ruxsatli_provayderlar[0]
    if tanlangan != primary:
        LOGGER.info(
            "Asosiy provayder tanlovdan chiqarildi; faol ruxsatli provayder tanlandi: provayder=%s",
            tanlangan,
        )
        try:
            return _adapter_olish(tanlangan, adapters).generate(request)
        except ProviderError as xato:
            raise RouterError(xato.safe_message) from None

    try:
        return _adapter_olish(primary, adapters).generate(request)
    except ProviderError as asosiy_xato:
        if (
            not secondary
            or secondary == primary
            or secondary not in ruxsatli_provayderlar
        ):
            raise RouterError(asosiy_xato.safe_message) from None
        try:
            return _adapter_olish(secondary, adapters).generate(request)
        except ProviderError as ikkilamchi_xato:
            LOGGER.warning(
                "AI zaxira provayderi ishlamadi: provayder=%s, model=%s, xato_kodi=%s",
                secondary,
                _xato_kodini_himoyalash(os.getenv("OPENAI_MODEL", "gpt-6-luna")),
                ikkilamchi_xato.error_code,
            )
            raise RouterError(
                f"Asosiy provayder ishlamadi; ruxsatli zaxira ham javob bermadi. {ikkilamchi_xato.safe_message}"
            ) from None


def import_manual_response(text, model, task_type="matn", request_type="text", db_path=None):
    """CLI yoki muharrirdan olingan natijani alohida, mazmunsiz sarf qaydi bilan belgilaydi."""
    if not isinstance(text, str) or not text.strip() or len(text) > 50000:
        raise ValueError("Qo'lda import qilinadigan javob bo'sh yoki juda uzun.")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", model.strip()):
        raise ValueError("Qo'lda ishlatilgan model nomi yaroqsiz.")
    if request_type not in ALLOWED_REQUEST_TYPES:
        raise ValueError("Qo'lda import qilinadigan so'rov turi noto'g'ri.")
    request = RouterRequest(
        prompt="qo'lda import",
        task_type=task_type,
        request_type=request_type,
        data_classification="open",
        request_id=uuid.uuid4().hex,
        db_path=db_path,
    )
    _usage_qaydini_yozish(
        request, attempt=1, provider="manual_import", model=model.strip(),
        latency_ms=0, status="manual_import",
    )
    return ProviderResponse(
        provider="manual_import", model=model.strip(), text=text.strip(),
        request_id=request.request_id, latency_ms=0, manual_import=True,
    )


def _cli_main():
    parser = argparse.ArgumentParser(description="LifeOS AI provayder sinovi va qo'lda natija importi")
    parser.add_argument("--test-openai", action="store_true", help="Ochiq matnni OpenAI da bir marta sinash")
    parser.add_argument("--import-manual", action="store_true", help="Standart kirishdan qo'lda olingan natijani belgilash")
    parser.add_argument("--model", default="manual-model", help="Qo'lda import qilingan natijadagi model nomi")
    args = parser.parse_args()

    if args.import_manual:
        text = sys.stdin.read()
        try:
            natija = import_manual_response(text, args.model)
        except (ValueError, RouterError) as xato:
            print(str(xato))
            return 2
        print(f"Qo'lda import qayd etildi: provayder={natija.provider}, model={natija.model}.")
        return 0

    if args.test_openai:
        print("Faqat maxfiy bo'lmagan matnni yuboring. Matn OpenAI API ga jo'natiladi.")
        try:
            prompt = input("Sinov matni: ").strip()
            rozilik = input("OpenAI ga yuborishga ruxsat uchun OPENAI deb yozing: ").strip()
        except EOFError:
            print("Kiritish yakunlanmadi; hech qanday so'rov yuborilmadi.")
            return 2
        if rozilik != "OPENAI":
            print("Ruxsat berilmadi; hech qanday so'rov yuborilmadi.")
            return 2
        try:
            request = RouterRequest(
                prompt=prompt,
                task_type="open_text_test",
                max_output_tokens=min(300, _env_butun("AI_OPENAI_MAX_OUTPUT_TOKENS", 500, 1, 10000)),
                data_classification="open",
                secondary_consent=True,
            )
            natija = OpenAIProvider().generate(request)
        except (ProviderError, RouterError, ValueError) as xato:
            print(str(xato))
            return 1
        print(f"Javob: {natija.text}")
        print(f"Provayder: {natija.provider}; model: {natija.model}; so'rov vaqti: {natija.latency_ms} ms.")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
