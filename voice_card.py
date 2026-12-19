"""Bayzak0f ovoz kartasi va qoralama tayyorlash oqimi."""

import json
import re
import unicodedata

import ai_router
import database

_WORD = re.compile(r"[^\W\d_]+(?:['’ʻʼ][^\W\d_]+)*", re.UNICODE)
_CYRILLIC = re.compile(r"[\u0400-\u052f\u2de0-\u2dff\ua640-\ua69f\u1c80-\u1c8f]")
_STYLE_PHRASES = (
    "rostini aytsam", "to'g'risi", "xullas", "qisqasi", "menimcha",
    "aslida", "balki", "chunki", "demak", "juda", "lekin", "shunchaki", "yana",
)
_NEUTRAL_WORDS = frozenset(
    "va ham esa lekin ammo biroq chunki ki yoki bilan uchun bu shu men mening menga "
    "mendan o'zim o'z".split()
)


class VoiceCardError(Exception):
    """Bayzak0f uslub kartasi uchun xavfsiz xato."""


def _sozlarni_olish(matn):
    return [soz.replace("’", "'").replace("ʻ", "'").replace("ʼ", "'") for soz in _WORD.findall(matn.casefold())]


def _lotin_harflarigina(matn):
    return all(
        not belgi.isalpha() or unicodedata.name(belgi, "").startswith("LATIN")
        for belgi in matn
    )


def namuna_matnini_tekshirish(matn):
    """Namuna qabul qilishda hajm va yozuv turini tekshiradi."""
    if not isinstance(matn, str):
        raise ValueError("Post namunasi matn bo'lishi kerak.")
    matn = matn.strip()
    if not 20 <= len(matn) <= 2500 or _CYRILLIC.search(matn) or not _lotin_harflarigina(matn):
        raise ValueError("Post 20–2500 belgi bo'lsin va o'zbek lotin yozuvida bo'lsin.")
    return matn


def uslub_kartasini_tuzish(namunalar):
    """Uch matndan faqat murojaat, xavfsiz odatiy so'z va uzunlik belgilarini chiqaradi."""
    if not isinstance(namunalar, (list, tuple)) or len(namunalar) != 3:
        raise ValueError("Uslub kartasi uchun aynan uchta post namunasi kerak.")
    tozalangan = []
    for namuna in namunalar:
        tozalangan.append(namuna_matnini_tekshirish(namuna))

    gap_uzunliklari = []
    savol_bormi = False
    undov_bormi = False
    soz_uchrashi = {ibora: 0 for ibora in _STYLE_PHRASES}
    siz_soni = 0
    sen_soni = 0
    for matn in tozalangan:
        sozlar = _sozlarni_olish(matn)
        siz_soni += sum(
            bool(re.fullmatch(r"siz(?:lar|ga|ni|dan|ning|da)?", soz)) for soz in sozlar
        )
        sen_soni += sum(
            bool(re.fullmatch(r"sen(?:lar|ga|ni|dan|ning|da)?", soz)) for soz in sozlar
        )
        gaplar = [q for q in re.split(r"(?<=[.!?…])\s+", matn) if q.strip()]
        gap_uzunliklari.extend(max(1, len(_sozlarni_olish(q))) for q in gaplar)
        savol_bormi = savol_bormi or "?" in matn
        undov_bormi = undov_bormi or "!" in matn
        for ibora in _STYLE_PHRASES:
            ibora_sozlari = tuple(_sozlarni_olish(ibora))
            if any(
                tuple(sozlar[index:index + len(ibora_sozlari)]) == ibora_sozlari
                for index in range(max(0, len(sozlar) - len(ibora_sozlari) + 1))
            ):
                soz_uchrashi[ibora] += 1

    if siz_soni and sen_soni:
        murojaat = "Aralash siz va sen shakli"
    elif siz_soni:
        murojaat = "Siz shakli"
    elif sen_soni:
        murojaat = "Sen shakli"
    else:
        murojaat = "Bevosita murojaat aniqlanmadi"
    odatiy_sozlar = [
        ibora for ibora, son in sorted(soz_uchrashi.items(), key=lambda juft: (-juft[1], juft[0]))
        if son >= 2
    ][:6]
    ohang = []
    if savol_bormi:
        ohang.append("Savol gaplar uchraydi")
    if undov_bormi:
        ohang.append("Undov belgisi uchraydi")
    if not ohang:
        ohang.append("Tinch bayon")
    if not gap_uzunliklari:
        raise ValueError("Post namunalarida tahlil qilinadigan jumla topilmadi.")
    return {
        "murojaat": murojaat,
        "odatiy_sozlar": odatiy_sozlar,
        "jumla_uzunligi": {
            "ortacha_soz": round(sum(gap_uzunliklari) / len(gap_uzunliklari), 1),
            "kamida_soz": min(gap_uzunliklari),
            "kopida_soz": max(gap_uzunliklari),
        },
        "ohang": ohang,
    }


def uslub_kartasi_matni(profile):
    gap = profile["jumla_uzunligi"]
    sozlar = ", ".join(profile["odatiy_sozlar"]) or "Takrorlanuvchi uslubiy so'z aniqlanmadi"
    return (
        f"Murojaat: {profile['murojaat']}\n"
        f"Odatiy so'zlar: {sozlar}\n"
        f"Jumla uzunligi: o'rtacha {gap['ortacha_soz']} so'z; "
        f"namunalarda {gap['kamida_soz']}–{gap['kopida_soz']} so'z oralig'i.\n"
        f"Ohang: {', '.join(profile['ohang'])}"
    )


