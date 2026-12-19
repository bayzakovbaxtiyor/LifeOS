"""Dominant FX uchun manbali, faqat demo mazmunidagi post qoralamalari."""

import hashlib
import json
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import ai_router
import content_queue
import database
import publisher

logger = logging.getLogger("lifeos.dominant_fx")
TOSHKENT = ZoneInfo("Asia/Tashkent")
_RAQAM = re.compile(r"(?<![\w])[-+]?\d+(?:[.,]\d+)?(?![\w])")


class DominantFXError(Exception):
    """Dominant FX demo qoralamasi uchun xavfsiz xato."""


def tahrirni_tekshirish(oldingi, yangi_sarlavha, yangi_matn):
    """Demo qoralamasida manba va kanalga oid o'zgarmas maydonlarni saqlaydi."""
    if yangi_sarlavha != oldingi["public_fields"].get("title"):
        raise ValueError("Dominant FX qoralamasida sarlavhani o'zgartirib bo'lmaydi.")
    eski_qatorlar = oldingi["content"].splitlines()
    yangi_qatorlar = yangi_matn.splitlines()
    ruxsatli_tahrir_qatorlari = {"Muallif kuzatuvi:", "O'quv izohi:"}

    def ozgaruvchan(qator):
        return any(qator.startswith(belgi) for belgi in ruxsatli_tahrir_qatorlari)

    eski_qolip = [qator for qator in eski_qatorlar if not ozgaruvchan(qator)]
    yangi_qolip = [qator for qator in yangi_qatorlar if not ozgaruvchan(qator)]
    if eski_qolip != yangi_qolip:
        raise ValueError(
            "Demo matnida kanal, manba, vaqt, bozor vositasi, tahlil turi va xavfsizlik izohi saqlanishi kerak."
        )
    for belgi in ruxsatli_tahrir_qatorlari:
        qatorlar = [qator for qator in yangi_qatorlar if qator.startswith(belgi)]
        if len(qatorlar) != 1 or not qatorlar[0][len(belgi):].strip():
            raise ValueError(f"{belgi[:-1]} qatori bo'sh qolmasligi kerak.")


def _bir_qator(matn, nom, limit):
    if not isinstance(matn, str):
        raise ValueError(f"{nom} matn bo'lishi kerak.")
    matn = matn.strip()
    if not matn or len(matn) > limit or "\n" in matn or "\r" in matn:
        raise ValueError(f"{nom} bo'sh bo'lmasin, bir qatorda va {limit} belgigacha bo'lsin.")
    return matn


def _ixtiyoriy_bir_qator(matn, nom, limit):
    if matn is None or (isinstance(matn, str) and matn.strip() in {"", "-"}):
        return None
    return _bir_qator(matn, nom, limit)


def _vaqtni_tekshirish(matn):
    matn = _bir_qator(matn, "Muallif qayd etgan vaqt", 40)
    try:
        vaqt = datetime.fromisoformat(matn.replace("Z", "+00:00"))
    except ValueError as xato:
        raise ValueError("Vaqt ISO shaklida, masalan 2026-12-16T18:30:00+05:00 bo'lishi kerak.") from xato
    if vaqt.tzinfo is None or vaqt.utcoffset() is None:
        raise ValueError("Muallif qayd etgan vaqtda vaqt mintaqasi bo'lishi kerak.")
    return matn


def _narxni_tekshirish(matn):
    matn = _ixtiyoriy_bir_qator(matn, "Kirish narxi", 32)
    if matn is None:
        return None
    try:
        qiymat = Decimal(matn.replace(",", "."))
    except InvalidOperation as xato:
        raise ValueError("Kirish narxi musbat son bo'lishi yoki bo'sh qolishi kerak.") from xato
    if not qiymat.is_finite() or qiymat <= 0:
        raise ValueError("Kirish narxi musbat va chekli son bo'lishi kerak.")
    return matn


