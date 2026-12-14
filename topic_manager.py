"""Vazifalar va Telegram forum topiklari o'rtasidagi bog'lanishlarni boshqaradi."""

import logging
import threading

import database


logger = logging.getLogger("lifeos.topic_manager")
_QULFLAR_HIMOYASI = threading.Lock()
_VAZIFA_QULFLARI = {}


class TaskTopicError(Exception):
    """Vazifa topigini boshqarishda foydalanuvchiga ko'rsatiladigan xavfsiz xato."""


def _vazifa_qulfini_olish(task_id):
    with _QULFLAR_HIMOYASI:
        return _VAZIFA_QULFLARI.setdefault(task_id, threading.Lock())


def _topik_havolasini_yasash(chat_id, thread_id):
    chat_matni = str(chat_id)
    if chat_matni.startswith("-100") and chat_matni[4:].isdigit():
        return f"https://t.me/c/{chat_matni[4:]}/{thread_id}/{thread_id}"
    return None


def _topik_nomini_yasash(task_id, title):
    boshlanish = f"#{task_id} "
    qolgan_bayt = 120 - len(boshlanish.encode("utf-8"))
    qism = []
    for belgi in title:
        bayt_soni = len(belgi.encode("utf-8"))
        if bayt_soni > qolgan_bayt:
            break
        qism.append(belgi)
        qolgan_bayt -= bayt_soni
    return boshlanish + ("".join(qism) or "Vazifa")


def _yaratilgan_topikni_yopishga_urinish(bot, chat_id, thread_id):
    if thread_id is None:
        return
    try:
        bot.close_forum_topic(chat_id=chat_id, message_thread_id=thread_id)
    except Exception as error:
        logger.warning("Bog'lanmagan yangi topikni yopib bo'lmadi: xato_turi=%s", type(error).__name__)


def get_or_create_task_topic(bot, task_id, chat_id, created_by, db_path=database.DB_PATH):
    """Vazifa topigini qaytaradi yoki bittasini yaratib bazaga bog'laydi."""
    with _vazifa_qulfini_olish(task_id):
        try:
            task = database.get_task(task_id, db_path=db_path)
            if task is None:
                raise TaskTopicError("Bunday ID li vazifa topilmadi. Avval /tasks ni ko'ring.")
            saved = database.get_task_telegram_topic(task_id, db_path=db_path)
        except (database.DatabaseError, ValueError) as error:
            if isinstance(error, database.DatabaseError):
                logger.warning("Vazifa topigini o'qib bo'lmadi: xato_turi=%s", type(error).__name__)
                raise TaskTopicError("Vazifa yoki topik ma'lumotini hozir o'qib bo'lmadi.") from None
            raise

        if saved is not None:
            return {"topic": saved, "created": False}

        title = _topik_nomini_yasash(task_id, task["title"])
        thread_id = None
        try:
            telegram_topic = bot.create_forum_topic(chat_id=chat_id, name=title)
            thread_id = getattr(telegram_topic, "message_thread_id", None)
            if isinstance(thread_id, bool) or not isinstance(thread_id, int) or thread_id < 1:
                raise TaskTopicError("Telegram yangi topik ID raqamini qaytarmadi.")
            link = _topik_havolasini_yasash(chat_id, thread_id)
            bound = database.bind_task_telegram_topic(
                task_id=task_id,
                chat_id=chat_id,
                thread_id=thread_id,
                subject=title,
                created_by=created_by,
                topic_link=link,
                db_path=db_path,
            )
            if bound is None:
                _yaratilgan_topikni_yopishga_urinish(bot, chat_id, thread_id)
                raise TaskTopicError("Vazifa topilmadi; yaratilgan topikni bog'lab bo'lmadi.")
            if bound["thread_id"] != thread_id:
                _yaratilgan_topikni_yopishga_urinish(bot, chat_id, thread_id)
                return {"topic": bound, "created": False}
            return {"topic": bound, "created": True}
        except TaskTopicError:
            raise
        except database.DatabaseError as error:
            _yaratilgan_topikni_yopishga_urinish(bot, chat_id, thread_id)
            logger.warning("Vazifa topigini bazaga bog'lab bo'lmadi: xato_turi=%s", type(error).__name__)
            raise TaskTopicError("Topik yaratildi, ammo uning bog'lanishini bazaga saqlab bo'lmadi.") from None
        except Exception as error:
            _yaratilgan_topikni_yopishga_urinish(bot, chat_id, thread_id)
            logger.warning("Forum topigini yaratib bo'lmadi: xato_turi=%s", type(error).__name__)
            raise TaskTopicError(
                "Forum topigini yaratib bo'lmadi. Botning topik boshqarish huquqini tekshiring."
            ) from None


def close_task_topic(bot, task_id, db_path=database.DB_PATH):
    """Faol vazifa topigini Telegram'da yopib, bazada tarixini arxivlaydi."""
    with _vazifa_qulfini_olish(task_id):
        try:
            topic = database.get_task_telegram_topic(task_id, db_path=db_path)
        except (database.DatabaseError, ValueError) as error:
            if isinstance(error, database.DatabaseError):
                logger.warning("Vazifa topigini o'qib bo'lmadi: xato_turi=%s", type(error).__name__)
                raise TaskTopicError("Topik ma'lumotini hozir o'qib bo'lmadi.") from None
            raise
        if topic is None:
            raise TaskTopicError("Bu vazifaga bog'langan topik topilmadi.")
        if topic["status"] == "closed":
            return topic
        if topic["status"] != "active":
            raise TaskTopicError("Bu topik faol emas, shuning uchun uni yopib bo'lmaydi.")

        try:
            bot.close_forum_topic(
                chat_id=topic["chat_id"],
                message_thread_id=topic["thread_id"],
            )
        except Exception as error:
            tavsif = str(getattr(error, "description", "")).casefold()
            if "topic_closed" not in tavsif and "topic is closed" not in tavsif:
                logger.warning("Telegram topigini yopib bo'lmadi: xato_turi=%s", type(error).__name__)
                raise TaskTopicError(
                    "Telegram topigini yopib bo'lmadi. Botning topik boshqarish huquqini tekshiring."
                ) from None

        try:
            archived = database.archive_task_telegram_topic(task_id, db_path=db_path)
        except database.DatabaseError as error:
            logger.warning("Yopilgan topik arxivini yozib bo'lmadi: xato_turi=%s", type(error).__name__)
            raise TaskTopicError(
                "Topik Telegram'da yopildi, ammo arxiv holatini bazaga yozib bo'lmadi. Qayta urinib ko'ring."
            ) from None
        if archived is None:
            raise TaskTopicError("Topik holati o'zgarmadi. Qayta urinib ko'ring.")
        return archived
