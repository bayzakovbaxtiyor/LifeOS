import pytest

import database


@pytest.fixture
def sinov_bazasi(tmp_path):
    """Har bir sinov uchun alohida, vaqtinchalik SQLite bazasini tayyorlaydi."""
    db_path = tmp_path / "lifeos_test.db"
    database.initialize_database(db_path)
    return db_path