def _ai_javobini_olish(instrument, tahlil_turi, kuzatuv, oqish_izohi):
    schema = {
        "type": "object",
        "properties": {
            "edited_observation": {"type": "string"},
            "edited_learning_note": {"type": "string"},
        },
        "required": ["edited_observation", "edited_learning_note"],
        "additionalProperties": False,
        "propertyOrdering": ["edited_observation", "edited_learning_note"],
    }
    prompt = (
        "Muallif kiritgan demo kuzatuvi va o'quv izohini imlo hamda ravonlik uchun tahrirla. "
        "Yangi fakt, raqam, vaqt, narx, savdo yo'nalishi, prognoz, signal yoki tavsiya qo'shma. "
        "Bozor vositasi va tahlil turi faqat kontekst; ulardan yangi xulosa chiqarmagin. "
        "Kiritilmagan kirish narxi yoki yo'nalishni tilga olma. Faqat JSON maydonlarini qaytar. "
        "O'zbek lotin yozuvidan foydalan. Bu faqat demo o'quv matni.\n\n"
        f"Bozor vositasi: {instrument}\nTahlil turi: {tahlil_turi}\n"
        f"Muallif kuzatuvi: {kuzatuv}\nMuallif o'quv izohi: {oqish_izohi}"
    )
    request = ai_router.RouterRequest(
        prompt=prompt,
        task_type="dominant_fx_demo_edit",
        request_type="text",
        system_instruction=(
            "Siz faqat muallif matnini tahrirlaysiz. Moliyaviy qaror, savdo signali yoki "
            "yangi bozor faktini bermang. Yetishmayotgan qiymatni taxmin qilmang."
        ),
        response_json_schema=schema,
        max_output_tokens=600,
        timeout_seconds=20,
        temperature=0,
        data_classification="sensitive",
        secondary_consent=False,
    )
    try:
        response = ai_router.route_request(request)
    except ai_router.RouterError as xato:
        raise DominantFXError(xato.safe_message) from None
    try:
        answer = json.loads(response.text)
    except (json.JSONDecodeError, TypeError):
        logger.warning("Dominant FX AI JSON javobi o'qilmadi: model=%s", response.model)
        raise DominantFXError("AI tahriri belgilangan JSON shaklida kelmadi.") from None
    if not isinstance(answer, dict) or set(answer) != {"edited_observation", "edited_learning_note"}:
        raise DominantFXError("AI tahriri kutilgan ikki matn maydonini bermadi.")
    tahrirlangan = []
    for key in ("edited_observation", "edited_learning_note"):
        qiymat = answer[key]
        if not isinstance(qiymat, str) or not qiymat.strip() or len(qiymat.strip()) > 1200:
            raise DominantFXError("AI tahriridan kelgan matn bo'sh yoki juda uzun.")
        qiymat = qiymat.strip()
        if any("\u0400" <= belgisi <= "\u04ff" for belgisi in qiymat):
            raise DominantFXError("AI javobida kirill harfi bor. Qayta urinib ko'ring.")
        tahrirlangan.append(qiymat)
    input_numbers = set(_RAQAM.findall(f"{kuzatuv} {oqish_izohi}"))
    output_numbers = set(_RAQAM.findall(" ".join(tahrirlangan)))
    if not output_numbers.issubset(input_numbers):
        raise DominantFXError("AI tahririda muallif kiritmagan raqam bor; qoralama saqlanmadi.")
    return tahrirlangan[0], tahrirlangan[1], response.model


def demo_qoralama_yaratish(
    *, egasi_id, kanal_turi, instrument, tahlil_turi, qayd_vaqti, manba,
    muallif_kuzatuvi, oqish_izohi, kirish_narxi=None, yonalish=None,
    db_path=database.DB_PATH,
):
    """Tahrirlangan demo post tayyorlaydi; faqat egasi keyin tasdiqlab chiqaradi."""
    if kanal_turi not in {"open", "vip"}:
        raise ValueError("Kanal turi open yoki vip bo'lishi kerak.")
    instrument = _bir_qator(instrument, "Bozor vositasi", 50)
    tahlil_turi = _bir_qator(tahlil_turi, "Tahlil turi", 80)
    qayd_vaqti = _vaqtni_tekshirish(qayd_vaqti)
    manba = _bir_qator(manba, "Manba", 300)
    muallif_kuzatuvi = _bir_qator(muallif_kuzatuvi, "Muallif kuzatuvi", 1200)
    oqish_izohi = _bir_qator(oqish_izohi, "O'quv izohi", 1200)
    kirish_narxi = _narxni_tekshirish(kirish_narxi)
    yonalish = _ixtiyoriy_bir_qator(yonalish, "Muallif kiritgan demo yo'nalishi", 40)
    kanal_manzili = publisher.dominant_fx_sinov_kanali_olish(kanal_turi)

    edited_observation, edited_learning_note, _model = _ai_javobini_olish(
        instrument, tahlil_turi, muallif_kuzatuvi, oqish_izohi
    )
    kanal_nomi = "Ochiq demo kuzatuv" if kanal_turi == "open" else "VIP demo kuzatuv (yopiq)"
    qatorlar = [
        f"Dominant FX — {kanal_nomi}",
        f"Bozor vositasi: {instrument}",
        f"Tahlil turi: {tahlil_turi}",
        f"Muallif qayd etgan vaqt: {qayd_vaqti}",
        f"Manba: {manba}",
        f"Muallif kuzatuvi: {edited_observation}",
        f"O'quv izohi: {edited_learning_note}",
    ]
    if kirish_narxi is not None:
        qatorlar.append(f"Muallif kiritgan demo kirish narxi: {kirish_narxi}")
    if yonalish is not None:
        qatorlar.append(f"Muallif kiritgan demo yo'nalishi: {yonalish}")
    qatorlar.append("Faqat demo o'quv kuzatuvi; real savdo qarori yoki tavsiya emas.")
    content = "\n".join(qatorlar)
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "channel_type": kanal_turi,
                "instrument": instrument,
                "analysis": tahlil_turi,
                "recorded_at": qayd_vaqti,
                "source": manba,
                "observation": muallif_kuzatuvi,
                "learning_note": oqish_izohi,
                "entry_price": kirish_narxi,
                "direction": yonalish,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return content_queue.qoralamani_yaratish(
        egasi_id=egasi_id,
        brend="Dominant FX",
        platforma="telegram",
        manzil=kanal_manzili,
        reja_vaqti=datetime.now(TOSHKENT).replace(microsecond=0).isoformat(),
        ommaviy_maydonlar={"title": f"Dominant FX — {kanal_nomi}", "body": content},
        manba_korsatkichi=manba,
        manba_kaliti=f"dominant_fx:{kanal_turi}:{fingerprint}",
        kanal_turi=kanal_turi,
        db_path=db_path,
    )
