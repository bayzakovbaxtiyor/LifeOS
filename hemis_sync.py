"""HEMIS uchun tasdiqlanmagan namunaviy JSON eksportini tekshiradi va import qiladi."""

import argparse
from datetime import date
import hashlib
import json
import logging
import re
import unicodedata
from pathlib import Path

import database

logger = logging.getLogger("lifeos.hemis_sync")
FORMAT_NOMI = "lifeos-hemis-json"
FORMAT_VERSIYASI = 1
BAKS_ENG_KATTA = 2 * 1024 * 1024
ENG_KO_P_YOZUV = 500
_MANBA_KALITI = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_IDENTITY_MAYDONI = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
_VAQT_SHAKLI = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


class HemisImportError(ValueError):
    """Import fayli xavfsiz ishlov berish qoidalariga mos kelmaganda qaytariladi."""


def _takroriy_json_kalitlari(pairs):
    qiymatlar = {}
    for kalit, qiymat in pairs:
        if kalit in qiymatlar:
            raise HemisImportError("JSON faylida takroriy maydon nomi topildi.")
        qiymatlar[kalit] = qiymat
    return qiymatlar


def _json_sonini_rad_etish(_):
    raise HemisImportError("JSON faylida ruxsat etilmagan son qiymati bor.")


def _matn(qiymat, nom, majburiy=True, eng_kop=300):
    if qiymat is None and not majburiy:
        return None
    if not isinstance(qiymat, str):
        raise HemisImportError(f"{nom} matn shaklida bo'lishi kerak.")
    qiymat = qiymat.strip()
    if majburiy and not qiymat:
        raise HemisImportError(f"{nom} bo'sh bo'lmasligi kerak.")
    if any(unicodedata.category(harf) == "Cc" for harf in qiymat):
        raise HemisImportError(f"{nom} boshqaruv belgilarini o'z ichiga olmasin.")
    if len(qiymat) > eng_kop:
        raise HemisImportError(f"{nom} {eng_kop} belgidan oshmasin.")
    return qiymat or None


def _sana(qiymat, nom, ixtiyoriy=False):
    if qiymat is None and ixtiyoriy:
        return None
    qiymat = _matn(qiymat, nom, eng_kop=10)
    try:
        tekshirilgan = date.fromisoformat(qiymat)
    except ValueError as xato:
        raise HemisImportError(f"{nom} haqiqiy YYYY-MM-DD sana bo'lishi kerak.") from xato
    if tekshirilgan.isoformat() != qiymat:
        raise HemisImportError(f"{nom} YYYY-MM-DD shaklida bo'lishi kerak.")
    return qiymat


def _vaqt(qiymat, nom, ixtiyoriy=False):
    if qiymat is None and ixtiyoriy:
        return None
    qiymat = _matn(qiymat, nom, eng_kop=5)
    if not _VAQT_SHAKLI.fullmatch(qiymat):
        raise HemisImportError(f"{nom} HH:MM shaklida bo'lishi kerak.")
    return qiymat


