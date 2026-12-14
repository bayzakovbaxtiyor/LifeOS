"""Logistika modullari va YHQ sinovi uchun Telegram matnlarini tayyorlaydi."""

import json


KURS_NOMI = "Trucking courses"
YHQ_MANBA_URLI = "https://lex.uz/uz/docs/-5953883"


def logistika_hisobotini_formatlash(modules, progress):
    lines = [f"Logistika kursi: {KURS_NOMI} (SRC-13)"]
    lines.append(f"Bajarilgan modullar: {progress['done']}/{progress['total']}.")
    if not modules:
        lines.append(
            "Hozircha modul yo'q. Ikki modulni /logistics_add buyrug'i bilan kiriting."
        )
        return "\n".join(lines)

    lines.append("")
    for module in modules:
        status = "bajarildi" if module["status"] == "done" else "ochiq"
        lines.append(
            f"#{module['id']} | {module['module_name']} | tugash sanasi: "
            f"{module['target_end_date']} | holat: {status}"
        )
        lines.append(f"Manba: {module['source_note']}")
        cards = module.get("vocab_cards", [])
        if cards:
            terms = "; ".join(
                f"{card['word']} — {card['meaning']} ({card['language']}, #{card['id']})"
                for card in cards
            )
            lines.append(f"Bog'langan terminlar: {terms}")
        else:
            lines.append("Bog'langan inglizcha yoki nemischa termin kartasi yo'q.")
    lines.extend(
        [
            "",
            "/logistics_done ID — modulni tugallash",
            "/logistics_terms ID | en/de | karta_ID,karta_ID — lug'at kartalarini bog'lash",
        ]
    )
    return "\n".join(lines)


def yhq_savolini_formatlash(question, position, total):
    try:
        choices = json.loads(question["choices_json"])
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError("Savol javob variantlarini o'qib bo'lmadi.") from error
    if set(choices) != {"A", "B", "C"}:
        raise ValueError("Savolda A, B va C javob variantlari bo'lishi kerak.")
    lines = [
        f"YHQ sinovi | {position}/{total}",
        "",
        question["question_text"],
        "",
        *(f"{key}) {choices[key]}" for key in ("A", "B", "C")),
    ]
    return "\n".join(lines), choices


def yhq_javobini_formatlash(answer, already_answered=False):
    try:
        choices = json.loads(answer["choices_json"])
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError("Savol javob variantlarini o'qib bo'lmadi.") from error
    correct_choice = answer["correct_choice"]
    if answer.get("is_correct"):
        status = "To'g'ri javob."
    else:
        status = "Xato javob."
    if already_answered:
        status = "Bu savolga javob avval qayd etilgan. " + status
    return (
        f"{status}\n"
        f"To'g'ri javob: {correct_choice}) {choices[correct_choice]}\n"
        f"Izoh: {answer['explanation']}\n"
        f"Qoida manbasi: {answer['source_title']}, {answer['rule_reference']}.\n"
        f"Tekshirilgan sana: {answer['verified_on']}\n"
        f"Manba: {answer['source_url']}"
    )


def yhq_natijasini_formatlash(attempt):
    return (
        f"YHQ sinovi yakunlandi. Natija: {attempt['correct_count']}/"
        f"{attempt['question_count']} ta to'g'ri javob."
    )
