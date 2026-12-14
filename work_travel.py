"""Germaniya Work and Travel 2027 bosqichlarini foydalanuvchiga ko'rsatadi."""


PROGRAM_NAME = "Germaniya Work and Travel"
PROGRAM_YEAR = 2027
COUNTRY_CODE = "DE"

STAGE_NAMES = {
    "eligibility_check": "Imkoniyatni tekshirish",
    "employer_response": "Ish beruvchidan javob",
    "documents": "Hujjatlar",
}


def keyingi_bosqichni_formatlash(milestone):
    if milestone is None:
        return (
            "Germaniya Work and Travel 2027 uchun ochiq bosqich topilmadi.\n"
            "Bosqich qo'shish: /wat_add bosqich | talab | rasmiy manba nomi/- | "
            "HTTPS havola/- | tekshiruv sanasi/- | muddat/- | keyingi amal | "
            "Visalab izohi/- | Visalab havolasi/-"
        )

    verification_names = {
        "needs_check": "Tekshirish kerak",
        "owner_checked": "Egasi manbani tekshirgan",
    }
    lines = [
        "Germaniya Work and Travel 2027",
        f"Ochiq band: #{milestone['id']}",
        f"Bosqich: {STAGE_NAMES[milestone['stage']]}",
        f"Talab: {milestone['requirement']}",
        f"Holat: {verification_names[milestone['verification_status']]}",
    ]
    if milestone["official_source_url"]:
        lines.append(
            "Rasmiy manba nomi: "
            f"{milestone['official_source_title']}\nRasmiy havola: {milestone['official_source_url']}"
        )
    else:
        lines.append("Rasmiy manba: hali kiritilmagan")
    lines.append(
        "Manba tekshirilgan sana: "
        f"{milestone['source_checked_on'] or 'kiritilmagan'}"
    )
    lines.append(f"Muddat: {milestone['deadline'] or 'belgilanmagan'}")
    lines.append(f"Keyingi amal: {milestone['next_action']}")
    if milestone["visalab_note"]:
        lines.append(f"Visalab qo'shimcha izohi, rasmiy talab emas: {milestone['visalab_note']}")
    if milestone["visalab_source_url"]:
        lines.append(f"Visalab qo'shimcha manbasi: {milestone['visalab_source_url']}")
    lines.append(
        f"Manbani tekshirish: /wat_tekshir {milestone['id']} | nomi | HTTPS havola | YYYY-MM-DD"
    )
    lines.append(f"Tekshirilgan bosqichni yopish: /wat_yop {milestone['id']}")
    lines.append(f"Ish beruvchiga xat qoralamasi: /wat_xat {milestone['id']}")
    lines.append("Bot xatni yubormaydi; ko'rib chiqib o'zingiz yuborasiz.")
    return "\n".join(lines)


def bosqichni_baholashdan_keyingi_javob(yopilgan, keyingi):
    yopildi = (
        f"#{yopilgan['id']} bosqichi yopildi.\n\n"
        if yopilgan is not None else ""
    )
    return yopildi + keyingi_bosqichni_formatlash(keyingi)