def _goya_matnini_tekshirish(goya):
    if not isinstance(goya, str):
        raise ValueError("Post g'oyasi matn bo'lishi kerak.")
    goya = goya.strip()
    if not 8 <= len(goya) <= 500 or "\n" in goya or "\r" in goya:
        raise ValueError("Post g'oyasi bir qatorda va 8–500 belgi bo'lsin.")
    if _CYRILLIC.search(goya) or not _lotin_harflarigina(goya):
        raise ValueError("Post g'oyasini o'zbek lotin yozuvida kiriting.")
    return goya


def _qoralamani_tekshirish(goya, qoralama, profile):
    if not isinstance(qoralama, str):
        raise VoiceCardError("AI qoralamasi matn ko'rinishida kelmadi.")
    qoralama = qoralama.strip()
    if not 8 <= len(qoralama) <= 1200 or "\n" in qoralama or "\r" in qoralama:
        raise VoiceCardError("AI qoralamasi bo'sh, ko'p qatorli yoki juda uzun.")
    if _CYRILLIC.search(qoralama) or not _lotin_harflarigina(qoralama):
        raise VoiceCardError("AI qoralamasida lotin bo'lmagan harf bor; qoralama saqlanmadi.")
    if len(re.findall(r"[!?]|\.{1,3}", qoralama)) > 1:
        raise VoiceCardError("AI qoralamasi bir jumladan oshdi; yangi voqea qo'shilmasligi uchun rad etildi.")

    goya_sozlari = _sozlarni_olish(goya)
    qoralama_sozlari = _sozlarni_olish(qoralama)
    uslubiy_sozlar = {
        token for ibora in profile["odatiy_sozlar"] for token in _sozlarni_olish(ibora)
    }
    ruxsatli = set(goya_sozlari) | uslubiy_sozlar | _NEUTRAL_WORDS
    if not set(qoralama_sozlari).issubset(ruxsatli):
        raise VoiceCardError("AI qoralamasida g'oyada bo'lmagan yangi mazmun bor; qoralama saqlanmadi.")
    if not set(goya_sozlari).issubset(set(qoralama_sozlari)):
        raise VoiceCardError("AI qoralamasi muallif g'oyasining ayrim so'zlarini tushirib qoldirdi.")
    raqamlar = set(re.findall(r"\d+(?:[.,]\d+)?", goya))
    if not set(re.findall(r"\d+(?:[.,]\d+)?", qoralama)).issubset(raqamlar):
        raise VoiceCardError("AI qoralamasiga muallif kiritmagan raqam qo'shildi.")
    return qoralama


def post_qoralamasini_tuzish(goya, profile):
    """Uslub kartasi va faqat berilgan g'oyadan bitta cheklangan qoralama tuzadi."""
    goya = _goya_matnini_tekshirish(goya)
    profile = database._uslub_kartasini_tekshirish(profile)
    schema = {
        "type": "object",
        "properties": {"draft": {"type": "string"}},
        "required": ["draft"],
        "additionalProperties": False,
        "propertyOrdering": ["draft"],
    }
    prompt = (
        "Bayzak0f muallifi uchun bitta qisqa, tabiiy post jumlasini tayyorla. "
        "Yagona shaxsiy mazmun manbai muallif bergan g'oya. Yangi voqea, natija, sabab, "
        "his, shaxs, joy, sana yoki raqam qo'shma. G'oyadagi asosiy so'zlarni aynan saqla; "
        "faqat berilgan uslub kartasidagi odatiy ibora va grammatik bog'lovchini ishlat. "
        "Uchta namuna matni berilmagan va ularni taxmin qilma. Faqat JSON qaytar; o'zbek lotin yozuvida yoz.\n\n"
        f"Uslub kartasi:\n{uslub_kartasi_matni(profile)}\n\nMuallif g'oyasi: {goya}"
    )
    request = ai_router.RouterRequest(
        prompt=prompt,
        task_type="bayzak0f_voice_card",
        request_type="text",
        system_instruction=(
            "Faqat g'oyadagi shaxsiy voqeani saqla. Yangi shaxsiy fakt yoki voqea qo'shma. "
            "Yozuv muallifning tabiiy uslubiga mos, bitta jumla va o'zbek lotin yozuvida bo'lsin."
        ),
        response_json_schema=schema,
        max_output_tokens=350,
        timeout_seconds=20,
        temperature=0.2,
        data_classification="sensitive",
        secondary_consent=False,
    )
    try:
        response = ai_router.route_request(request)
    except ai_router.RouterError as xato:
        raise VoiceCardError(xato.safe_message) from None
    try:
        payload = json.loads(response.text)
    except (json.JSONDecodeError, TypeError):
        raise VoiceCardError("AI javobi belgilangan JSON shaklida kelmadi.") from None
    if not isinstance(payload, dict) or set(payload) != {"draft"}:
        raise VoiceCardError("AI javobida kutilgan qoralama maydoni yo'q.")
    return _qoralamani_tekshirish(goya, payload["draft"], profile)
