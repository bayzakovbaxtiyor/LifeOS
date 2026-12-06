"""LifeOS terminal boshqaruvi; vazifalar database.py orqali saqlanadi."""

import os

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

import database


def vazifalarni_yuklash():
    return database.get_tasks()


def vazifa_qoshish(nom, soha="Umumiy"):
    return database.add_task(nom, soha)


def vazifani_bajarildi_deb_belgilash(task_id):
    return database.complete_task(task_id)


def vazifa_holatini_almashtirish(task_id):
    return database.toggle_task_status(task_id)


def vazifani_tahrirlash(task_id, yangi_nom, yangi_soha=None):
    return database.update_task(task_id, title=yangi_nom, domain=yangi_soha)


def vazifani_ochirish(task_id):
    return database.delete_task(task_id)


def _vazifalarni_chiqarish():
    vazifalar = database.get_tasks()
    if not vazifalar:
        print("Vazifalar ro'yxati bo'sh.")
        return
    for vazifa in vazifalar:
        holat = "[x]" if vazifa["status"] == "done" else "[ ]"
        print(f"#{vazifa['id']} {holat} [{vazifa['domain']}] {vazifa['title']}")


def main():
    database.initialize_database()
    while True:
        print("\n=== LIFEOS VAZIFALAR BOSHQARUVI ===")
        print("1. Vazifa qo'shish")
        print("2. Vazifalarni ko'rish")
        print("3. Vazifani bajarildi deb belgilash")
        print("4. Vazifani tahrirlash")
        print("5. Vazifani o'chirish")
        print("0. Chiqish")
        tanlov = input("Tanlovingiz (0-5): ").strip()

        try:
            if tanlov == "1":
                soha = input("Soha (masalan, Kod, Universitet): ").strip() or "Umumiy"
                nom = input("Vazifa nomi: ").strip()
                database.add_task(nom, soha)
                print("Vazifa saqlandi.")
            elif tanlov == "2":
                _vazifalarni_chiqarish()
            elif tanlov == "3":
                raqam = input("Bajarilgan vazifa ID raqami: ").strip()
                vazifa = vazifani_bajarildi_deb_belgilash(int(raqam)) if raqam.isdigit() else None
                print("Vazifa bajarildi deb belgilandi." if vazifa else "Bunday ID li vazifa topilmadi.")
            elif tanlov == "4":
                raqam = input("Tahrirlanadigan vazifa ID raqami: ").strip()
                if not raqam.isdigit():
                    print("Vazifa ID raqamini kiriting.")
                    continue
                yangi_soha = input("Yangi soha (o'zgartirmaslik uchun Enter): ").strip()
                yangi_nom = input("Yangi vazifa nomi: ").strip()
                vazifa = vazifani_tahrirlash(int(raqam), yangi_nom, yangi_soha or None)
                print("Vazifa tahrirlandi." if vazifa else "Vazifa topilmadi yoki nomi bo'sh.")
            elif tanlov == "5":
                raqam = input("O'chiriladigan vazifa ID raqami: ").strip()
                vazifa = vazifani_ochirish(int(raqam)) if raqam.isdigit() else None
                print(f"O'chirildi: {vazifa['title']}" if vazifa else "Bunday ID li vazifa topilmadi.")
            elif tanlov == "0":
                print("Barcha vazifalar ma'lumotlar bazasida saqlandi. Xayr.")
                break
        except (database.DatabaseError, ValueError) as xato:
            print(f"Amal bajarilmadi: {xato}")


if __name__ == "__main__":
    main()
