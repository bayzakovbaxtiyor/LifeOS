"""Til mashqlari, IELTS baholari va lug'at kartalari uchun matn yordamchilari."""

from datetime import date, datetime
from zoneinfo import ZoneInfo


TIL_NOMLARI = {"en": "Ingliz tili", "de": "Nemis tili", "ru": "Rus tili"}
KONIKMA_NOMLARI = {
    "yozish": "Yozish",
    "gapirish": "Gapirish",
    "oqish": "O'qish",
    "tinglash": "Tinglash",
    "grammatika": "Grammatika",
    "lugat": "Lug'at",
    "umumiy": "Umumiy",
}
KONIKMA_LAKABLARI = {
    "writing": "yozish",
    "speaking": "gapirish",
    "reading": "oqish",
    "listening": "tinglash",
    "grammar": "grammatika",
    "vocabulary": "lugat",
    "general": "umumiy",
}


def konikmani_ajratish(value):
    """Inglizcha yoki o'zbekcha ko'nikma nomini bazadagi qiymatga o'tkazadi."""
    if not isinstance(value, str):
        raise ValueError("Ko'nikma nomini matn ko'rinishida kiriting.")
    key = value.strip().lower()
    key = KONIKMA_LAKABLARI.get(key, key)
    if key not in KONIKMA_NOMLARI:
        raise ValueError("Ko'nikma yozish, gapirish, oqish, tinglash, grammatika yoki lugat bo'lishi kerak.")
    return key


def bahoni_ajratish(value):
    """0 dan 9 gacha IELTS yarim band bahosini o'qiydi."""
    if not isinstance(value, str):
        raise ValueError("IELTS bahosini 0 dan 9 gacha yarim bandda kiriting.")
    raw = value.strip().replace(",", ".")
    try:
        score = float(raw)
    except ValueError as xato:
        raise ValueError("IELTS bahosini 0 dan 9 gacha yarim bandda kiriting.") from xato
    if not 0 <= score <= 9 or not (score * 2).is_integer():
        raise ValueError("IELTS bahosi 0 dan 9 gacha, 0,5 qadam bilan bo'lishi kerak.")
    return score


def lugat_kartalarini_ajratish(value):
    """So'z=ma'no juftlaridan beshta noyob karta qatorini tayyorlaydi."""
    if not isinstance(value, str):
        raise ValueError("Kartalarni so'z=ma'no juftlari ko'rinishida kiriting.")
    raw_cards = value.split(";")
    if len(raw_cards) != 5:
        raise ValueError("Bitta maqola uchun aynan beshta so'z=ma'no juftini kiriting.")
    cards = []
    seen = set()
    for raw_card in raw_cards:
        if "=" not in raw_card:
            raise ValueError("Har bir karta so'z=ma'no shaklida bo'lishi kerak.")
        word, meaning = (part.strip() for part in raw_card.split("=", 1))
        if not word or not meaning:
            raise ValueError("Kartada so'z yoki ma'no bo'sh qolmasligi kerak.")
        key = " ".join(word.split()).casefold()
        if key in seen:
            raise ValueError("Beshta karta so'zi takrorlanmasligi kerak.")
        seen.add(key)
        cards.append({"word": word, "meaning": meaning})
    return cards


def _sana(value):
    try:
        return date.fromisoformat(value).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return "sana noma'lum"


def _son(value):
    if value is None:
        return "kiritilmagan"
    return str(value).replace(".", ",")


def _qisqa(value, limit=80):
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def til_hisobotini_formatlash(language, entries, cards, today=None):
    """Faqat so'ralgan tilning mashqlari va kartalarini ko'rsatadi."""
    if language not in TIL_NOMLARI:
        raise ValueError("Til kodi en, de yoki ru bo'lishi kerak.")
    if today is None:
        today = datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    lines = [f"Til hisoboti: {TIL_NOMLARI[language]} ({language})"]
    practices = [row for row in entries if row["activity_type"] == "practice"]
    ai_scores = [row for row in entries if row["activity_type"] == "ielts_ai_practice"]
    official_scores = [row for row in entries if row["activity_type"] == "ielts_official_result"]

    lines.append("\nMashg'ulot qaydlari:")
    if practices:
        for row in practices[:4]:
            skill = KONIKMA_NOMLARI.get(row["skill"], row["skill"])
            detail = f" — {_qisqa(row['details'])}" if row.get("details") else ""
            lines.append(
                f"#{row['id']} | {_sana(row['practice_date'])} | {skill} | "
                f"{row['duration_minutes']} daqiqa{detail}"
            )
    else:
        lines.append("Hozircha mashg'ulot qaydi yo'q.")

    if language == "en":
        lines.append("\nIELTS AI mashq baholari:")
        if ai_scores:
            for row in ai_scores[:4]:
                skill = KONIKMA_NOMLARI.get(row["skill"], row["skill"])
                lines.append(
                    f"#{row['id']} | {_sana(row['practice_date'])} | {skill} | "
                    f"AI bahosi {_son(row['score'])} | Manba: {_qisqa(row['source_note'])}"
                )
        else:
            lines.append("Hozircha AI mashq bahosi yo'q.")

        lines.append("\nIELTS rasmiy maqsadi: umumiy 7,0 yoki undan yuqori.")
        lines.append("\nIELTS rasmiy natijalari:")
        if official_scores:
            newest_official = official_scores[0]
            target_status = "maqsadga yetdi" if newest_official["score"] >= 7 else "maqsadga hali yetmadi"
            lines.append(f"So'nggi rasmiy umumiy natija: {target_status}.")
            for row in official_scores[:4]:
                lines.append(
                    f"#{row['id']} | {_sana(row['practice_date'])} | Umumiy {_son(row['score'])} | "
                    f"Tinglash {_son(row['listening_score'])}, o'qish {_son(row['reading_score'])}, "
                    f"yozish {_son(row['writing_score'])}, gapirish {_son(row['speaking_score'])} | "
                    f"Manba: {_qisqa(row['source_note'])}"
                )
        else:
            lines.append("Hozircha rasmiy IELTS natijasi yo'q.")

    due_cards = [card for card in cards if card["next_review_date"] <= today]
    lines.append(f"\nLug'at kartalari: {len(cards)} ta; takrorlash sanasi kelgan: {len(due_cards)} ta.")
    for card in cards[:8]:
        lines.append(
            f"#{card['id']} | {_qisqa(card['word'], 40)} — {_qisqa(card['meaning'], 60)} | "
            f"Manba: {_qisqa(card['source_title'], 40)} | Takrorlash: {card['next_review_date']}"
        )
    return "\n".join(lines)
