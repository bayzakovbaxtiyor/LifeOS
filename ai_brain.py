"""Tasdiqlangan bilim tugunlari, aloqalar va matnli qidiruv xizmatlari."""

import database


def save_approved_knowledge(
    name, description, subject, source, db_path=database.DB_PATH
):
    """Foydalanuvchi tasdiqlagan tushunchani bilimlar grafigiga yozadi."""
    return database.add_knowledge_node(
        name=name,
        description=description,
        subject=subject,
        source=source,
        db_path=db_path,
    )


def save_media_summary(name, description, subject, source, db_path=database.DB_PATH):
    """Tasdiqlangan media konspektini manba bo'yicha takrorlamasdan saqlaydi."""
    return database.add_knowledge_node_idempotent(
        name=name,
        description=description,
        subject=subject,
        source=source,
        db_path=db_path,
    )


def link_concepts(
    source_node_id, target_node_id, relation="aloqa", db_path=database.DB_PATH
):
    """Ikki bilim tugunini nomlangan aloqa bilan bog'laydi."""
    return database.add_knowledge_edge(
        source_node_id=source_node_id,
        target_node_id=target_node_id,
        relation=relation,
        db_path=db_path,
    )


def edit_knowledge(
    node_id, name=None, description=None, subject=None, source=None,
    db_path=database.DB_PATH,
):
    """Bilim tugunining berilgan maydonlarini tahrirlaydi."""
    maydonlar = {
        nom: qiymat
        for nom, qiymat in {
            "name": name,
            "description": description,
            "subject": subject,
            "source": source,
        }.items()
        if qiymat is not None
    }
    return database.update_knowledge_node(node_id, db_path=db_path, **maydonlar)


def delete_knowledge(node_id, db_path=database.DB_PATH):
    """Bilim tugunini, unga tegishli aloqalarni va qidiruv indeksini o'chiradi."""
    return database.delete_knowledge_node(node_id, db_path=db_path)


def search_knowledge(query, limit=10, db_path=database.DB_PATH):
    """FTS5 natijalarini manbasi va bog'langan tushunchalari bilan qaytaradi."""
    natijalar = database.search_knowledge_nodes(query, limit=limit, db_path=db_path)
    for tugun in natijalar:
        tugun["related_nodes"] = database.get_related_knowledge_nodes(
            tugun["id"], db_path=db_path
        )
        tugun["course_sources"] = database.get_course_material_sources(
            tugun["id"], db_path=db_path
        )
    return natijalar


def due_for_recall(limit=3, today=None, db_path=database.DB_PATH):
    """Bugun takrorlanadigan mavzularni belgilangan tartibda qaytaradi."""
    return database.get_due_knowledge_nodes(
        limit=limit, today=today, db_path=db_path
    )


def record_recall_result(
    review_id, node_id, answered_correctly, today=None, db_path=database.DB_PATH
):
    """Eganing javob bahosini takrorlash jadvali bilan idempotent saqlaydi."""
    return database.record_knowledge_review(
        review_id=review_id,
        node_id=node_id,
        answered_correctly=answered_correctly,
        today=today,
        db_path=db_path,
    )