def _manba_yozuv_kaliti(yozuv, turi, raqam):
    tashqi_id = yozuv.get("external_id")
    if tashqi_id is not None and str(tashqi_id).strip():
        if isinstance(tashqi_id, bool) or not isinstance(tashqi_id, (str, int)):
            raise HemisImportError(f"{turi} {raqam}-yozuv external_id maydoni yaroqsiz.")
        tashqi_id = _matn(
            unicodedata.normalize("NFKC", str(tashqi_id)),
            f"{turi} {raqam}-yozuv external_id",
            eng_kop=255,
        )
        return "id:" + tashqi_id

    identity = yozuv.get("identity")
    if not isinstance(identity, dict) or not identity:
        raise HemisImportError(
            f"{turi} {raqam}-yozuv mosligi noaniq: external_id yoki o'zgarmaydigan identity maydonlari yo'q."
        )
    if len(identity) > 10:
        raise HemisImportError(f"{turi} {raqam}-yozuv identity maydonlari 10 tadan oshmasin.")
    normallashgan = {}
    for nom, qiymat in identity.items():
        if not isinstance(nom, str) or not _IDENTITY_MAYDONI.fullmatch(nom):
            raise HemisImportError(f"{turi} {raqam}-yozuv identity maydon nomi yaroqsiz.")
        if isinstance(qiymat, bool) or not isinstance(qiymat, (str, int)):
            raise HemisImportError(f"{turi} {raqam}-yozuv identity qiymati matn yoki butun son bo'lsin.")
        kalit_nomi = unicodedata.normalize("NFKC", nom.strip()).casefold()
        kalit_qiymati = unicodedata.normalize("NFKC", str(qiymat).strip()).casefold()
        if (
            not kalit_nomi
            or not kalit_qiymati
            or any(unicodedata.category(harf) == "Cc" for harf in kalit_qiymati)
        ):
            raise HemisImportError(f"{turi} {raqam}-yozuv identity bo'sh qiymatga ega.")
        normallashgan[kalit_nomi] = kalit_qiymati
    if len(normallashgan) != len(identity):
        raise HemisImportError(f"{turi} {raqam}-yozuv identity maydonlari takrorlangan.")
    asos = json.dumps(normallashgan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "fp:" + hashlib.sha256(asos.encode("utf-8")).hexdigest()


def _yozuv_maydonlarini_tekshirish(yozuv, majburiy, ixtiyoriy, turi, raqam):
    if not isinstance(yozuv, dict):
        raise HemisImportError(f"{turi} {raqam}-yozuv JSON obyekt bo'lishi kerak.")
    noma_lum = set(yozuv) - majburiy - ixtiyoriy
    if noma_lum:
        raise HemisImportError(f"{turi} {raqam}-yozuvda tanilmagan maydon bor.")
    yetishmaydi = majburiy - set(yozuv)
    if yetishmaydi:
        raise HemisImportError(
            f"{turi} {raqam}-yozuvda majburiy maydon yetishmaydi: {', '.join(sorted(yetishmaydi))}."
        )


def _yozuvlar_royxati(qiymat, turi):
    if not isinstance(qiymat, list):
        raise HemisImportError(f"{turi} ro'yxat shaklida bo'lishi kerak.")
    if len(qiymat) > ENG_KO_P_YOZUV:
        raise HemisImportError(f"{turi} {ENG_KO_P_YOZUV} ta yozuvdan oshmasin.")
    return qiymat


def _darslarni_tekshirish(darslar):
    majburiy = {"weekday", "start_time", "end_time", "subject", "lesson_type", "valid_from"}
    ixtiyoriy = {"external_id", "identity", "room", "valid_until"}
    tayyor = []
    kalitlar = {}
    for raqam, yozuv in enumerate(darslar, start=1):
        _yozuv_maydonlarini_tekshirish(yozuv, majburiy, ixtiyoriy, "Jadval", raqam)
        kun = yozuv["weekday"]
        if isinstance(kun, bool) or not isinstance(kun, int) or not 1 <= kun <= 7:
            raise HemisImportError(f"Jadval {raqam}-yozuv hafta kuni 1 dan 7 gacha butun son bo'lsin.")
        boshlanish = _vaqt(yozuv["start_time"], f"Jadval {raqam}-yozuv boshlanish vaqti")
        tugash = _vaqt(yozuv["end_time"], f"Jadval {raqam}-yozuv tugash vaqti")
        if boshlanish >= tugash:
            raise HemisImportError(f"Jadval {raqam}-yozuv tugash vaqti keyin kelishi kerak.")
        amal_boshi = _sana(yozuv["valid_from"], f"Jadval {raqam}-yozuv amal boshlanish sanasi")
        amal_oxiri = _sana(
            yozuv.get("valid_until"), f"Jadval {raqam}-yozuv amal tugash sanasi",
            ixtiyoriy=True,
        )
        if amal_oxiri and amal_boshi > amal_oxiri:
            raise HemisImportError(f"Jadval {raqam}-yozuv amal qilish sanalari mos emas.")
        kalit = _manba_yozuv_kaliti(yozuv, "Jadval", raqam)
        if kalit in kalitlar:
            raise HemisImportError(
                f"Jadval {raqam}-yozuv mosligi noaniq: kalit {kalitlar[kalit]}-yozuv bilan takrorlangan."
            )
        kalitlar[kalit] = raqam
        tayyor.append(
            {
                "source_record_key": kalit,
                "weekday": kun,
                "start_time": boshlanish,
                "end_time": tugash,
                "subject": _matn(yozuv["subject"], f"Jadval {raqam}-yozuv fani"),
                "lesson_type": _matn(yozuv["lesson_type"], f"Jadval {raqam}-yozuv turi"),
                "room": _matn(yozuv.get("room"), f"Jadval {raqam}-yozuv xonasi", majburiy=False),
                "valid_from": amal_boshi,
                "valid_until": amal_oxiri,
            }
        )
    return tayyor


def _muddatlarni_tekshirish(muddatlar):
    majburiy = {"subject", "title", "due_date"}
    ixtiyoriy = {"external_id", "identity", "due_time"}
    tayyor = []
    kalitlar = {}
    for raqam, yozuv in enumerate(muddatlar, start=1):
        _yozuv_maydonlarini_tekshirish(yozuv, majburiy, ixtiyoriy, "Topshiriq", raqam)
        kalit = _manba_yozuv_kaliti(yozuv, "Topshiriq", raqam)
        if kalit in kalitlar:
            raise HemisImportError(
                f"Topshiriq {raqam}-yozuv mosligi noaniq: kalit {kalitlar[kalit]}-yozuv bilan takrorlangan."
            )
        kalitlar[kalit] = raqam
        tayyor.append(
            {
                "source_record_key": kalit,
                "subject": _matn(yozuv["subject"], f"Topshiriq {raqam}-yozuv fani"),
                "title": _matn(yozuv["title"], f"Topshiriq {raqam}-yozuv nomi"),
                "due_date": _sana(yozuv["due_date"], f"Topshiriq {raqam}-yozuv muddati"),
                "due_time": _vaqt(
                    yozuv.get("due_time"), f"Topshiriq {raqam}-yozuv vaqti",
                    ixtiyoriy=True,
                ),
            }
        )
    return tayyor


def parse_payload(data):
    """Baytlarni bazaga hali yozmasdan to'liq tekshirilgan yozuvlarga aylantiradi."""
    if not isinstance(data, (bytes, bytearray)):
        raise HemisImportError("Import ma'lumoti bayt ko'rinishida bo'lishi kerak.")
    if len(data) > BAKS_ENG_KATTA:
        raise HemisImportError("Import fayli 2 MB dan katta bo'lmasin.")
    try:
        matn = bytes(data).decode("utf-8-sig")
        hujjat = json.loads(
            matn,
            object_pairs_hook=_takroriy_json_kalitlari,
            parse_constant=_json_sonini_rad_etish,
        )
    except UnicodeDecodeError as xato:
        raise HemisImportError("Fayl UTF-8 kodlashida bo'lishi kerak.") from xato
    except json.JSONDecodeError as xato:
        raise HemisImportError(f"JSON sintaksisi yaroqsiz; qator {xato.lineno}, ustun {xato.colno}.") from xato
    except RecursionError as xato:
        raise HemisImportError("JSON faylining ichki tuzilmasi haddan tashqari murakkab.") from xato
    if not isinstance(hujjat, dict):
        raise HemisImportError("Faylning eng yuqori qatlami JSON obyekt bo'lishi kerak.")

    majburiy = {"format", "version", "source", "schedule", "deadlines"}
    noma_lum = set(hujjat) - majburiy
    yetishmaydi = majburiy - set(hujjat)
    if noma_lum:
        raise HemisImportError("Faylda tanilmagan yuqori qatlam maydoni bor.")
    if yetishmaydi:
        raise HemisImportError("Faylda majburiy yuqori qatlam maydoni yetishmaydi.")
    if hujjat["format"] != FORMAT_NOMI or hujjat["version"] != FORMAT_VERSIYASI:
        raise HemisImportError("Fayl LifeOS HEMIS JSON formati 1-versiyasiga mos emas.")
    manba = hujjat["source"]
    if not isinstance(manba, dict) or set(manba) != {"key", "name"}:
        raise HemisImportError("Manba qismida faqat key va name maydonlari bo'lishi kerak.")
    source_key = _matn(manba["key"], "Manba kaliti", eng_kop=64)
    if not _MANBA_KALITI.fullmatch(source_key):
        raise HemisImportError("Manba kaliti lotin kichik harf, son, nuqta, chiziqcha yoki pastki chiziqdan tuzilsin.")
    source_name = _matn(manba["name"], "Manba nomi", eng_kop=120)
    darslar = _yozuvlar_royxati(hujjat["schedule"], "Jadval")
    muddatlar = _yozuvlar_royxati(hujjat["deadlines"], "Topshiriqlar")
    return {
        "source_key": source_key,
        "source_name": source_name,
        "source_format": f"{FORMAT_NOMI}/v{FORMAT_VERSIYASI}",
        "schedule": _darslarni_tekshirish(darslar),
        "deadlines": _muddatlarni_tekshirish(muddatlar),
        "live_check_status": "not_tested",
    }


def import_payload(data, db_path=database.DB_PATH):
    """Fayl baytlarini avval tekshiradi, keyin bazaga atomar tarzda kiritadi."""
    tekshirilgan = parse_payload(data)
    natija = database.import_academic_records(
        source_key=tekshirilgan["source_key"],
        source_name=tekshirilgan["source_name"],
        source_format=tekshirilgan["source_format"],
        schedule=tekshirilgan["schedule"],
        deadlines=tekshirilgan["deadlines"],
        db_path=db_path,
    )
    natija["live_check_status"] = "not_tested"
    return natija


def import_file(path, db_path=database.DB_PATH):
    """Mahalliy eksport faylini o'lchami cheklangan holda xotiraga o'qiydi."""
    try:
        with Path(path).open("rb") as fayl:
            data = fayl.read(BAKS_ENG_KATTA + 1)
    except OSError as xato:
        logger.warning("Import fayli o'qilmadi: xato_turi=%s", type(xato).__name__)
        raise HemisImportError("Import faylini o'qib bo'lmadi. Fayl manzilini tekshiring.") from xato
    return import_payload(data, db_path=db_path)


def natijani_formatlash(natija):
    """Import natijasi va jonli tekshiruv holatini aniq ajratib ko'rsatadi."""
    return (
        "HEMIS JSON fayli importi yakunlandi.\n"
        f"Jadval: qo'shildi {natija['schedule_added']}, "
        f"yangilandi {natija['schedule_updated']}, "
        f"o'zgarmadi {natija['schedule_unchanged']}.\n"
        f"Topshiriqlar: qo'shildi {natija['deadlines_added']}, "
        f"yangilandi {natija['deadlines_updated']}, "
        f"o'zgarmadi {natija['deadlines_unchanged']}.\n"
        "Jonli HEMIS tekshiruvi: o'tkazilmagan."
    )


def main():
    parser = argparse.ArgumentParser(
        description="LifeOS uchun HEMIS JSON namuna yoki eksport faylini import qiladi."
    )
    parser.add_argument("--file", required=True, help="LifeOS HEMIS JSON fayli yo'li")
    parser.add_argument(
        "--database",
        default=database.DB_PATH,
        help="SQLite fayli yo'li; odatiy holatda asosiy LifeOS bazasi",
    )
    args = parser.parse_args()
    try:
        natija = import_file(args.file, db_path=args.database)
    except (HemisImportError, database.DatabaseError) as xato:
        print(f"Import bajarilmadi: {xato}")
        raise SystemExit(1) from None
    print(natijani_formatlash(natija))


if __name__ == "__main__":
    main()
