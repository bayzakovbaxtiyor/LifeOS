"""LifeOS SQLite ulanishlari va barcha vazifa ma'lumotlari amallari."""

import json
import hashlib
import math
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_SOZLANGAN_BAZA_YOLI = os.getenv("LIFEOS_DB_PATH", "").strip()
DB_PATH = (
    os.path.abspath(os.path.join(BASE_DIR, _SOZLANGAN_BAZA_YOLI))
    if _SOZLANGAN_BAZA_YOLI
    else os.path.join(BASE_DIR, "data", "lifeos.db")
)
TEST_DB_PATH = os.path.join(BASE_DIR, "data", "lifeos_test.db")
ULANISH_VAQTI = 5.0
KUTISH_VAQTI_MS = 5000
_UNSET = object()


class DatabaseError(Exception):
    """Ma'lumotlar bazasi amallarining umumiy, tushunarli xatosi."""


class DatabaseLockedError(DatabaseError):
    """Baza boshqa amal bilan band bo'lganda qaytariladi."""


class DatabasePathError(DatabaseError):
    """Baza faylini ochish yoki yozishda manzil xatosi bo'lganda qaytariladi."""


class DatabaseConstraintError(DatabaseError):
    """Ma'lumotlar jadval qoidalariga mos bo'lmaganda qaytariladi."""


class DatabaseOperationError(DatabaseError):
    """SQLite amali kutilmagan xato bilan tugaganda qaytariladi."""


class MigrationConflictError(DatabaseError):
    """Migratsiya manbasi yoki avvalgi natijasi mos kelmaganda qaytariladi."""


class ContentQueueConflictError(DatabaseError):
    """Kontent qoralamasi eskirgan yoki kutilmagan holatda bo'lganda qaytariladi."""


class ScheduleConflictError(DatabaseError):
    """Vaqt bloki dars yoki boshqa band vaqt bilan kesishganda qaytariladi."""


SXEMA_SOZLAMALARI = (
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL CHECK (length(trim(title)) > 0),
        domain TEXT NOT NULL DEFAULT 'Umumiy'
            CHECK (length(trim(domain)) > 0),
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'done')),
        priority INTEGER NOT NULL DEFAULT 2
            CHECK (priority BETWEEN 1 AND 3),
        deadline TEXT
            CHECK (
                deadline IS NULL OR
                deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
            ),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        completed_at TEXT,
        CHECK (
            (status = 'pending' AND completed_at IS NULL) OR
            (status = 'done' AND completed_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_tasks_status_priority
        ON tasks(status, priority, id)
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        note_date TEXT NOT NULL UNIQUE
            CHECK (note_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        content TEXT NOT NULL CHECK (length(trim(content)) > 0),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_date TEXT NOT NULL UNIQUE
            CHECK (plan_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        content TEXT NOT NULL CHECK (length(trim(content)) > 0),
        model TEXT,
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS weekly_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        week_start TEXT NOT NULL
            CHECK (week_start GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        week_end TEXT NOT NULL
            CHECK (week_end GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        answers_json TEXT NOT NULL,
        ai_summary TEXT NOT NULL CHECK (length(trim(ai_summary)) > 0),
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed')),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        CHECK (week_start <= week_end),
        UNIQUE (week_start, week_end)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reminder_settings (
        user_id INTEGER PRIMARY KEY CHECK (user_id > 0),
        enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reminder_log (
        user_id INTEGER NOT NULL CHECK (user_id > 0),
        reminder_date TEXT NOT NULL
            CHECK (reminder_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        status TEXT NOT NULL CHECK (status IN ('sending', 'sent', 'failed')),
        attempted_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        finished_at TEXT,
        error_type TEXT,
        PRIMARY KEY (user_id, reminder_date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS migration_log (
        source_path TEXT PRIMARY KEY,
        source_sha256 TEXT NOT NULL,
        imported_count INTEGER NOT NULL CHECK (imported_count >= 0),
        task_ids_json TEXT NOT NULL,
        migrated_at TEXT NOT NULL
    )
    """,
)


MIGRATSIYA_JADVALI_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
)
"""

AKADEMIK_MIGRATSIYALAR = (
    (
        1,
        "universitet_jadvali_va_muddatlar",
        (
            """
            CREATE TABLE IF NOT EXISTS class_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                lesson_type TEXT NOT NULL CHECK (length(trim(lesson_type)) > 0),
                room TEXT,
                valid_from TEXT NOT NULL
                    CHECK (valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                valid_until TEXT
                    CHECK (valid_until IS NULL OR valid_until GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (length(trim(source)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time),
                CHECK (valid_until IS NULL OR valid_from <= valid_until)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_class_schedule_day_time ON class_schedule(weekday, start_time, id)",
            """
            CREATE TABLE IF NOT EXISTS academic_deadlines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                due_date TEXT NOT NULL
                    CHECK (due_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                due_time TEXT CHECK (
                    due_time IS NULL OR
                    due_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    due_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (length(trim(source)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'pending' AND completed_at IS NULL) OR
                    (status = 'done' AND completed_at IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_academic_deadlines_status_date ON academic_deadlines(status, due_date, due_time, id)",
            """
            CREATE TABLE IF NOT EXISTS exam_prep_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                target_date TEXT CHECK (
                    target_date IS NULL OR target_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                planned_minutes INTEGER NOT NULL DEFAULT 30 CHECK (planned_minutes BETWEEN 1 AND 1440),
                academic_deadline_id INTEGER REFERENCES academic_deadlines(id) ON DELETE SET NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'pending' AND completed_at IS NULL) OR
                    (status = 'done' AND completed_at IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_exam_prep_status_date ON exam_prep_items(status, target_date, id)",
        ),
    ),
    (
        2,
        "hemis_manbali_va_sinxron_holati",
        (
            "ALTER TABLE class_schedule ADD COLUMN source_key TEXT",
            "ALTER TABLE class_schedule ADD COLUMN source_record_key TEXT",
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_class_schedule_source_identity
            ON class_schedule(source_key, source_record_key)
            WHERE source_key IS NOT NULL AND source_record_key IS NOT NULL
            """,
            "ALTER TABLE academic_deadlines ADD COLUMN source_key TEXT",
            "ALTER TABLE academic_deadlines ADD COLUMN source_record_key TEXT",
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_academic_deadline_source_identity
            ON academic_deadlines(source_key, source_record_key)
            WHERE source_key IS NOT NULL AND source_record_key IS NOT NULL
            """,
            """
            CREATE TABLE IF NOT EXISTS academic_sync_state (
                source_key TEXT PRIMARY KEY,
                source_name TEXT NOT NULL CHECK (length(trim(source_name)) > 0),
                source_format TEXT NOT NULL CHECK (length(trim(source_format)) > 0),
                live_check_status TEXT NOT NULL DEFAULT 'not_tested'
                    CHECK (live_check_status IN ('not_tested', 'verified', 'failed')),
                last_success_at TEXT NOT NULL,
                schedule_added INTEGER NOT NULL DEFAULT 0 CHECK (schedule_added >= 0),
                schedule_updated INTEGER NOT NULL DEFAULT 0 CHECK (schedule_updated >= 0),
                schedule_unchanged INTEGER NOT NULL DEFAULT 0 CHECK (schedule_unchanged >= 0),
                deadlines_added INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_added >= 0),
                deadlines_updated INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_updated >= 0),
                deadlines_unchanged INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_unchanged >= 0)
            )
            """,
        ),
    ),
    (
        3,
        "vaqt_bloklari_va_band_vaqtlar",
        (
            """
            CREATE TABLE IF NOT EXISTS busy_intervals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                busy_date TEXT NOT NULL
                    CHECK (busy_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_busy_intervals_date_time ON busy_intervals(busy_date, start_time, end_time)",
            """
            CREATE TABLE IF NOT EXISTS daily_plan_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                daily_plan_id INTEGER NOT NULL REFERENCES daily_plans(id) ON DELETE CASCADE,
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                task_title TEXT NOT NULL CHECK (length(trim(task_title)) > 0),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 1440),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_daily_plan_blocks_plan_time ON daily_plan_blocks(daily_plan_id, start_time, end_time)",
        ),
    ),
    (
        4,
        "imtihon_baholari_va_ai_togaragi_qaydlar",
        (
            """
            CREATE TABLE IF NOT EXISTS exam_prep_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                target_date TEXT,
                planned_minutes INTEGER NOT NULL DEFAULT 30 CHECK (planned_minutes BETWEEN 1 AND 1440),
                academic_deadline_id INTEGER REFERENCES academic_deadlines(id) ON DELETE SET NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT
            )
            """,
            "ALTER TABLE exam_prep_items ADD COLUMN exam_date TEXT CHECK (exam_date IS NULL OR exam_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')",
            "ALTER TABLE exam_prep_items ADD COLUMN mastery_score INTEGER NOT NULL DEFAULT 0 CHECK (mastery_score BETWEEN 0 AND 100)",
            "UPDATE exam_prep_items SET exam_date = target_date WHERE exam_date IS NULL",
            "CREATE INDEX IF NOT EXISTS idx_exam_prep_exam_date ON exam_prep_items(exam_date, status, id)",
            """
            CREATE TABLE IF NOT EXISTS ai_club_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                content TEXT NOT NULL CHECK (length(trim(content)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ai_club_notes_created ON ai_club_notes(created_at, id)",
        ),
    ),
    (
        5,
        "telegram_forum_topiklari",
        (
            """
            CREATE TABLE IF NOT EXISTS telegram_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL CHECK (chat_id < 0),
                thread_id INTEGER NOT NULL CHECK (thread_id > 0),
                subject TEXT NOT NULL CHECK (length(trim(subject)) BETWEEN 1 AND 120),
                topic_type TEXT NOT NULL DEFAULT 'subject'
                    CHECK (topic_type IN ('subject', 'project', 'general')),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'inactive')),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (chat_id, thread_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_telegram_topics_chat_status ON telegram_topics(chat_id, status, subject)",
        ),
    ),
    (
        6,
        "vazifa_topiklari_va_arxiv",
        (
            "ALTER TABLE telegram_topics RENAME TO telegram_topics_v5",
            "DROP INDEX IF EXISTS idx_telegram_topics_chat_status",
            """
            CREATE TABLE telegram_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL CHECK (chat_id < 0),
                thread_id INTEGER NOT NULL CHECK (thread_id > 0),
                task_id INTEGER UNIQUE CHECK (task_id IS NULL OR task_id > 0),
                subject TEXT NOT NULL CHECK (length(trim(subject)) BETWEEN 1 AND 120),
                topic_type TEXT NOT NULL DEFAULT 'subject'
                    CHECK (topic_type IN ('subject', 'project', 'general', 'task')),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'inactive', 'closed')),
                topic_link TEXT,
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                closed_at TEXT,
                UNIQUE (chat_id, thread_id)
            )
            """,
            """
            INSERT INTO telegram_topics (
                id, chat_id, thread_id, subject, topic_type, status,
                created_by, created_at, updated_at
            )
            SELECT id, chat_id, thread_id, subject, topic_type, status,
                   created_by, created_at, updated_at
            FROM telegram_topics_v5
            """,
            "DROP TABLE telegram_topics_v5",
            "CREATE INDEX idx_telegram_topics_chat_status ON telegram_topics(chat_id, status, subject)",
            "CREATE INDEX idx_telegram_topics_task_status ON telegram_topics(task_id, status)",
        ),
    ),
    (
        7,
        "bilimlar_grafi_va_fts5_qidiruvi",
        (
            """
            CREATE TABLE IF NOT EXISTS knowledge_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(name)) BETWEEN 1 AND 200),
                description TEXT NOT NULL
                    CHECK (length(trim(description)) BETWEEN 1 AND 8000),
                subject TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(subject)) BETWEEN 1 AND 200),
                source TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(source)) BETWEEN 1 AND 500),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (name, subject, source)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS knowledge_edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_node_id INTEGER NOT NULL
                    REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
                target_node_id INTEGER NOT NULL
                    REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
                relation TEXT NOT NULL DEFAULT 'aloqa'
                    CHECK (length(trim(relation)) BETWEEN 1 AND 120),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (source_node_id <> target_node_id),
                UNIQUE (source_node_id, target_node_id, relation)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_knowledge_edges_target ON knowledge_edges(target_node_id, source_node_id)",
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                name, description, subject, source,
                content='knowledge_nodes', content_rowid='id',
                tokenize='unicode61 remove_diacritics 2'
            )
            """,
            """
            CREATE TRIGGER IF NOT EXISTS knowledge_nodes_ai
            AFTER INSERT ON knowledge_nodes BEGIN
                INSERT INTO knowledge_fts(rowid, name, description, subject, source)
                VALUES (new.id, new.name, new.description, new.subject, new.source);
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS knowledge_nodes_au
            AFTER UPDATE ON knowledge_nodes BEGIN
                INSERT INTO knowledge_fts(
                    knowledge_fts, rowid, name, description, subject, source
                ) VALUES ('delete', old.id, old.name, old.description, old.subject, old.source);
                INSERT INTO knowledge_fts(rowid, name, description, subject, source)
                VALUES (new.id, new.name, new.description, new.subject, new.source);
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS knowledge_nodes_ad
            AFTER DELETE ON knowledge_nodes BEGIN
                INSERT INTO knowledge_fts(
                    knowledge_fts, rowid, name, description, subject, source
                ) VALUES ('delete', old.id, old.name, old.description, old.subject, old.source);
            END
            """,
        ),
    ),
    (
        8,
        "google_docs_tasdiqli_qaydlar",
        (
            """
            CREATE TABLE IF NOT EXISTS document_note_entries (
                entry_id TEXT PRIMARY KEY CHECK (length(entry_id) = 32),
                source_chat_id INTEGER NOT NULL,
                source_message_id INTEGER NOT NULL CHECK (source_message_id > 0),
                source_type TEXT NOT NULL CHECK (source_type IN ('text', 'voice')),
                source_text TEXT NOT NULL CHECK (length(trim(source_text)) > 0),
                draft_text TEXT NOT NULL CHECK (length(trim(draft_text)) > 0),
                unclear_segments_json TEXT NOT NULL DEFAULT '[]',
                document_id TEXT,
                document_url TEXT,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'saving', 'saved', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                saved_at TEXT,
                UNIQUE (source_chat_id, source_message_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_document_note_entries_status ON document_note_entries(status, updated_at)",
        ),
    ),
    (
        9,
        "manbali_media_konspektlari",
        (
            """
            CREATE TABLE IF NOT EXISTS media_ingestions (
                ingest_id TEXT PRIMARY KEY CHECK (length(ingest_id) = 32),
                source_chat_id INTEGER NOT NULL,
                owner_user_id INTEGER NOT NULL CHECK (owner_user_id > 0),
                source_message_id INTEGER NOT NULL CHECK (source_message_id > 0),
                source_type TEXT NOT NULL
                    CHECK (source_type IN ('image', 'pdf', 'video', 'transcript')),
                source_name TEXT NOT NULL CHECK (length(trim(source_name)) BETWEEN 1 AND 255),
                mime_type TEXT NOT NULL CHECK (length(trim(mime_type)) BETWEEN 1 AND 120),
                source_size INTEGER NOT NULL CHECK (source_size >= 0),
                duration_seconds REAL CHECK (duration_seconds IS NULL OR duration_seconds > 0),
                page_count INTEGER CHECK (page_count IS NULL OR page_count BETWEEN 1 AND 30),
                title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
                subject TEXT NOT NULL CHECK (length(trim(subject)) BETWEEN 1 AND 200),
                extracted_text TEXT NOT NULL CHECK (length(trim(extracted_text)) BETWEEN 1 AND 10000),
                draft_text TEXT NOT NULL CHECK (length(trim(draft_text)) BETWEEN 1 AND 12000),
                evidence_json TEXT NOT NULL DEFAULT '[]',
                destinations_json TEXT NOT NULL DEFAULT '[]',
                target_status_json TEXT NOT NULL DEFAULT '{}',
                document_id TEXT,
                processing_ms INTEGER NOT NULL DEFAULT 0 CHECK (processing_ms >= 0),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'saving', 'saved', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                saved_at TEXT,
                UNIQUE (source_chat_id, source_message_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_media_ingestions_owner_status ON media_ingestions(owner_user_id, status, updated_at)",
        ),
    ),
    (
        10,
        "bilim_takrorlash_jadvali",
        (
            "ALTER TABLE knowledge_nodes ADD COLUMN next_review_date TEXT",
            "ALTER TABLE knowledge_nodes ADD COLUMN review_count INTEGER NOT NULL DEFAULT 0 CHECK (review_count >= 0)",
            "UPDATE knowledge_nodes SET next_review_date = date('now', '+5 hours', '+1 day') WHERE next_review_date IS NULL OR trim(next_review_date) = ''",
            "CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_review_date ON knowledge_nodes(next_review_date, id)",
            """
            CREATE TABLE IF NOT EXISTS knowledge_reviews (
                review_id TEXT PRIMARY KEY CHECK (length(review_id) = 32),
                node_id INTEGER NOT NULL
                    REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
                answered_correctly INTEGER NOT NULL CHECK (answered_correctly IN (0, 1)),
                reviewed_on TEXT NOT NULL CHECK (length(reviewed_on) = 10),
                review_count_after INTEGER NOT NULL CHECK (review_count_after >= 0),
                next_review_date TEXT NOT NULL CHECK (length(next_review_date) = 10),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_knowledge_reviews_node_date ON knowledge_reviews(node_id, reviewed_on, review_id)",
        ),
    ),
    (
        11,
        "ai_provayder_sarfi",
        (
            """
            CREATE TABLE IF NOT EXISTS llm_usage_log (
                attempt_id TEXT PRIMARY KEY CHECK (length(attempt_id) = 32),
                request_id TEXT NOT NULL CHECK (length(request_id) = 32),
                attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
                provider TEXT NOT NULL
                    CHECK (provider IN ('gemini', 'openai', 'manual_import')),
                model TEXT NOT NULL CHECK (length(trim(model)) BETWEEN 1 AND 100),
                task_type TEXT NOT NULL CHECK (length(trim(task_type)) BETWEEN 1 AND 64),
                request_type TEXT NOT NULL
                    CHECK (request_type IN ('text', 'image', 'pdf', 'audio', 'video')),
                latency_ms INTEGER NOT NULL CHECK (latency_ms >= 0),
                input_tokens INTEGER CHECK (input_tokens IS NULL OR input_tokens >= 0),
                output_tokens INTEGER CHECK (output_tokens IS NULL OR output_tokens >= 0),
                estimated_cost_usd REAL
                    CHECK (estimated_cost_usd IS NULL OR estimated_cost_usd >= 0),
                status TEXT NOT NULL CHECK (status IN ('success', 'failure', 'manual_import')),
                error_code TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_llm_usage_log_request ON llm_usage_log(request_id, attempt_number)",
            "CREATE INDEX IF NOT EXISTS idx_llm_usage_log_date ON llm_usage_log(created_at)",
        ),
    ),
    (
        12,
        "telegram_manbalar_reestri_va_ruxsatli_dayjest",
        (
            """
            CREATE TABLE IF NOT EXISTS channels_registry (
                source_code TEXT PRIMARY KEY
                    CHECK (source_code GLOB 'SRC-[0-9][0-9]'),
                name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 200),
                area TEXT NOT NULL CHECK (length(trim(area)) BETWEEN 1 AND 300),
                monitoring_mode TEXT NOT NULL
                    CHECK (monitoring_mode IN ('COURSE_INGEST', 'MONITOR_NEWS', 'CONDITIONAL_COURSE')),
                goal_rule TEXT NOT NULL CHECK (length(trim(goal_rule)) BETWEEN 1 AND 1000),
                original_url TEXT,
                url_status TEXT NOT NULL DEFAULT 'unresolved'
                    CHECK (url_status IN ('unresolved', 'provided')),
                status TEXT NOT NULL DEFAULT 'catalog_only'
                    CHECK (status IN ('catalog_only', 'paused')),
                platform_permission_status TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (platform_permission_status IN ('unknown', 'reviewed_and_allowed', 'denied')),
                platform_permission_source TEXT,
                content_permission_status TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (content_permission_status IN ('unknown', 'approved', 'denied')),
                content_permission_source TEXT,
                acquisition_method TEXT,
                verified_on TEXT NOT NULL
                    CHECK (verified_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (
                    (original_url IS NULL AND url_status = 'unresolved') OR
                    (original_url IS NOT NULL AND url_status = 'provided')
                ),
                CHECK (platform_permission_status <> 'reviewed_and_allowed' OR
                    (platform_permission_source IS NOT NULL AND length(trim(platform_permission_source)) > 0)),
                CHECK (content_permission_status <> 'approved' OR
                    (content_permission_source IS NOT NULL AND length(trim(content_permission_source)) > 0)),
                CHECK (
                    (platform_permission_status <> 'reviewed_and_allowed' AND content_permission_status <> 'approved') OR
                    (acquisition_method IS NOT NULL AND length(trim(acquisition_method)) > 0)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_channels_registry_status ON channels_registry(status, monitoring_mode, source_code)",
            """
            CREATE TABLE IF NOT EXISTS digest_sources (
                source_key TEXT PRIMARY KEY CHECK (length(trim(source_key)) BETWEEN 1 AND 255),
                source_kind TEXT NOT NULL
                    CHECK (source_kind IN ('official_page', 'official_feed', 'owner_file')),
                publisher TEXT NOT NULL CHECK (length(trim(publisher)) BETWEEN 1 AND 200),
                original_url TEXT,
                platform_permission_status TEXT NOT NULL
                    CHECK (platform_permission_status IN ('reviewed_and_allowed', 'not_applicable')),
                platform_permission_source TEXT NOT NULL
                    CHECK (length(trim(platform_permission_source)) BETWEEN 1 AND 1000),
                content_permission_status TEXT NOT NULL
                    CHECK (content_permission_status IN ('approved', 'denied', 'unknown')),
                content_permission_source TEXT NOT NULL
                    CHECK (length(trim(content_permission_source)) BETWEEN 1 AND 1000),
                acquisition_method TEXT NOT NULL
                    CHECK (acquisition_method IN ('official_feed_export', 'manual_metadata', 'owner_provided_file')),
                permission_confirmed_by INTEGER NOT NULL CHECK (permission_confirmed_by > 0),
                permission_confirmed_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                last_success_cursor TEXT,
                last_success_at TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (
                    (source_kind = 'owner_file' AND platform_permission_status = 'not_applicable') OR
                    (source_kind <> 'owner_file' AND platform_permission_status = 'reviewed_and_allowed')
                )
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS digest_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_key TEXT NOT NULL
                    REFERENCES digest_sources(source_key) ON DELETE CASCADE,
                external_id TEXT NOT NULL CHECK (length(trim(external_id)) BETWEEN 1 AND 255),
                item_type TEXT NOT NULL CHECK (item_type IN ('grant', 'ad', 'news')),
                title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 300),
                original_url TEXT NOT NULL CHECK (length(trim(original_url)) BETWEEN 1 AND 2000),
                published_date TEXT CHECK (
                    published_date IS NULL OR
                    published_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                deadline TEXT CHECK (
                    deadline IS NULL OR
                    deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                importance_reason TEXT NOT NULL
                    CHECK (length(trim(importance_reason)) BETWEEN 1 AND 1000),
                summary TEXT NOT NULL DEFAULT ''
                    CHECK (length(summary) <= 4000),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (source_key, external_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_digest_items_type_date ON digest_items(item_type, published_date DESC, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_digest_items_source ON digest_items(source_key, external_id)",
        ),
    ),
    (
        13,
        "ruxsatli_kurs_mundarijasi_va_bilim_manbalari",
        (
            """
            CREATE TABLE IF NOT EXISTS course_lessons (
                lesson_key TEXT PRIMARY KEY CHECK (length(lesson_key) BETWEEN 16 AND 64),
                source_code TEXT NOT NULL
                    REFERENCES channels_registry(source_code) ON DELETE RESTRICT,
                course_name TEXT NOT NULL CHECK (length(trim(course_name)) BETWEEN 1 AND 200),
                module_name TEXT NOT NULL CHECK (length(trim(module_name)) BETWEEN 1 AND 200),
                lesson_number INTEGER NOT NULL CHECK (lesson_number > 0),
                lesson_title TEXT NOT NULL CHECK (length(trim(lesson_title)) BETWEEN 1 AND 300),
                lesson_summary TEXT NOT NULL DEFAULT '' CHECK (length(lesson_summary) <= 4000),
                active_in_manifest INTEGER NOT NULL DEFAULT 1 CHECK (active_in_manifest IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (source_code, course_name, module_name, lesson_number)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS course_material_files (
                material_id TEXT PRIMARY KEY CHECK (length(trim(material_id)) BETWEEN 1 AND 100),
                lesson_key TEXT NOT NULL
                    REFERENCES course_lessons(lesson_key) ON DELETE CASCADE,
                material_type TEXT NOT NULL
                    CHECK (material_type IN ('pdf', 'slayd', 'video', 'audio', 'matn', 'hujjat', 'rasm', 'boshqa')),
                local_path TEXT NOT NULL CHECK (length(trim(local_path)) BETWEEN 1 AND 500),
                original_source TEXT NOT NULL CHECK (length(trim(original_source)) BETWEEN 1 AND 1000),
                file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes >= 0),
                file_modified_ns INTEGER NOT NULL CHECK (file_modified_ns >= 0),
                permission_status TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (permission_status IN ('unknown', 'approved', 'denied')),
                permission_source TEXT,
                acquisition_method TEXT
                    CHECK (acquisition_method IS NULL OR acquisition_method IN ('owner_provided_file', 'course_owner_export', 'licensed_download')),
                permission_confirmed_by INTEGER CHECK (permission_confirmed_by IS NULL OR permission_confirmed_by > 0),
                permission_confirmed_at TEXT,
                active_in_manifest INTEGER NOT NULL DEFAULT 1 CHECK (active_in_manifest IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (lesson_key, local_path),
                CHECK (permission_status <> 'approved' OR (
                    permission_source IS NOT NULL AND length(trim(permission_source)) > 0 AND
                    acquisition_method IS NOT NULL AND permission_confirmed_by IS NOT NULL AND
                    permission_confirmed_at IS NOT NULL
                ))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_course_lessons_source_order ON course_lessons(source_code, active_in_manifest, course_name, module_name, lesson_number)",
            "CREATE INDEX IF NOT EXISTS idx_course_material_permission ON course_material_files(lesson_key, permission_status, active_in_manifest)",
            """
            CREATE TABLE IF NOT EXISTS course_ingest_drafts (
                draft_id TEXT PRIMARY KEY CHECK (length(draft_id) = 32),
                source_code TEXT NOT NULL
                    REFERENCES channels_registry(source_code) ON DELETE RESTRICT,
                course_name TEXT NOT NULL CHECK (length(trim(course_name)) BETWEEN 1 AND 200),
                lesson_payload_json TEXT NOT NULL,
                excluded_material_count INTEGER NOT NULL DEFAULT 0 CHECK (excluded_material_count >= 0),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'confirmed', 'cancelled')),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                confirmed_by INTEGER CHECK (confirmed_by IS NULL OR confirmed_by > 0),
                confirmed_at TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_course_ingest_drafts_status ON course_ingest_drafts(status, updated_at)",
            """
            CREATE TABLE IF NOT EXISTS course_knowledge_links (
                lesson_key TEXT PRIMARY KEY
                    REFERENCES course_lessons(lesson_key) ON DELETE CASCADE,
                source_code TEXT NOT NULL
                    REFERENCES channels_registry(source_code) ON DELETE RESTRICT,
                node_id INTEGER NOT NULL UNIQUE
                    REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
                confirmed_draft_id TEXT NOT NULL
                    REFERENCES course_ingest_drafts(draft_id) ON DELETE RESTRICT,
                confirmed_by INTEGER NOT NULL CHECK (confirmed_by > 0),
                confirmed_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
        ),
    ),
    (
        14,
        "xavfsiz_vositalar_reestri_va_tasdiqlar",
        (
            """
            CREATE TABLE IF NOT EXISTS tools_registry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain TEXT NOT NULL CHECK (length(trim(domain)) BETWEEN 1 AND 100),
                tool_name TEXT NOT NULL CHECK (length(trim(tool_name)) BETWEEN 1 AND 200),
                source_url TEXT NOT NULL CHECK (length(trim(source_url)) BETWEEN 1 AND 1000),
                version TEXT NOT NULL CHECK (length(trim(version)) BETWEEN 1 AND 100),
                platform TEXT NOT NULL CHECK (length(trim(platform)) BETWEEN 1 AND 200),
                installed_status TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (installed_status IN ('unknown', 'installed', 'not_installed')),
                installed_checked_at TEXT,
                installed_evidence TEXT CHECK (installed_evidence IS NULL OR length(installed_evidence) <= 2000),
                installed_checked_by INTEGER CHECK (installed_checked_by IS NULL OR installed_checked_by > 0),
                windows_test_status TEXT NOT NULL DEFAULT 'not_tested'
                    CHECK (windows_test_status IN ('not_tested', 'passed', 'failed')),
                windows_tested_at TEXT,
                windows_test_evidence TEXT CHECK (windows_test_evidence IS NULL OR length(windows_test_evidence) <= 2000),
                windows_tested_by INTEGER CHECK (windows_tested_by IS NULL OR windows_tested_by > 0),
                lifeos_connection_status TEXT NOT NULL DEFAULT 'not_connected'
                    CHECK (lifeos_connection_status IN ('not_connected', 'connected', 'failed')),
                lifeos_connection_checked_at TEXT,
                lifeos_connection_evidence TEXT CHECK (lifeos_connection_evidence IS NULL OR length(lifeos_connection_evidence) <= 2000),
                lifeos_connection_checked_by INTEGER CHECK (lifeos_connection_checked_by IS NULL OR lifeos_connection_checked_by > 0),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                updated_by INTEGER NOT NULL CHECK (updated_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (domain COLLATE NOCASE, tool_name COLLATE NOCASE, source_url)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_tools_registry_domain_name ON tools_registry(domain COLLATE NOCASE, tool_name COLLATE NOCASE, id)",
            """
            CREATE TABLE IF NOT EXISTS tool_action_requests (
                action_id TEXT PRIMARY KEY CHECK (length(action_id) = 32),
                tool_id INTEGER NOT NULL REFERENCES tools_registry(id) ON DELETE RESTRICT,
                action_type TEXT NOT NULL CHECK (action_type IN ('install', 'run')),
                source_url TEXT NOT NULL CHECK (length(trim(source_url)) BETWEEN 1 AND 1000),
                expected_change TEXT NOT NULL CHECK (length(trim(expected_change)) BETWEEN 1 AND 2000),
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                requested_by INTEGER NOT NULL CHECK (requested_by > 0),
                decided_by INTEGER CHECK (decided_by IS NULL OR decided_by > 0),
                requested_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                decided_at TEXT,
                CHECK (
                    (status = 'pending' AND decided_by IS NULL AND decided_at IS NULL) OR
                    (status IN ('approved', 'rejected') AND decided_by IS NOT NULL AND decided_at IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_tool_action_requests_status ON tool_action_requests(status, requested_at)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_tool_action_requests_one_pending_per_tool ON tool_action_requests(tool_id) WHERE status = 'pending'",
        ),
    ),
    (
        15,
        "demo_va_backtest_savdo_jurnali",
        (
            """
            CREATE TABLE IF NOT EXISTS trade_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mode TEXT NOT NULL CHECK (mode IN ('demo', 'backtest')),
                instrument TEXT NOT NULL CHECK (length(trim(instrument)) BETWEEN 1 AND 100),
                session TEXT NOT NULL CHECK (length(trim(session)) BETWEEN 1 AND 100),
                method TEXT NOT NULL CHECK (length(trim(method)) BETWEEN 1 AND 200),
                entry_reason TEXT NOT NULL CHECK (length(trim(entry_reason)) BETWEEN 1 AND 1000),
                planned_risk_pct REAL NOT NULL CHECK (planned_risk_pct > 0 AND planned_risk_pct <= 100),
                planned_rr REAL NOT NULL CHECK (planned_rr > 0 AND planned_rr <= 100),
                result_r REAL NOT NULL CHECK (result_r >= -1000 AND result_r <= 1000),
                discipline INTEGER NOT NULL CHECK (discipline IN (0, 1)),
                mistake_tags_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_trade_journal_mode_id ON trade_journal(mode, id)",
        ),
    ),
    (
        16,
        "demo_backtest_oquv_mezonlari_va_hisobotlari",
        (
            "ALTER TABLE trade_journal ADD COLUMN risk_rules_followed INTEGER CHECK (risk_rules_followed IS NULL OR risk_rules_followed IN (0, 1))",
            """
            CREATE TABLE IF NOT EXISTS live_check_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id TEXT NOT NULL UNIQUE CHECK (length(draft_id) = 32),
                config_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'confirmed', 'cancelled')),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                confirmed_by INTEGER CHECK (confirmed_by IS NULL OR confirmed_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                confirmed_at TEXT,
                CHECK (
                    (status = 'draft' AND confirmed_by IS NULL AND confirmed_at IS NULL) OR
                    (status = 'cancelled' AND confirmed_by IS NULL AND confirmed_at IS NULL) OR
                    (status = 'confirmed' AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)
                )
            )
            """,
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_live_check_one_draft ON live_check_settings(status) WHERE status = 'draft'",
            "CREATE INDEX IF NOT EXISTS idx_live_check_settings_status_id ON live_check_settings(status, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS live_check_reports (
                report_id TEXT PRIMARY KEY CHECK (length(report_id) = 32),
                settings_id INTEGER REFERENCES live_check_settings(id) ON DELETE RESTRICT,
                config_snapshot_json TEXT NOT NULL,
                report_json TEXT NOT NULL,
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_live_check_reports_created ON live_check_reports(created_at DESC)",
        ),
    ),
    (
        17,
        "til_mashqlari_ielts_natijalari_va_lugat_kartalari",
        (
            """
            CREATE TABLE IF NOT EXISTS language_tracker (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT NOT NULL CHECK (language IN ('en', 'de', 'ru')),
                activity_type TEXT NOT NULL CHECK (
                    activity_type IN ('practice', 'ielts_ai_practice', 'ielts_official_result')
                ),
                skill TEXT NOT NULL CHECK (
                    skill IN ('yozish', 'gapirish', 'oqish', 'tinglash', 'grammatika', 'lugat', 'umumiy')
                ),
                practice_date TEXT NOT NULL
                    CHECK (practice_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                duration_minutes INTEGER CHECK (
                    duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440
                ),
                score REAL CHECK (
                    score IS NULL OR (score BETWEEN 0 AND 9 AND score * 2 = CAST(score * 2 AS INTEGER))
                ),
                score_source TEXT CHECK (score_source IS NULL OR score_source IN ('ai', 'official')),
                listening_score REAL CHECK (
                    listening_score IS NULL OR (listening_score BETWEEN 0 AND 9 AND listening_score * 2 = CAST(listening_score * 2 AS INTEGER))
                ),
                reading_score REAL CHECK (
                    reading_score IS NULL OR (reading_score BETWEEN 0 AND 9 AND reading_score * 2 = CAST(reading_score * 2 AS INTEGER))
                ),
                writing_score REAL CHECK (
                    writing_score IS NULL OR (writing_score BETWEEN 0 AND 9 AND writing_score * 2 = CAST(writing_score * 2 AS INTEGER))
                ),
                speaking_score REAL CHECK (
                    speaking_score IS NULL OR (speaking_score BETWEEN 0 AND 9 AND speaking_score * 2 = CAST(speaking_score * 2 AS INTEGER))
                ),
                details TEXT,
                source_note TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (
                    (activity_type = 'practice' AND duration_minutes IS NOT NULL
                        AND score IS NULL AND score_source IS NULL
                        AND listening_score IS NULL AND reading_score IS NULL
                        AND writing_score IS NULL AND speaking_score IS NULL)
                    OR
                    (activity_type = 'ielts_ai_practice' AND language = 'en'
                        AND skill IN ('yozish', 'gapirish', 'oqish', 'tinglash')
                        AND duration_minutes IS NULL AND score IS NOT NULL
                        AND score_source = 'ai' AND source_note IS NOT NULL
                        AND listening_score IS NULL AND reading_score IS NULL
                        AND writing_score IS NULL AND speaking_score IS NULL)
                    OR
                    (activity_type = 'ielts_official_result' AND language = 'en'
                        AND skill = 'umumiy' AND duration_minutes IS NULL
                        AND score IS NOT NULL AND score_source = 'official'
                        AND source_note IS NOT NULL AND listening_score IS NOT NULL
                        AND reading_score IS NOT NULL AND writing_score IS NOT NULL
                        AND speaking_score IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_language_tracker_language_date ON language_tracker(language, practice_date DESC, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS vocab_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT NOT NULL CHECK (language IN ('en', 'de', 'ru')),
                word TEXT NOT NULL CHECK (length(trim(word)) BETWEEN 1 AND 120),
                word_key TEXT NOT NULL CHECK (length(trim(word_key)) BETWEEN 1 AND 120),
                meaning TEXT NOT NULL CHECK (length(trim(meaning)) BETWEEN 1 AND 500),
                source_title TEXT NOT NULL CHECK (length(trim(source_title)) BETWEEN 1 AND 250),
                source_url TEXT NOT NULL CHECK (source_url GLOB 'https://*'),
                source_key TEXT NOT NULL CHECK (length(trim(source_key)) BETWEEN 1 AND 2000),
                permission_evidence TEXT NOT NULL CHECK (
                    length(trim(permission_evidence)) BETWEEN 1 AND 500
                ),
                next_review_date TEXT NOT NULL
                    CHECK (next_review_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                review_count INTEGER NOT NULL DEFAULT 0 CHECK (review_count >= 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE(language, source_key, word_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_vocab_cards_language_review ON vocab_cards(language, next_review_date, id)",
        ),
    ),
    (
        19,
        "germaniya_work_and_travel_dastur_bosqichlari_va_xat_qoralamalari",
        (
            """
            CREATE TABLE IF NOT EXISTS program_milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                country_code TEXT NOT NULL CHECK (
                    length(country_code) = 2 AND country_code GLOB '[A-Z][A-Z]'
                ),
                program_name TEXT NOT NULL CHECK (length(trim(program_name)) BETWEEN 1 AND 200),
                program_year INTEGER NOT NULL CHECK (program_year BETWEEN 2020 AND 2100),
                stage TEXT NOT NULL CHECK (
                    stage IN ('eligibility_check', 'employer_response', 'documents')
                ),
                requirement TEXT NOT NULL CHECK (length(trim(requirement)) BETWEEN 1 AND 1000),
                requirement_key TEXT NOT NULL CHECK (length(trim(requirement_key)) BETWEEN 1 AND 1000),
                official_source_title TEXT,
                official_source_url TEXT CHECK (
                    official_source_url IS NULL OR official_source_url GLOB 'https://*'
                ),
                source_checked_on TEXT CHECK (
                    source_checked_on IS NULL OR source_checked_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                source_checked_by INTEGER CHECK (
                    source_checked_by IS NULL OR source_checked_by > 0
                ),
                verification_status TEXT NOT NULL DEFAULT 'needs_check' CHECK (
                    verification_status IN ('needs_check', 'owner_checked')
                ),
                deadline TEXT CHECK (
                    deadline IS NULL OR deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                next_action TEXT NOT NULL CHECK (length(trim(next_action)) BETWEEN 1 AND 1000),
                visalab_note TEXT CHECK (visalab_note IS NULL OR length(visalab_note) <= 2000),
                visalab_source_url TEXT CHECK (
                    visalab_source_url IS NULL OR visalab_source_url GLOB 'https://*'
                ),
                task_status TEXT NOT NULL DEFAULT 'open' CHECK (task_status IN ('open', 'done')),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    verification_status = 'needs_check' OR
                    (verification_status = 'owner_checked'
                        AND official_source_title IS NOT NULL
                        AND length(trim(official_source_title)) > 0
                        AND official_source_url IS NOT NULL
                        AND source_checked_on IS NOT NULL
                        AND source_checked_by IS NOT NULL)
                ),
                CHECK (
                    (task_status = 'open' AND completed_at IS NULL) OR
                    (task_status = 'done' AND completed_at IS NOT NULL
                        AND verification_status = 'owner_checked')
                ),
                UNIQUE(country_code, program_name, program_year, stage, requirement_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_program_milestones_open ON program_milestones(country_code, program_year, task_status, stage, deadline)",
            """
            CREATE TABLE IF NOT EXISTS wat_employer_letter_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                milestone_id INTEGER NOT NULL REFERENCES program_milestones(id) ON DELETE CASCADE,
                recipient TEXT NOT NULL CHECK (length(trim(recipient)) BETWEEN 1 AND 250),
                subject TEXT NOT NULL CHECK (length(trim(subject)) BETWEEN 1 AND 500),
                body TEXT NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 10000),
                status TEXT NOT NULL DEFAULT 'draft' CHECK (status = 'draft'),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wat_letter_drafts_milestone ON wat_employer_letter_drafts(milestone_id, id DESC)",
        ),
    ),
    (
        20,
        "logistika_modullari_yhq_savollar_bank_va_sinovlari",
        (
            """
            CREATE TABLE IF NOT EXISTS logistics_modules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_code TEXT NOT NULL DEFAULT 'SRC-13' CHECK (course_code = 'SRC-13'),
                module_name TEXT NOT NULL CHECK (length(trim(module_name)) BETWEEN 1 AND 200),
                module_key TEXT NOT NULL CHECK (length(trim(module_key)) BETWEEN 1 AND 200),
                target_end_date TEXT NOT NULL CHECK (
                    target_end_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                source_note TEXT NOT NULL CHECK (length(trim(source_note)) BETWEEN 1 AND 500),
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'pending' AND completed_at IS NULL) OR
                    (status = 'done' AND completed_at IS NOT NULL)
                ),
                UNIQUE(course_code, module_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_logistics_modules_status_date ON logistics_modules(course_code, status, target_end_date, id)",
            """
            CREATE TABLE IF NOT EXISTS logistics_vocab_links (
                module_id INTEGER NOT NULL REFERENCES logistics_modules(id) ON DELETE CASCADE,
                vocab_card_id INTEGER NOT NULL REFERENCES vocab_cards(id) ON DELETE CASCADE,
                linked_by INTEGER NOT NULL CHECK (linked_by > 0),
                linked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                PRIMARY KEY(module_id, vocab_card_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS yhq_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_key TEXT NOT NULL UNIQUE CHECK (length(trim(question_key)) BETWEEN 1 AND 100),
                question_text TEXT NOT NULL CHECK (length(trim(question_text)) BETWEEN 1 AND 1200),
                choices_json TEXT NOT NULL,
                correct_choice TEXT NOT NULL CHECK (correct_choice IN ('A', 'B', 'C')),
                explanation TEXT NOT NULL CHECK (length(trim(explanation)) BETWEEN 1 AND 1500),
                rule_reference TEXT NOT NULL CHECK (length(trim(rule_reference)) BETWEEN 1 AND 100),
                source_title TEXT NOT NULL CHECK (length(trim(source_title)) BETWEEN 1 AND 300),
                source_url TEXT NOT NULL CHECK (source_url GLOB 'https://*'),
                verified_on TEXT NOT NULL CHECK (
                    verified_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                status TEXT NOT NULL DEFAULT 'needs_check'
                    CHECK (status IN ('needs_check', 'verified')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_yhq_questions_status ON yhq_questions(status, id)",
            """
            CREATE TABLE IF NOT EXISTS yhq_quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL CHECK (user_id > 0),
                question_count INTEGER NOT NULL CHECK (question_count BETWEEN 1 AND 10),
                correct_count INTEGER NOT NULL DEFAULT 0 CHECK (correct_count BETWEEN 0 AND question_count),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_yhq_attempts_user_status ON yhq_quiz_attempts(user_id, status, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS yhq_quiz_items (
                attempt_id INTEGER NOT NULL REFERENCES yhq_quiz_attempts(id) ON DELETE CASCADE,
                sequence_no INTEGER NOT NULL CHECK (sequence_no BETWEEN 1 AND 10),
                question_id INTEGER NOT NULL REFERENCES yhq_questions(id) ON DELETE RESTRICT,
                selected_choice TEXT CHECK (selected_choice IS NULL OR selected_choice IN ('A', 'B', 'C')),
                is_correct INTEGER CHECK (is_correct IS NULL OR is_correct IN (0, 1)),
                answered_at TEXT,
                PRIMARY KEY(attempt_id, sequence_no),
                UNIQUE(attempt_id, question_id),
                CHECK (
                    (selected_choice IS NULL AND is_correct IS NULL AND answered_at IS NULL) OR
                    (selected_choice IS NOT NULL AND is_correct IS NOT NULL AND answered_at IS NOT NULL)
                )
            )
            """,
            """
            INSERT OR IGNORE INTO yhq_questions (
                question_key, question_text, choices_json, correct_choice, explanation,
                rule_reference, source_title, source_url, verified_on, status
            ) VALUES
            ('right_side', 'O''zbekiston yo''llarida transport vositalari qaysi tomondan harakatlanadi?', '{"A":"O''ng tomondan","B":"Chap tomondan","C":"Yo''l turiga qarab"}', 'A', 'Qoidalarda O''zbekiston yo''llarida o''ng tomonlama harakatlanish tartibi belgilangan.', '2-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('green_signal', 'Svetoforning doirasimon yashil ishorasi nimani bildiradi?', '{"A":"Harakatlanishga ruxsat beradi","B":"Harakatlanishni taqiqlaydi","C":"Faqat piyodalarga ruxsat beradi"}', 'A', 'Yashil ishora transport vositalarining harakatlanishiga ruxsat beradi.', '31-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('yellow_signal', 'Svetoforning doirasimon sariq ishorasi odatda nimani bildiradi?', '{"A":"Harakatlanishga ruxsat beradi","B":"Harakatlanishni taqiqlaydi va ishoralar almashishini bildiradi","C":"Faqat chapga burilishga ruxsat beradi"}', 'B', 'Sariq ishora, qoidalarda ko''rsatilgan istisnodan tashqari, harakatlanishni taqiqlaydi va ishoralar almashuvi haqida ogohlantiradi.', '31 va 42-bandlar', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('flashing_yellow', 'Miltillovchi sariq ishora yongan chorrahada haydovchi qanday yo''l tutadi?', '{"A":"Ehtiyotkorlik choralarini ko''rib harakatlanishi mumkin","B":"Har qanday holatda to''xtashi shart","C":"Faqat chapga burilishi mumkin"}', 'A', 'Miltillovchi sariq ishora ehtiyotkorlik bilan harakatlanishga ruxsat beradi va tartibga solinmagan chorraha borligidan ogohlantiradi.', '31-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('pedestrian_finish', 'Tartibga solingan piyodalar o''tish joyida haydovchiga yashil chiroq yondi, ammo piyoda kesib o''tishni tugatmagan. Haydovchi nima qilishi kerak?', '{"A":"Piyodaga yo''lni kesib o''tishni tugatishga imkon berishi kerak","B":"Signal yashil bo''lgani uchun darhol yurishi mumkin","C":"Faqat tovushli ishora berishi kerak"}', 'A', 'Haydovchi ruxsat beruvchi ishora yongan taqdirda ham piyodaga qatnov qismini kesib o''tishni tugatishga imkon berishi kerak.', '111-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('overtake_crossing', 'Piyodalar o''tish joyida boshqa transport vositasini quvib o''tish mumkinmi?', '{"A":"Ha, yo''l bo''sh bo''lsa mumkin","B":"Yo''q, quvib o''tish taqiqlanadi","C":"Faqat kunduz kuni mumkin"}', 'B', 'Yo''l harakati qoidalari piyodalar o''tish joylarida quvib o''tishni taqiqlaydi.', '83-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('overtake_railway', 'Temir yo''l kesishmasigacha 80 metr qoldi. Quvib o''tish mumkinmi?', '{"A":"Ha, qarama-qarshi yo''l bo''sh bo''lsa mumkin","B":"Faqat yuk avtomobili bo''lmasa mumkin","C":"Yo''q, kesishmagacha 100 metrdan kam masofada quvib o''tish taqiqlanadi"}', 'C', 'Temir yo''l kesishmasigacha 100 metrdan kam masofa qolganda quvib o''tish taqiqlanadi.', '83-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('reverse_crossroad', 'Chorrahada transport vositasini orqaga haydash mumkinmi?', '{"A":"Mumkin, agar orqada transport bo''lmasa","B":"Yo''q, chorrahalarda orqaga harakatlanish taqiqlanadi","C":"Faqat avariya chirog''i yoqilganda mumkin"}', 'B', 'Yo''l harakati qoidalari chorrahalarda orqaga harakatlanishni taqiqlaydi.', '63-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('stop_crosswalk', 'Piyodalar o''tish joyidan 8 metr oldinda to''xtash mumkinmi?', '{"A":"Yo''q, undan oldin 10 metrdan kam masofada to''xtash taqiqlanadi","B":"Ha, agar avariya chirog''i yoqilsa mumkin","C":"Ha, yo''lovchi tushirish uchun mumkin"}', 'A', 'Piyodalar o''tish joyida va unga yetmasdan 10 metrdan kam masofada to''xtash taqiqlangan.', '88-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified'),
            ('bicycle_reflector', 'Qorong''ida velosiped yo''lkasi bo''lmasa, qatnov qismida ketayotgan velosipedchi nima kiyishi kerak?', '{"A":"Faqat oq rangli kiyim","B":"Nur qaytargichli kamzul yoki ko''rinadigan nur qaytaruvchi elementli ustki kiyim","C":"Hech qanday qo''shimcha talab yo''q"}', 'B', 'Velosiped yo''lkasi bo''lmagan qatnov qismida qorong''ida yoki ko''rinish yetarli bo''lmaganda velosipedchi ko''rinadigan nur qaytaruvchi kiyim kiyishi shart.', '167-band', 'Vazirlar Mahkamasining 172-son qarori bilan tasdiqlangan Yo''l harakati qoidalari', 'https://lex.uz/uz/docs/-5953883', '2026-12-14', 'verified')
            """,
        ),
    ),
    (
        21,
        "mutolaa_sport_charchoq_va_shartli_sayr",
        (
            """
            CREATE TABLE IF NOT EXISTS reading_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_title TEXT NOT NULL CHECK (length(trim(book_title)) BETWEEN 1 AND 250),
                unit TEXT NOT NULL CHECK (unit IN ('pages', 'minutes')),
                amount INTEGER NOT NULL CHECK (amount BETWEEN 1 AND 10000),
                read_date TEXT NOT NULL CHECK (
                    read_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_reading_log_date ON reading_log(read_date, unit, id)",
            """
            CREATE TABLE IF NOT EXISTS wellness_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_date TEXT NOT NULL UNIQUE CHECK (
                    log_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                sport_minutes INTEGER NOT NULL CHECK (sport_minutes BETWEEN 0 AND 1440),
                fatigue_rating INTEGER NOT NULL CHECK (fatigue_rating BETWEEN 1 AND 5),
                screen_minutes INTEGER CHECK (
                    screen_minutes IS NULL OR screen_minutes BETWEEN 0 AND 1440
                ),
                walk_suggestion_status TEXT NOT NULL DEFAULT 'none'
                    CHECK (walk_suggestion_status IN ('none', 'accepted', 'rejected')),
                walk_task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wellness_log_date ON wellness_log(log_date, fatigue_rating)",
        ),
    ),
    (
        22,
        "kontent_navbati_va_tasdiq_nusxasi",
        (
            """
            CREATE TABLE IF NOT EXISTS content_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_by INTEGER NOT NULL CHECK (created_by > 0),
                brand TEXT NOT NULL CHECK (
                    brand IN ('Hisobot', 'Dominant FX', 'Bayzak0f', 'Fiscaluxe')
                ),
                platform TEXT NOT NULL CHECK (length(trim(platform)) BETWEEN 1 AND 40),
                destination TEXT NOT NULL CHECK (length(trim(destination)) BETWEEN 1 AND 255),
                destination_key TEXT NOT NULL CHECK (
                    length(trim(destination_key)) BETWEEN 1 AND 255
                ),
                public_fields_json TEXT NOT NULL CHECK (
                    json_valid(public_fields_json) AND json_type(public_fields_json) = 'object'
                ),
                content TEXT NOT NULL CHECK (length(trim(content)) BETWEEN 1 AND 3000),
                content_sha256 TEXT NOT NULL CHECK (
                    length(content_sha256) = 64 AND
                    content_sha256 NOT GLOB '*[^0-9a-f]*'
                ),
                version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
                scheduled_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft' CHECK (
                    status IN ('draft', 'pending_approval', 'approved', 'rejected', 'published', 'cancelled')
                ),
                confirmation_token TEXT,
                approval_fingerprint TEXT,
                approved_version INTEGER,
                approved_content_sha256 TEXT,
                approved_destination TEXT,
                approved_scheduled_at TEXT,
                external_message_id TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (
                    (status = 'pending_approval' AND confirmation_token IS NOT NULL
                        AND approval_fingerprint IS NOT NULL)
                    OR
                    (status <> 'pending_approval' AND confirmation_token IS NULL
                        AND approval_fingerprint IS NULL)
                ),
                CHECK (
                    (status IN ('approved', 'published') AND approved_version IS NOT NULL
                        AND approved_content_sha256 IS NOT NULL AND approved_destination IS NOT NULL
                        AND approved_scheduled_at IS NOT NULL)
                    OR
                    (status NOT IN ('approved', 'published') AND approved_version IS NULL
                        AND approved_content_sha256 IS NULL AND approved_destination IS NULL
                        AND approved_scheduled_at IS NULL)
                ),
                CHECK (status <> 'published' OR external_message_id IS NOT NULL)
            )
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_content_queue_no_duplicates
            ON content_queue (
                created_by, brand, platform, destination_key, content_sha256, scheduled_at
            ) WHERE status NOT IN ('rejected', 'cancelled')
            """,
            "CREATE INDEX IF NOT EXISTS idx_content_queue_owner_status ON content_queue(created_by, status, id DESC)",
        ),
    ),
    (
        23,
        "hisobot_nashr_konveyeri",
        (
            "ALTER TABLE content_queue ADD COLUMN source_type TEXT NOT NULL DEFAULT 'manual' CHECK (source_type IN ('manual', 'daily_report', 'weekly_review'))",
            "ALTER TABLE content_queue ADD COLUMN source_reference TEXT",
            "ALTER TABLE content_queue ADD COLUMN source_key TEXT",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_content_queue_owner_source ON content_queue(created_by, source_key) WHERE source_key IS NOT NULL AND status NOT IN ('rejected', 'cancelled')",
            """
            CREATE TABLE IF NOT EXISTS content_publication_attempts (
                content_queue_id INTEGER PRIMARY KEY
                    REFERENCES content_queue(id) ON DELETE RESTRICT,
                status TEXT NOT NULL CHECK (status IN ('sending', 'sent', 'failed')),
                destination TEXT NOT NULL CHECK (length(trim(destination)) BETWEEN 1 AND 255),
                telegram_message_id TEXT,
                error_type TEXT,
                started_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'sent' AND telegram_message_id IS NOT NULL AND completed_at IS NOT NULL)
                    OR
                    (status <> 'sent' AND telegram_message_id IS NULL)
                )
            )
            """,
        ),
    ),
    (
        24,
        "dominant_fx_va_vip_obunalar",
        (
            "ALTER TABLE content_queue ADD COLUMN channel_type TEXT CHECK (channel_type IS NULL OR channel_type IN ('open', 'vip'))",
            "CREATE INDEX IF NOT EXISTS idx_content_queue_channel_type ON content_queue(brand, channel_type, status, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS vip_subscribers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL CHECK (owner_id > 0),
                subscriber_label TEXT NOT NULL
                    CHECK (length(trim(subscriber_label)) BETWEEN 1 AND 120),
                subscriber_key TEXT NOT NULL
                    CHECK (length(trim(subscriber_key)) BETWEEN 1 AND 120),
                expires_on TEXT NOT NULL
                    CHECK (expires_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'paused', 'cancelled', 'expired')),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (owner_id, subscriber_key, expires_on)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_vip_subscribers_owner_status_expiry ON vip_subscribers(owner_id, status, expires_on, id)",
        ),
    ),
    (
        25,
        "bayzak0f_uslub_kartasi",
        (
            """
            CREATE TABLE IF NOT EXISTS voice_style_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL CHECK (owner_id > 0),
                brand TEXT NOT NULL CHECK (brand = 'Bayzak0f'),
                profile_json TEXT NOT NULL CHECK (
                    json_valid(profile_json) AND json_type(profile_json) = 'object'
                ),
                sample_count INTEGER NOT NULL CHECK (sample_count = 3),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (owner_id, brand)
            )
            """,
        ),
    ),
    (
        26,
        "fiscaluxe_media_kampaniyalari",
        (
            """
            CREATE TABLE IF NOT EXISTS fiscaluxe_media_campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL CHECK (owner_id > 0),
                source_digest_item_id INTEGER NOT NULL REFERENCES digest_items(id) ON DELETE RESTRICT,
                source_key TEXT NOT NULL,
                external_id TEXT NOT NULL,
                source_kind TEXT NOT NULL CHECK (source_kind IN ('official_page', 'official_feed', 'owner_file')),
                source_title TEXT NOT NULL CHECK (length(trim(source_title)) BETWEEN 1 AND 300),
                source_publisher TEXT NOT NULL CHECK (length(trim(source_publisher)) BETWEEN 1 AND 200),
                source_url TEXT NOT NULL CHECK (length(trim(source_url)) BETWEEN 1 AND 2000),
                content_permission_source TEXT NOT NULL CHECK (length(trim(content_permission_source)) BETWEEN 1 AND 1000),
                platform_permission_status TEXT NOT NULL CHECK (
                    platform_permission_status IN ('reviewed_and_allowed', 'not_applicable')
                ),
                platform_permission_source TEXT NOT NULL CHECK (length(trim(platform_permission_source)) BETWEEN 1 AND 1000),
                acquisition_method TEXT NOT NULL CHECK (
                    acquisition_method IN ('official_feed_export', 'manual_metadata', 'owner_provided_file')
                ),
                permission_confirmed_at TEXT NOT NULL,
                published_date TEXT NOT NULL CHECK (
                    published_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                source_summary TEXT NOT NULL CHECK (length(trim(source_summary)) BETWEEN 1 AND 4000),
                checked_facts_line TEXT NOT NULL CHECK (length(trim(checked_facts_line)) BETWEEN 1 AND 1000),
                verified_figures_json TEXT NOT NULL CHECK (
                    json_valid(verified_figures_json) AND json_type(verified_figures_json) = 'array'
                ),
                source_fingerprint TEXT NOT NULL CHECK (length(source_fingerprint) = 64),
                instagram_format TEXT NOT NULL CHECK (instagram_format IN ('karusel', 'reels')),
                youtube_format TEXT NOT NULL CHECK (youtube_format IN ('shorts', 'video5')),
                campaign_key TEXT NOT NULL CHECK (length(campaign_key) = 64),
                telegram_queue_id INTEGER NOT NULL UNIQUE REFERENCES content_queue(id) ON DELETE RESTRICT,
                instagram_queue_id INTEGER NOT NULL UNIQUE REFERENCES content_queue(id) ON DELETE RESTRICT,
                youtube_queue_id INTEGER NOT NULL UNIQUE REFERENCES content_queue(id) ON DELETE RESTRICT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE(owner_id, campaign_key),
                UNIQUE(owner_id, telegram_queue_id, instagram_queue_id, youtube_queue_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_fiscaluxe_media_owner_date ON fiscaluxe_media_campaigns(owner_id, published_date DESC, id DESC)",
        ),
    ),
    (
        27,
        "media_kalendar_va_tayyorlov_byudjeti",
        (
            """
            CREATE TABLE IF NOT EXISTS media_weekly_budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL CHECK (owner_id > 0),
                week_start TEXT NOT NULL CHECK (
                    week_start GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                budget_minutes INTEGER NOT NULL CHECK (budget_minutes BETWEEN 0 AND 10080),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (owner_id, week_start)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS media_preparation_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL CHECK (owner_id > 0),
                content_queue_id INTEGER NOT NULL REFERENCES content_queue(id) ON DELETE CASCADE,
                preparation_date TEXT NOT NULL CHECK (
                    preparation_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 1440),
                timezone_name TEXT NOT NULL DEFAULT 'Asia/Tashkent'
                    CHECK (timezone_name = 'Asia/Tashkent'),
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK (status IN ('scheduled', 'completed', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time),
                UNIQUE (owner_id, content_queue_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_media_preparation_date_time ON media_preparation_blocks(preparation_date, start_time, end_time, status)",
            "CREATE INDEX IF NOT EXISTS idx_media_preparation_owner_date ON media_preparation_blocks(owner_id, preparation_date, status)",
        ),
    ),
    (
        28,
        "nashr_natijasini_egasi_tasdig'i_bilan_tiklash",
        (
            "ALTER TABLE content_publication_attempts ADD COLUMN attempt_no INTEGER NOT NULL DEFAULT 1 CHECK (attempt_no > 0)",
            """
            CREATE TABLE IF NOT EXISTS content_publication_attempt_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content_queue_id INTEGER NOT NULL
                    REFERENCES content_queue(id) ON DELETE RESTRICT,
                attempt_no INTEGER NOT NULL CHECK (attempt_no > 0),
                version INTEGER NOT NULL CHECK (version > 0),
                outcome TEXT NOT NULL CHECK (
                    outcome IN ('owner_confirmed_sent', 'owner_confirmed_not_sent')
                ),
                destination TEXT NOT NULL CHECK (length(trim(destination)) BETWEEN 1 AND 255),
                telegram_message_id TEXT,
                error_type TEXT,
                confirmed_by INTEGER NOT NULL CHECK (confirmed_by > 0),
                confirmed_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (content_queue_id, attempt_no),
                CHECK (
                    (outcome = 'owner_confirmed_sent' AND telegram_message_id IS NOT NULL)
                    OR
                    (outcome = 'owner_confirmed_not_sent' AND telegram_message_id IS NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_content_publication_history_owner ON content_publication_attempt_history(confirmed_by, confirmed_at DESC)",
        ),
    ),
)


TELEGRAM_MANBALAR_BLUEPRINTI = (
    ("SRC-01", "SkillSwap (Asosiy kanal)", "Umumiy ta'lim va kurslar bazasi", "COURSE_INGEST", "Foydalanuvchi so'roviga ko'ra kerakli kurslarni topish va tahlil qilish (G-16)"),
    ("SRC-02", "Visalab (by SkillSwap)", "Viza darsliklari (Shengen, Germaniya, AQSH)", "COURSE_INGEST", "Viza talablari va hujjatlar ro'yxatini tizimlashtirish (G-18)"),
    ("SRC-03", "Bookmap", "Trading (Order Flow / Likvidlik)", "MONITOR_NEWS", "Yangilik va yangilanishlarni darhol xabar qilish (G-20)"),
    ("SRC-04", "Trading Ikromjon Obidjanov", "Trading tahlil va bozor sharhlari", "MONITOR_NEWS", "Muhim bozor sharhlari va signallarni kuzatish (G-22)"),
    ("SRC-05", "Volume Trader & VBS|Delta Trading", "Volume va Delta tahlil", "MONITOR_NEWS", "Hajm tahliliga oid keyslarni yig'ish (G-23)"),
    ("SRC-06", "Invaluable Hub", "Xalqaro grantlar, o'qish va ish dasturlari", "MONITOR_NEWS", "Chet elda o'qish/ish dasturlari chiqsa darhol xabar berish va hujjat topshirishga tayyorlash (G-24)"),
    ("SRC-07", "Davronbek Turdiyev", "Xotira, miya va shaxsiy samaradorlik", "MONITOR_NEWS", "Yangi kognitiv usullarni o'rganish va qo'llash (G-25)"),
    ("SRC-08", "Kanal dlya aytishnikov", "IT va dasturlash yangiliklari", "MONITOR_NEWS", "Texnologik yangiliklardan xabardor qilish (G-26)"),
    ("SRC-09", "All tekin kiberxavfsizlik", "Kiberxavfsizlik resurslari", "MONITOR_NEWS", "Xavfsizlik vositalari va yangiliklarini kuzatish (G-27)"),
    ("SRC-10", "Levsha admission 2026 (by SkillSwap)", "Universitet/Admission darsliklari", "CONDITIONAL_COURSE", "Yangiliklarni kuzatish; zarur bo'lsa kursni to'liq o'rganish (G-28)"),
    ("SRC-11", "Haydovchilik guvohnomasi (by SkillSwap)", "YHQ va haydovchilik kursi", "COURSE_INGEST", "Imtihonga tayyorlanish uchun darsliklarni o'zlashtirish (G-29)"),
    ("SRC-12", "Proweb (by SkillSwap)", "Web dasturlash kurslari", "CONDITIONAL_COURSE", "Kerakli texnologik modullarni saralash (G-30)"),
    ("SRC-13", "Trucking courses", "Logistika va yuk tashish", "COURSE_INGEST", "Logistika darsliklarini o'zlashtirish (G-31)"),
    ("SRC-14", "Davronbek Turdiyev Bonuses", "Qo'shimcha kognitiv darsliklar", "CONDITIONAL_COURSE", "Yangiliklarni kuzatish va zarur kurslarni o'rganish (G-32)"),
    ("SRC-15", "Super miya next level", "Miya faoliyati va xotira kursi", "CONDITIONAL_COURSE", "Xotira texnikalarini o'zlashtirish (G-33)"),
    ("SRC-16", "Cisco tarmoq darslari (by SkillSwap)", "Kompyuter tarmoqlari (Networking)", "CONDITIONAL_COURSE", "Tarmoq asoslari va kiberxavfsizlik uchun o'rganish (G-34)"),
    ("SRC-17", "Learn German (by SkillSwap)", "Nemis tili darsliklari", "COURSE_INGEST", "Work and Travel 2027 uchun nemis tilini o'rganish (G-35)"),
    ("SRC-18", "Najot Ta'lim (by SkillSwap)", "IT va zamonaviy kasblar kurslari", "CONDITIONAL_COURSE", "Zarur bo'lgan darslik modullarini o'zlashtirish (G-36)"),
)

TELEGRAM_CONTENT_LICENSE_URL = "https://telegram.org/tos/content-licensing"


def _sqlite_xatosini_tarjima_qilish(xato):
    matn = str(xato).lower()
    if "locked" in matn or "busy" in matn:
        raise DatabaseLockedError(
            "Ma'lumotlar bazasi hozir band. Bir necha soniyadan keyin qayta urinib ko'ring."
        ) from xato
    if any(ibora in matn for ibora in ("unable to open database file", "readonly", "permission denied")):
        raise DatabasePathError(
            "Baza faylini ochib yoki yozib bo'lmadi. data papkasi va disk ruxsatini tekshiring."
        ) from xato
    if isinstance(xato, sqlite3.IntegrityError):
        raise DatabaseConstraintError(
            "Kiritilgan ma'lumotlar jadval qoidalariga mos kelmadi. Qiymatlarni tekshiring."
        ) from xato
    raise DatabaseOperationError(
        "Ma'lumotlar bazasi amalini bajarib bo'lmadi. Qayta urinib ko'ring."
    ) from xato


@contextmanager
def connection_manager(db_path=DB_PATH):
    """Ulanishni ochadi, tranzaksiyani yakunlaydi va ulanishni yopadi."""
    conn = None
    try:
        db_path = os.fspath(db_path)
        papka = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(papka, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=ULANISH_VAQTI)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {KUTISH_VAQTI_MS}")
        try:
            with conn:
                yield conn
        except sqlite3.Error as xato:
            _sqlite_xatosini_tarjima_qilish(xato)
    except DatabaseError:
        raise
    except (OSError, TypeError, ValueError) as xato:
        raise DatabasePathError(
            "Baza fayli manziliga kira olmadim. data papkasi va disk ruxsatini tekshiring."
        ) from xato
    except sqlite3.Error as xato:
        _sqlite_xatosini_tarjima_qilish(xato)
    finally:
        if conn is not None:
            conn.close()


def initialize_database(db_path=DB_PATH):
    """Bazaviy sxemani va versiyalangan, takror bajariladigan migratsiyalarni qo'llaydi."""
    with connection_manager(db_path) as conn:
        for sql in SXEMA_SOZLAMALARI:
            conn.execute(sql)
        conn.execute(MIGRATSIYA_JADVALI_SQL)
        conn.commit()
        for version, nom, sql_bolaklari in AKADEMIK_MIGRATSIYALAR:
            bor = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if bor is not None:
                continue
            conn.execute("BEGIN IMMEDIATE")
            bor = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if bor is not None:
                continue
            for sql in sql_bolaklari:
                conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
                (version, nom),
            )
            conn.commit()
        _telegram_manbalarini_boshlangich_kiritish(conn)


def _telegram_manbalarini_boshlangich_kiritish(conn):
    """Blueprintdagi manbalarni havolasiz va faqat katalog holatida kiritadi."""
    bugun = date.today().isoformat()
    conn.executemany(
        """
        INSERT INTO channels_registry (
            source_code, name, area, monitoring_mode, goal_rule,
            original_url, url_status, status, platform_permission_status,
            platform_permission_source, content_permission_status,
            content_permission_source, acquisition_method, verified_on
        ) VALUES (?, ?, ?, ?, ?, NULL, 'unresolved', 'catalog_only', 'unknown',
                  ?, 'unknown', NULL, NULL, ?)
        ON CONFLICT(source_code) DO NOTHING
        """,
        [
            (*qator, TELEGRAM_CONTENT_LICENSE_URL, bugun)
            for qator in TELEGRAM_MANBALAR_BLUEPRINTI
        ],
    )


def _router_idni_tekshirish(qiymat, nom):
    if not isinstance(qiymat, str) or not re.fullmatch(r"[0-9a-f]{32}", qiymat):
        raise ValueError(f"{nom} 32 kichik o'n oltilik belgidan iborat bo'lishi kerak.")
    return qiymat


def _musbat_butun_sonni_tekshirish(qiymat, nom, nolga_ruxsat=False):
    eng_kam = 0 if nolga_ruxsat else 1
    if isinstance(qiymat, bool) or not isinstance(qiymat, int) or qiymat < eng_kam:
        raise ValueError(f"{nom} manfiy bo'lmagan butun son bo'lishi kerak.")
    return qiymat


def record_llm_usage(
    *, request_id, attempt_number, provider, model, task_type, request_type,
    latency_ms, input_tokens=None, output_tokens=None, estimated_cost_usd=None,
    status="success", error_code=None, db_path=DB_PATH,
):
    """So'rov matni va kalitni saqlamasdan provayder sarf metama'lumotini yozadi."""
    request_id = _router_idni_tekshirish(request_id, "AI so'rov raqami")
    attempt_id = uuid.uuid4().hex
    attempt_number = _musbat_butun_sonni_tekshirish(attempt_number, "AI urinish raqami")
    if provider not in {"gemini", "openai", "manual_import"}:
        raise ValueError("AI provayderi noto'g'ri.")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", model.strip()):
        raise ValueError("AI model nomi noto'g'ri.")
    model = model.strip()
    if not isinstance(task_type, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", task_type):
        raise ValueError("AI vazifa turi noto'g'ri.")
    if request_type not in {"text", "image", "pdf", "audio", "video"}:
        raise ValueError("AI so'rov turi noto'g'ri.")
    latency_ms = _musbat_butun_sonni_tekshirish(latency_ms, "AI javob vaqti", nolga_ruxsat=True)
    if status not in {"success", "failure", "manual_import"}:
        raise ValueError("AI sarf qaydi holati noto'g'ri.")
    if status == "manual_import" and provider != "manual_import":
        raise ValueError("Qo'lda import holatida manual_import provayderi kerak.")
    if status != "manual_import" and provider == "manual_import":
        raise ValueError("Qo'lda import provayderi uchun alohida holat kerak.")

    def _ixtiyoriy_sarf(qiymat, nom):
        if qiymat is None:
            return None
        return _musbat_butun_sonni_tekshirish(qiymat, nom, nolga_ruxsat=True)

    input_tokens = _ixtiyoriy_sarf(input_tokens, "Kirish tokenlari")
    output_tokens = _ixtiyoriy_sarf(output_tokens, "Chiqish tokenlari")
    if estimated_cost_usd is not None:
        if (
            isinstance(estimated_cost_usd, bool)
            or not isinstance(estimated_cost_usd, (int, float))
            or not math.isfinite(estimated_cost_usd)
            or estimated_cost_usd < 0
        ):
            raise ValueError("AI taxminiy xarajati manfiy bo'lmasligi kerak.")
        estimated_cost_usd = float(estimated_cost_usd)
    if error_code is not None:
        if not isinstance(error_code, str):
            raise ValueError("AI xato kodi matn bo'lishi kerak.")
        error_code = re.sub(r"[^A-Z0-9_]", "_", error_code.upper())[:40].strip("_")
        error_code = error_code or "PROVIDER_ERROR"

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO llm_usage_log (
                attempt_id, request_id, attempt_number, provider, model,
                task_type, request_type, latency_ms, input_tokens, output_tokens,
                estimated_cost_usd, status, error_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id, request_id, attempt_number, provider, model,
                task_type, request_type, latency_ms, input_tokens, output_tokens,
                estimated_cost_usd, status, error_code,
            ),
        )
    return attempt_id


def get_llm_usage_logs(request_id=None, limit=100, db_path=DB_PATH):
    """Sarflar jurnalini qaytaradi; unda so'rov matni yoki API kaliti saqlanmaydi."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("AI sarf qaydlari soni 1 dan 1000 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if request_id is not None:
            request_id = _router_idni_tekshirish(request_id, "AI so'rov raqami")
            qatorlar = conn.execute(
                """
                SELECT attempt_id, request_id, attempt_number, provider, model,
                       task_type, request_type, latency_ms, input_tokens,
                       output_tokens, estimated_cost_usd, status, error_code,
                       created_at
                FROM llm_usage_log WHERE request_id = ?
                ORDER BY attempt_number, created_at LIMIT ?
                """,
                (request_id, limit),
            ).fetchall()
        else:
            qatorlar = conn.execute(
                """
                SELECT attempt_id, request_id, attempt_number, provider, model,
                       task_type, request_type, latency_ms, input_tokens,
                       output_tokens, estimated_cost_usd, status, error_code,
                       created_at
                FROM llm_usage_log ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(qator) for qator in qatorlar]


def create_document_note_entry(
    entry_id,
    source_chat_id,
    source_message_id,
    source_type,
    source_text,
    draft_text,
    unclear_segments=(),
    document_id=None,
    db_path=DB_PATH,
):
    """Telegram manba xabariga bog'langan tasdiq kutayotgan qayd qoralamasini yaratadi."""
    entry_id = _matnni_tekshirish(entry_id, "Yozuv raqami")
    if not re.fullmatch(r"[0-9a-f]{32}", entry_id):
        raise ValueError("Yozuv raqami ichki 32 belgili shaklda bo'lishi kerak.")
    if isinstance(source_chat_id, bool) or not isinstance(source_chat_id, int):
        raise ValueError("Manba chat raqami butun son bo'lishi kerak.")
    if (
        isinstance(source_message_id, bool)
        or not isinstance(source_message_id, int)
        or source_message_id < 1
    ):
        raise ValueError("Manba xabar raqami musbat butun son bo'lishi kerak.")
    if source_type not in {"text", "voice"}:
        raise ValueError("Manba turi matn yoki ovoz bo'lishi kerak.")
    source_text = _matnni_tekshirish(source_text, "Manba matni")
    draft_text = _matnni_tekshirish(draft_text, "Qoralama matni")
    if not isinstance(unclear_segments, (list, tuple)) or any(
        not isinstance(qism, str) or not qism.strip() or len(qism) > 250
        for qism in unclear_segments
    ):
        raise ValueError("Noaniq ovoz bo'laklari ro'yxati noto'g'ri.")
    unclear_segments_json = json.dumps(
        [qism.strip() for qism in unclear_segments], ensure_ascii=False
    )
    if document_id is not None:
        document_id = _matnni_tekshirish(document_id, "Google hujjat ID si")

    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO document_note_entries (
                entry_id, source_chat_id, source_message_id, source_type,
                source_text, draft_text, unclear_segments_json, document_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id, source_chat_id, source_message_id, source_type,
                source_text, draft_text, unclear_segments_json, document_id,
            ),
        )
        qator = conn.execute(
            """
            SELECT * FROM document_note_entries
            WHERE source_chat_id = ? AND source_message_id = ?
            """,
            (source_chat_id, source_message_id),
        ).fetchone()
        if qator is None:
            qator = conn.execute(
                "SELECT * FROM document_note_entries WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
        if qator is None:
            raise DatabaseOperationError("Qayd qoralamasini bazadan qayta o'qib bo'lmadi.")
        return dict(qator)


def get_document_note_entry(entry_id, db_path=DB_PATH):
    """Yozuv raqami bilan Google hujjat qaydini oladi."""
    entry_id = _matnni_tekshirish(entry_id, "Yozuv raqami")
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            "SELECT * FROM document_note_entries WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        return dict(qator) if qator is not None else None


def get_latest_open_document_note(source_chat_id, db_path=DB_PATH):
    """Chatdagi oxirgi tasdiqlanmagan Google hujjat qaydini oladi."""
    if isinstance(source_chat_id, bool) or not isinstance(source_chat_id, int):
        raise ValueError("Manba chat raqami butun son bo'lishi kerak.")
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            """
            SELECT * FROM document_note_entries
            WHERE source_chat_id = ? AND status IN ('draft', 'saving')
            ORDER BY created_at DESC, rowid DESC LIMIT 1
            """,
            (source_chat_id,),
        ).fetchone()
        return dict(qator) if qator is not None else None


def update_document_note_draft(entry_id, draft_text, db_path=DB_PATH):
    """Faqat qoralama holatidagi qayd matnini yangilaydi."""
    entry_id = _matnni_tekshirish(entry_id, "Yozuv raqami")
    draft_text = _matnni_tekshirish(draft_text, "Qoralama matni")
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            UPDATE document_note_entries
            SET draft_text = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE entry_id = ? AND status = 'draft'
            """,
            (draft_text, entry_id),
        )
        qator = conn.execute(
            "SELECT * FROM document_note_entries WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        return dict(qator) if qator is not None else None


def set_document_note_status(entry_id, status, document_url=None, db_path=DB_PATH):
    """Google hujjat qaydining holatini xavfsiz ravishda o'zgartiradi."""
    entry_id = _matnni_tekshirish(entry_id, "Yozuv raqami")
    if status not in {"draft", "saving", "saved", "cancelled"}:
        raise ValueError("Google hujjat qaydi holati noto'g'ri.")
    if document_url is not None:
        document_url = _matnni_tekshirish(document_url, "Hujjat havolasi")
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            UPDATE document_note_entries
            SET status = ?, document_url = COALESCE(?, document_url),
                saved_at = CASE WHEN ? = 'saved' THEN COALESCE(saved_at, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) ELSE saved_at END,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE entry_id = ?
            """,
            (status, document_url, status, entry_id),
        )
        qator = conn.execute(
            "SELECT * FROM document_note_entries WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        return dict(qator) if qator is not None else None


def create_media_ingestion(record, db_path=DB_PATH):
    """Manba material qoralamasini yaratadi yoki dublikat xabardagi mavjudini qaytaradi."""
    if not isinstance(record, dict):
        raise ValueError("Media qoralamasi lug'at ko'rinishida bo'lishi kerak.")
    kerakli = {
        "ingest_id", "source_chat_id", "owner_user_id", "source_message_id",
        "source_type", "source_name", "mime_type", "source_size", "title",
        "subject", "extracted_text", "draft_text", "evidence", "destinations",
        "document_id", "processing_ms",
    }
    if set(record) != kerakli | {"duration_seconds", "page_count"}:
        raise ValueError("Media qoralamasining maydonlari to'liq emas yoki ortiqcha.")
    ingest_id = _matnni_tekshirish(record["ingest_id"], "Yozuv raqami")
    if not re.fullmatch(r"[0-9a-f]{32}", ingest_id):
        raise ValueError("Media yozuv raqami 32 ta kichik lotin belgisi bo'lishi kerak.")
    raqam_maydonlari = ("source_chat_id", "owner_user_id", "source_message_id", "source_size", "processing_ms")
    for kalit in raqam_maydonlari:
        qiymat = record[kalit]
        if isinstance(qiymat, bool) or not isinstance(qiymat, int):
            raise ValueError(f"{kalit} butun son bo'lishi kerak.")
    if record["owner_user_id"] <= 0 or record["source_message_id"] <= 0:
        raise ValueError("Ega va xabar raqami musbat bo'lishi kerak.")
    if record["source_size"] < 0 or record["processing_ms"] < 0:
        raise ValueError("Fayl hajmi va ishlov vaqti manfiy bo'lmasligi kerak.")
    if record["source_type"] not in {"image", "pdf", "video", "transcript"}:
        raise ValueError("Media manbasi turi qo'llab-quvvatlanmaydi.")
    for kalit, chegara, nom in (
        ("source_name", 255, "Manba nomi"), ("mime_type", 120, "Media turi"),
        ("title", 200, "Sarlavha"), ("subject", 200, "Fan yoki topik"),
        ("extracted_text", 10000, "O'qilgan matn"), ("draft_text", 12000, "Konspekt"),
    ):
        qiymat = _matnni_tekshirish(record[kalit], nom)
        if len(qiymat) > chegara:
            raise ValueError(f"{nom} {chegara} belgidan oshmasligi kerak.")
    duration = record["duration_seconds"]
    if duration is not None and (
        isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0
    ):
        raise ValueError("Video davomiyligi musbat son bo'lishi kerak.")
    page_count = record["page_count"]
    if page_count is not None and (
        isinstance(page_count, bool) or not isinstance(page_count, int) or not 1 <= page_count <= 30
    ):
        raise ValueError("PDF sahifalar soni 1 dan 30 gacha bo'lishi kerak.")
    if not isinstance(record["evidence"], list) or len(record["evidence"]) > 20:
        raise ValueError("Manba dalillari ro'yxati noto'g'ri.")
    if not isinstance(record["destinations"], list) or any(
        manzil not in {"docs", "brain", "vault"} for manzil in record["destinations"]
    ):
        raise ValueError("Saqlash manzillari noto'g'ri.")
    document_id = record["document_id"]
    if document_id is not None:
        document_id = _matnni_tekshirish(document_id, "Google hujjat ID si")

    target_status = {manzil: "pending" for manzil in record["destinations"]}
    evidence_json = json.dumps(record["evidence"], ensure_ascii=False)
    destinations_json = json.dumps(record["destinations"], ensure_ascii=False)
    status_json = json.dumps(target_status, ensure_ascii=False)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO media_ingestions (
                ingest_id, source_chat_id, owner_user_id, source_message_id,
                source_type, source_name, mime_type, source_size, duration_seconds,
                page_count, title, subject, extracted_text, draft_text, evidence_json,
                destinations_json, target_status_json, document_id, processing_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ingest_id, record["source_chat_id"], record["owner_user_id"],
                record["source_message_id"], record["source_type"],
                record["source_name"].strip(), record["mime_type"].strip(),
                record["source_size"], duration, page_count, record["title"].strip(),
                record["subject"].strip(), record["extracted_text"].strip(),
                record["draft_text"].strip(), evidence_json, destinations_json,
                status_json, document_id, record["processing_ms"],
            ),
        )
        qator = conn.execute(
            "SELECT * FROM media_ingestions WHERE source_chat_id = ? AND source_message_id = ?",
            (record["source_chat_id"], record["source_message_id"]),
        ).fetchone()
        if qator is None:
            qator = conn.execute(
                "SELECT * FROM media_ingestions WHERE ingest_id = ?", (ingest_id,)
            ).fetchone()
        if qator is None:
            raise DatabaseOperationError("Media qoralamasini bazadan qayta o'qib bo'lmadi.")
        return dict(qator)


def get_media_ingestion(ingest_id, db_path=DB_PATH):
    """Manba qoralamasini doimiy yozuv raqami bilan oladi."""
    ingest_id = _matnni_tekshirish(ingest_id, "Yozuv raqami")
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            "SELECT * FROM media_ingestions WHERE ingest_id = ?", (ingest_id,)
        ).fetchone()
        return dict(qator) if qator is not None else None


def update_media_ingestion(
    ingest_id, *, draft_text=_UNSET, destinations=_UNSET,
    target_statuses=_UNSET, status=_UNSET, db_path=DB_PATH,
):
    """Qoralama, tanlangan manzillar yoki tasdiqlash holatini tranzaksiyada yangilaydi."""
    ingest_id = _matnni_tekshirish(ingest_id, "Yozuv raqami")
    yangilanishlar = []
    qiymatlar = []
    if draft_text is not _UNSET:
        draft_text = _matnni_tekshirish(draft_text, "Konspekt")
        if len(draft_text) > 12000:
            raise ValueError("Konspekt 12000 belgidan oshmasligi kerak.")
        yangilanishlar.append("draft_text = ?")
        qiymatlar.append(draft_text)
    if destinations is not _UNSET:
        if not isinstance(destinations, list) or any(
            manzil not in {"docs", "brain", "vault"} for manzil in destinations
        ) or len(set(destinations)) != len(destinations):
            raise ValueError("Saqlash manzillari noto'g'ri.")
        yangilanishlar.append("destinations_json = ?")
        qiymatlar.append(json.dumps(destinations, ensure_ascii=False))
    if target_statuses is not _UNSET:
        if not isinstance(target_statuses, dict) or any(
            manzil not in {"docs", "brain", "vault"} or holat not in {"pending", "saved", "failed"}
            for manzil, holat in target_statuses.items()
        ):
            raise ValueError("Saqlash manzillarining holati noto'g'ri.")
        yangilanishlar.append("target_status_json = ?")
        qiymatlar.append(json.dumps(target_statuses, ensure_ascii=False))
    if status is not _UNSET:
        if status not in {"draft", "saving", "saved", "cancelled"}:
            raise ValueError("Media qoralamasi holati noto'g'ri.")
        yangilanishlar.append("status = ?")
        qiymatlar.append(status)
        yangilanishlar.append(
            "saved_at = CASE WHEN ? = 'saved' THEN COALESCE(saved_at, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) ELSE saved_at END"
        )
        qiymatlar.append(status)
    if not yangilanishlar:
        return get_media_ingestion(ingest_id, db_path=db_path)
    yangilanishlar.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')")
    qiymatlar.append(ingest_id)
    with connection_manager(db_path) as conn:
        conn.execute(
            f"UPDATE media_ingestions SET {', '.join(yangilanishlar)} WHERE ingest_id = ?",
            qiymatlar,
        )
        qator = conn.execute(
            "SELECT * FROM media_ingestions WHERE ingest_id = ?", (ingest_id,)
        ).fetchone()
        return dict(qator) if qator is not None else None


def cancel_media_ingestion(ingest_id, db_path=DB_PATH):
    """Faqat hali tasdiqlanmagan media qoralamasini bekor qiladi."""
    ingest_id = _matnni_tekshirish(ingest_id, "Yozuv raqami")
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            UPDATE media_ingestions
            SET status = 'cancelled', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE ingest_id = ? AND status = 'draft'
            """,
            (ingest_id,),
        )
        qator = conn.execute(
            "SELECT * FROM media_ingestions WHERE ingest_id = ?", (ingest_id,)
        ).fetchone()
        return dict(qator) if qator is not None else None


def _matnni_tekshirish(qiymat, nom):
    if not isinstance(qiymat, str) or not qiymat.strip():
        raise ValueError(f"{nom} bo'sh bo'lmasligi kerak.")
    return qiymat.strip()


def _sanani_tekshirish(qiymat, nom):
    if qiymat is None:
        return None
    if not isinstance(qiymat, str):
        raise ValueError(f"{nom} YYYY-MM-DD shaklida bo'lishi kerak.")
    try:
        sana = date.fromisoformat(qiymat)
    except ValueError as xato:
        raise ValueError(f"{nom} haqiqiy sana bo'lishi kerak.") from xato
    if sana.isoformat() != qiymat:
        raise ValueError(f"{nom} YYYY-MM-DD shaklida bo'lishi kerak.")
    return qiymat


def _ustuvorlikni_tekshirish(priority):
    if isinstance(priority, bool) or not isinstance(priority, int) or priority not in (1, 2, 3):
        raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")
    return priority


def _holatni_tekshirish(status):
    if status not in ("pending", "done"):
        raise ValueError("Holat faqat pending yoki done bo'lishi mumkin.")
    return status


def _imtihon_bahosini_tekshirish(baho):
    if isinstance(baho, bool) or not isinstance(baho, int) or not 0 <= baho <= 100:
        raise ValueError("O'zlashtirish bahosi 0 dan 100 gacha butun son bo'lishi kerak.")
    return baho


def _normallashtirish(matn):
    return " ".join(matn.casefold().split())


def _takror_vazifani_topish(conn, title, domain, bundan_tashqari_id=None):
    qatorlar = conn.execute(
        "SELECT id, title, domain FROM tasks WHERE status = ?",
        ("pending",),
    ).fetchall()
    title_key = _normallashtirish(title)
    domain_key = _normallashtirish(domain)
    for qator in qatorlar:
        if bundan_tashqari_id is not None and qator["id"] == bundan_tashqari_id:
            continue
        if (
            _normallashtirish(qator["title"]) == title_key
            and _normallashtirish(qator["domain"]) == domain_key
        ):
            return qator
    return None


def add_task(title, domain="Umumiy", priority=2, deadline=None, db_path=DB_PATH):
    initialize_database(db_path)
    title = _matnni_tekshirish(title, "Vazifa nomi")
    domain = "Umumiy" if domain is None else _matnni_tekshirish(domain, "Vazifa sohasi")
    priority = _ustuvorlikni_tekshirish(priority)
    deadline = _sanani_tekshirish(deadline, "Vazifa muddati")

    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _takror_vazifani_topish(conn, title, domain):
            raise DatabaseConstraintError(
                "Shu nom va sohada bajarilmagan vazifa bor. Avval mavjud vazifani tekshiring."
            )
        cursor = conn.execute(
            "INSERT INTO tasks (title, domain, priority, deadline) VALUES (?, ?, ?, ?)",
            (title, domain, priority, deadline),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def get_tasks(status=None, db_path=DB_PATH, domain=None):
    initialize_database(db_path)
    shartlar = []
    qiymatlar = []
    if status is not None:
        _holatni_tekshirish(status)
        shartlar.append("status = ?")
        qiymatlar.append(status)
    if domain is not None:
        domain = _matnni_tekshirish(domain, "Vazifa sohasi")
        shartlar.append("lower(trim(domain)) = lower(?)")
        qiymatlar.append(domain)
    sql = "SELECT * FROM tasks"
    if shartlar:
        sql += " WHERE " + " AND ".join(shartlar)
    sql += " ORDER BY id"
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(qiymatlar)).fetchall()]


def get_task_progress(db_path=DB_PATH):
    """Vazifalarning umumiy, bajarilgan va bajarilmagan sonini qaytaradi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                count(*) AS total,
                coalesce(sum(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done
            FROM tasks
            """
        ).fetchone()

    total = int(row["total"])
    done = int(row["done"])
    pending = total - done
    percent = round(done / total * 100, 1) if total else 0.0
    return {
        "total": total,
        "done": done,
        "pending": pending,
        "percent": percent,
    }


def get_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row is not None else None


def complete_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None
        if oldingi["status"] == "done":
            return dict(oldingi)
        completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            ("done", completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def toggle_task_status(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None
        if oldingi["status"] == "done":
            yangi_holat = "pending"
            completed_at = None
        else:
            yangi_holat = "done"
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            (yangi_holat, completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def update_task(
    task_id,
    title=None,
    domain=None,
    status=None,
    priority=None,
    deadline=_UNSET,
    db_path=DB_PATH,
):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None

        yangi_title = oldingi["title"] if title is None else _matnni_tekshirish(title, "Vazifa nomi")
        yangi_domain = oldingi["domain"] if domain is None else _matnni_tekshirish(domain, "Vazifa sohasi")
        yangi_status = oldingi["status"] if status is None else _holatni_tekshirish(status)
        yangi_priority = oldingi["priority"] if priority is None else _ustuvorlikni_tekshirish(priority)
        yangi_deadline = oldingi["deadline"] if deadline is _UNSET else _sanani_tekshirish(deadline, "Vazifa muddati")

        if yangi_status == "pending" and _takror_vazifani_topish(
            conn, yangi_title, yangi_domain, bundan_tashqari_id=task_id
        ):
            raise DatabaseConstraintError(
                "Shu nom va sohada bajarilmagan vazifa bor. Avval mavjud vazifani tekshiring."
            )

        if yangi_status == "done":
            completed_at = oldingi["completed_at"] or datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"
            ).replace("+00:00", "Z")
        else:
            completed_at = None

        conn.execute(
            """
            UPDATE tasks
            SET title = ?, domain = ?, status = ?, priority = ?,
                deadline = ?, completed_at = ?
            WHERE id = ?
            """,
            (yangi_title, yangi_domain, yangi_status, yangi_priority, yangi_deadline, completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def delete_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return dict(row)


_AKADEMIK_VAQT_SHAKLI = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


def _akademik_idni_tekshirish(yozuv_id, nom="ID"):
    if isinstance(yozuv_id, bool) or not isinstance(yozuv_id, int) or yozuv_id < 1:
        raise ValueError(f"{nom} musbat butun son bo'lishi kerak.")
    return yozuv_id


def _akademik_vaqtni_tekshirish(qiymat, nom, ixtiyoriy=False):
    if qiymat is None and ixtiyoriy:
        return None
    if not isinstance(qiymat, str) or not _AKADEMIK_VAQT_SHAKLI.fullmatch(qiymat):
        raise ValueError(f"{nom} HH:MM shaklida bo'lishi kerak.")
    return qiymat


def _ixtiyoriy_matnni_tekshirish(qiymat, nom):
    if qiymat is None:
        return None
    if not isinstance(qiymat, str):
        raise ValueError(f"{nom} matn bo'lishi kerak.")
    qiymat = qiymat.strip()
    return qiymat or None


def _akademik_holatni_tekshirish(holat):
    if holat not in ("pending", "done"):
        raise ValueError("Holat pending yoki done bo'lishi kerak.")
    return holat


def add_class_schedule(
    weekday,
    start_time,
    end_time,
    subject,
    lesson_type,
    room=None,
    valid_from=None,
    valid_until=None,
    source="manual",
    db_path=DB_PATH,
):
    """Hafta kunidagi darsni qo'shadi; hafta kuni 1 dushanbadan boshlanadi."""
    if isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
        raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
    start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
    end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
    if start_time >= end_time:
        raise ValueError("Dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
    subject = _matnni_tekshirish(subject, "Fan nomi")
    lesson_type = _matnni_tekshirish(lesson_type, "Dars turi")
    room = _ixtiyoriy_matnni_tekshirish(room, "Xona")
    valid_from = _sanani_tekshirish(valid_from or _bugungi_sana_toshkent(), "Amal qilish boshlanish sanasi")
    valid_until = _sanani_tekshirish(valid_until, "Amal qilish tugash sanasi")
    if valid_until and valid_from > valid_until:
        raise ValueError("Amal qilish tugash sanasi boshlanish sanasidan oldin bo'lmasligi kerak.")
    source = _matnni_tekshirish(source, "Manba")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO class_schedule (
                weekday, start_time, end_time, subject, lesson_type, room,
                valid_from, valid_until, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (weekday, start_time, end_time, subject, lesson_type, room,
             valid_from, valid_until, source),
        )
        row = conn.execute(
            "SELECT * FROM class_schedule WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_class_schedule(weekday=None, on_date=None, db_path=DB_PATH):
    """Berilgan mahalliy sana uchun darslarni boshlanish vaqtida tartiblaydi."""
    on_date = _sanani_tekshirish(on_date or _bugungi_sana_toshkent(), "Jadval sanasi")
    sana_kuni = date.fromisoformat(on_date).isoweekday()
    if weekday is None:
        weekday = sana_kuni
    elif isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
        raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
    elif weekday != sana_kuni:
        raise ValueError("Hafta kuni ko'rsatilgan sanaga mos kelishi kerak.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM class_schedule
            WHERE weekday = ? AND valid_from <= ?
              AND (valid_until IS NULL OR valid_until >= ?)
            ORDER BY start_time, end_time, id
            """,
            (weekday, on_date, on_date),
        ).fetchall()
        return [dict(row) for row in rows]


def get_class_schedule_item(class_id, db_path=DB_PATH):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        return dict(row) if row is not None else None


def update_class_schedule(
    class_id,
    weekday=_UNSET,
    start_time=_UNSET,
    end_time=_UNSET,
    subject=_UNSET,
    lesson_type=_UNSET,
    room=_UNSET,
    valid_from=_UNSET,
    valid_until=_UNSET,
    source=_UNSET,
    db_path=DB_PATH,
):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        if old is None:
            return None
        weekday = old["weekday"] if weekday is _UNSET else weekday
        start_time = old["start_time"] if start_time is _UNSET else start_time
        end_time = old["end_time"] if end_time is _UNSET else end_time
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        lesson_type = old["lesson_type"] if lesson_type is _UNSET else _matnni_tekshirish(lesson_type, "Dars turi")
        room = old["room"] if room is _UNSET else _ixtiyoriy_matnni_tekshirish(room, "Xona")
        valid_from = old["valid_from"] if valid_from is _UNSET else valid_from
        valid_until = old["valid_until"] if valid_until is _UNSET else valid_until
        source = old["source"] if source is _UNSET else _matnni_tekshirish(source, "Manba")
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
            raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
        start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
        end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
        if start_time >= end_time:
            raise ValueError("Dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
        valid_from = _sanani_tekshirish(valid_from, "Amal qilish boshlanish sanasi")
        if valid_from is None:
            raise ValueError("Amal qilish boshlanish sanasi bo'sh bo'lmasligi kerak.")
        valid_until = _sanani_tekshirish(valid_until, "Amal qilish tugash sanasi")
        if valid_until and valid_from > valid_until:
            raise ValueError("Amal qilish tugash sanasi boshlanish sanasidan oldin bo'lmasligi kerak.")
        conn.execute(
            """
            UPDATE class_schedule SET weekday = ?, start_time = ?, end_time = ?,
                subject = ?, lesson_type = ?, room = ?, valid_from = ?,
                valid_until = ?, source = ? WHERE id = ?
            """,
            (weekday, start_time, end_time, subject, lesson_type, room,
             valid_from, valid_until, source, class_id),
        )
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        return dict(row)


def delete_class_schedule(class_id, db_path=DB_PATH):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM class_schedule WHERE id = ?", (class_id,))
        return dict(row)


def import_academic_records(
    source_key,
    source_name,
    source_format,
    schedule,
    deadlines,
    db_path=DB_PATH,
):
    """Barcha tekshirilgan import qatorlarini bitta tranzaksiyada yangilaydi."""
    source_key = _matnni_tekshirish(source_key, "Manba kaliti")
    source_name = _matnni_tekshirish(source_name, "Manba nomi")
    source_format = _matnni_tekshirish(source_format, "Manba formati")
    schedule = list(schedule)
    deadlines = list(deadlines)

    for dars in schedule:
        dars["weekday"] = dars.get("weekday")
        if isinstance(dars["weekday"], bool) or not isinstance(dars["weekday"], int) or not 1 <= dars["weekday"] <= 7:
            raise ValueError("Importdagi hafta kuni 1 dan 7 gacha bo'lishi kerak.")
        dars["start_time"] = _akademik_vaqtni_tekshirish(dars.get("start_time"), "Boshlanish vaqti")
        dars["end_time"] = _akademik_vaqtni_tekshirish(dars.get("end_time"), "Tugash vaqti")
        if dars["start_time"] >= dars["end_time"]:
            raise ValueError("Importdagi dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
        dars["subject"] = _matnni_tekshirish(dars.get("subject"), "Fan nomi")
        dars["lesson_type"] = _matnni_tekshirish(dars.get("lesson_type"), "Dars turi")
        dars["room"] = _ixtiyoriy_matnni_tekshirish(dars.get("room"), "Xona")
        dars["valid_from"] = _sanani_tekshirish(dars.get("valid_from"), "Amal qilish boshlanish sanasi")
        dars["valid_until"] = _sanani_tekshirish(dars.get("valid_until"), "Amal qilish tugash sanasi")
        if dars["valid_from"] is None:
            raise ValueError("Importdagi amal qilish boshlanish sanasi bo'sh bo'lmasligi kerak.")
        if dars["valid_until"] and dars["valid_from"] > dars["valid_until"]:
            raise ValueError("Importdagi amal qilish sanalari mos emas.")
        dars["source_record_key"] = _matnni_tekshirish(dars.get("source_record_key"), "Manba yozuvi kaliti")

    for muddat in deadlines:
        muddat["subject"] = _matnni_tekshirish(muddat.get("subject"), "Fan nomi")
        muddat["title"] = _matnni_tekshirish(muddat.get("title"), "Topshiriq nomi")
        muddat["due_date"] = _sanani_tekshirish(muddat.get("due_date"), "Muddat sanasi")
        if muddat["due_date"] is None:
            raise ValueError("Importdagi topshiriq sanasi bo'sh bo'lmasligi kerak.")
        muddat["due_time"] = _akademik_vaqtni_tekshirish(
            muddat.get("due_time"), "Muddat vaqti", ixtiyoriy=True
        )
        muddat["source_record_key"] = _matnni_tekshirish(
            muddat.get("source_record_key"), "Manba yozuvi kaliti"
        )

    kalitlar = [
        ("dars", qator["source_record_key"]) for qator in schedule
    ] + [
        ("muddat", qator["source_record_key"]) for qator in deadlines
    ]
    if len(kalitlar) != len(set(kalitlar)):
        raise ValueError("Import ichida takrorlangan manba yozuvi kaliti bor.")

    natija = {
        "schedule_added": 0,
        "schedule_updated": 0,
        "schedule_unchanged": 0,
        "deadlines_added": 0,
        "deadlines_updated": 0,
        "deadlines_unchanged": 0,
    }
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        for dars in schedule:
            manba_qatori = conn.execute(
                """
                SELECT * FROM class_schedule
                WHERE source_key = ? AND source_record_key = ?
                """,
                (source_key, dars["source_record_key"]),
            ).fetchone()
            maydonlar = (
                dars["weekday"], dars["start_time"], dars["end_time"],
                dars["subject"], dars["lesson_type"], dars["room"],
                dars["valid_from"], dars["valid_until"], source_name,
            )
            if manba_qatori is None:
                conn.execute(
                    """
                    INSERT INTO class_schedule (
                        weekday, start_time, end_time, subject, lesson_type, room,
                        valid_from, valid_until, source, source_key, source_record_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*maydonlar, source_key, dars["source_record_key"]),
                )
                natija["schedule_added"] += 1
            elif maydonlar == tuple(
                manba_qatori[k] for k in (
                    "weekday", "start_time", "end_time", "subject", "lesson_type",
                    "room", "valid_from", "valid_until", "source",
                )
            ):
                natija["schedule_unchanged"] += 1
            else:
                conn.execute(
                    """
                    UPDATE class_schedule SET weekday = ?, start_time = ?,
                        end_time = ?, subject = ?, lesson_type = ?, room = ?,
                        valid_from = ?, valid_until = ?, source = ?
                    WHERE id = ?
                    """,
                    (*maydonlar, manba_qatori["id"]),
                )
                natija["schedule_updated"] += 1

        for muddat in deadlines:
            manba_qatori = conn.execute(
                """
                SELECT * FROM academic_deadlines
                WHERE source_key = ? AND source_record_key = ?
                """,
                (source_key, muddat["source_record_key"]),
            ).fetchone()
            maydonlar = (
                muddat["subject"], muddat["title"], muddat["due_date"],
                muddat["due_time"], source_name,
            )
            if manba_qatori is None:
                conn.execute(
                    """
                    INSERT INTO academic_deadlines (
                        subject, title, due_date, due_time, source,
                        source_key, source_record_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*maydonlar, source_key, muddat["source_record_key"]),
                )
                natija["deadlines_added"] += 1
            elif maydonlar == tuple(
                manba_qatori[k] for k in (
                    "subject", "title", "due_date", "due_time", "source",
                )
            ):
                natija["deadlines_unchanged"] += 1
            else:
                conn.execute(
                    """
                    UPDATE academic_deadlines SET subject = ?, title = ?,
                        due_date = ?, due_time = ?, source = ?
                    WHERE id = ?
                    """,
                    (*maydonlar, manba_qatori["id"]),
                )
                natija["deadlines_updated"] += 1

        oxirgi_sync = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            """
            INSERT INTO academic_sync_state (
                source_key, source_name, source_format, last_success_at,
                schedule_added, schedule_updated, schedule_unchanged,
                deadlines_added, deadlines_updated, deadlines_unchanged
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                source_name = excluded.source_name,
                source_format = excluded.source_format,
                last_success_at = excluded.last_success_at,
                schedule_added = excluded.schedule_added,
                schedule_updated = excluded.schedule_updated,
                schedule_unchanged = excluded.schedule_unchanged,
                deadlines_added = excluded.deadlines_added,
                deadlines_updated = excluded.deadlines_updated,
                deadlines_unchanged = excluded.deadlines_unchanged
            """,
            (
                source_key, source_name, source_format, oxirgi_sync,
                natija["schedule_added"], natija["schedule_updated"],
                natija["schedule_unchanged"], natija["deadlines_added"],
                natija["deadlines_updated"], natija["deadlines_unchanged"],
            ),
        )
        natija["source_key"] = source_key
        natija["source_name"] = source_name
        natija["source_format"] = source_format
        natija["last_success_at"] = oxirgi_sync
        natija["live_check_status"] = "not_tested"
        return natija


def get_latest_academic_sync(db_path=DB_PATH):
    """Eng oxirgi muvaffaqiyatli akademik import holatini oladi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            """
            SELECT * FROM academic_sync_state
            ORDER BY last_success_at DESC, source_key
            LIMIT 1
            """
        ).fetchone()
        return dict(qator) if qator is not None else None


def set_academic_live_check_status(source_key, status, db_path=DB_PATH):
    """Saqlangan jadval manbasining jonli ulanish holatini yangilaydi."""
    source_key = _matnni_tekshirish(source_key, "Manba kaliti")
    if status not in {"not_tested", "verified", "failed"}:
        raise ValueError("Jonli tekshiruv holati not_tested, verified yoki failed bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "UPDATE academic_sync_state SET live_check_status = ? WHERE source_key = ?",
            (status, source_key),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM academic_sync_state WHERE source_key = ?", (source_key,)
        ).fetchone()
        return dict(row)


def add_academic_deadline(
    subject, title, due_date, due_time=None, source="manual", db_path=DB_PATH
):
    subject = _matnni_tekshirish(subject, "Fan nomi")
    title = _matnni_tekshirish(title, "Topshiriq nomi")
    due_date = _sanani_tekshirish(due_date, "Muddat sanasi")
    if due_date is None:
        raise ValueError("Muddat sanasi bo'sh bo'lmasligi kerak.")
    due_time = _akademik_vaqtni_tekshirish(due_time, "Muddat vaqti", ixtiyoriy=True)
    source = _matnni_tekshirish(source, "Manba")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO academic_deadlines (subject, title, due_date, due_time, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (subject, title, due_date, due_time, source),
        )
        row = conn.execute(
            "SELECT * FROM academic_deadlines WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_academic_deadlines(status="pending", start_date=None, end_date=None, db_path=DB_PATH):
    if status is not None:
        _akademik_holatni_tekshirish(status)
    start_date = _sanani_tekshirish(start_date, "Boshlanish sanasi")
    end_date = _sanani_tekshirish(end_date, "Tugash sanasi")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")
    filters = []
    values = []
    if status is not None:
        filters.append("status = ?")
        values.append(status)
    if start_date:
        filters.append("due_date >= ?")
        values.append(start_date)
    if end_date:
        filters.append("due_date <= ?")
        values.append(end_date)
    sql = "SELECT * FROM academic_deadlines"
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    sql += " ORDER BY due_date, CASE WHEN due_time IS NULL THEN 1 ELSE 0 END, due_time, id"
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(values)).fetchall()]


def get_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row) if row is not None else None


def update_academic_deadline(
    deadline_id,
    subject=_UNSET,
    title=_UNSET,
    due_date=_UNSET,
    due_time=_UNSET,
    source=_UNSET,
    status=_UNSET,
    db_path=DB_PATH,
):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if old is None:
            return None
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        title = old["title"] if title is _UNSET else _matnni_tekshirish(title, "Topshiriq nomi")
        due_date = old["due_date"] if due_date is _UNSET else _sanani_tekshirish(due_date, "Muddat sanasi")
        if due_date is None:
            raise ValueError("Muddat sanasi bo'sh bo'lmasligi kerak.")
        due_time = old["due_time"] if due_time is _UNSET else _akademik_vaqtni_tekshirish(due_time, "Muddat vaqti", ixtiyoriy=True)
        source = old["source"] if source is _UNSET else _matnni_tekshirish(source, "Manba")
        status = old["status"] if status is _UNSET else _akademik_holatni_tekshirish(status)
        completed_at = old["completed_at"]
        if status == "done" and completed_at is None:
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        elif status == "pending":
            completed_at = None
        conn.execute(
            """
            UPDATE academic_deadlines SET subject = ?, title = ?, due_date = ?,
                due_time = ?, source = ?, status = ?, completed_at = ? WHERE id = ?
            """,
            (subject, title, due_date, due_time, source, status, completed_at, deadline_id),
        )
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row)


def complete_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if old is None:
            return None
        if old["status"] == "pending":
            conn.execute(
                "UPDATE academic_deadlines SET status = 'done', completed_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), deadline_id),
            )
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row)


def delete_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM academic_deadlines WHERE id = ?", (deadline_id,))
        return dict(row)


def add_exam_prep_item(
    subject, topic, target_date=None, planned_minutes=30,
    academic_deadline_id=None, notes=None, db_path=DB_PATH,
    mastery_score=0, exam_date=None,
):
    subject = _matnni_tekshirish(subject, "Fan nomi")
    topic = _matnni_tekshirish(topic, "Tayyorlanish mavzusi")
    exam_date = _sanani_tekshirish(exam_date if exam_date is not None else target_date, "Imtihon sanasi")
    mastery_score = _imtihon_bahosini_tekshirish(mastery_score)
    if isinstance(planned_minutes, bool) or not isinstance(planned_minutes, int) or not 1 <= planned_minutes <= 1440:
        raise ValueError("Tayyorlanish vaqti 1 dan 1440 daqiqagacha butun son bo'lishi kerak.")
    if academic_deadline_id is not None:
        academic_deadline_id = _akademik_idni_tekshirish(academic_deadline_id, "Muddat ID raqami")
    notes = _ixtiyoriy_matnni_tekshirish(notes, "Izoh")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO exam_prep_items (
                subject, topic, target_date, exam_date, mastery_score,
                planned_minutes, academic_deadline_id, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (subject, topic, exam_date, exam_date, mastery_score,
             planned_minutes, academic_deadline_id, notes),
        )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def get_exam_prep_items(status="pending", db_path=DB_PATH):
    if status is not None:
        _akademik_holatni_tekshirish(status)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if status is None:
            rows = conn.execute(
                "SELECT * FROM exam_prep_items ORDER BY exam_date, id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM exam_prep_items WHERE status = ? ORDER BY exam_date, id",
                (status,),
            ).fetchall()
        return [dict(row) for row in rows]


def update_exam_prep_item(
    item_id,
    subject=_UNSET,
    topic=_UNSET,
    target_date=_UNSET,
    planned_minutes=_UNSET,
    academic_deadline_id=_UNSET,
    notes=_UNSET,
    status=_UNSET,
    db_path=DB_PATH,
    mastery_score=_UNSET,
    exam_date=_UNSET,
):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    if mastery_score is not _UNSET:
        mastery_score = _imtihon_bahosini_tekshirish(mastery_score)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if old is None:
            return None
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        topic = old["topic"] if topic is _UNSET else _matnni_tekshirish(topic, "Tayyorlanish mavzusi")
        if exam_date is not _UNSET:
            exam_date = _sanani_tekshirish(exam_date, "Imtihon sanasi")
        elif target_date is not _UNSET:
            exam_date = _sanani_tekshirish(target_date, "Imtihon sanasi")
        else:
            exam_date = old["exam_date"] or old["target_date"]
        target_date = exam_date
        mastery_score = old["mastery_score"] if mastery_score is _UNSET else mastery_score
        planned_minutes = old["planned_minutes"] if planned_minutes is _UNSET else planned_minutes
        if isinstance(planned_minutes, bool) or not isinstance(planned_minutes, int) or not 1 <= planned_minutes <= 1440:
            raise ValueError("Tayyorlanish vaqti 1 dan 1440 daqiqagacha butun son bo'lishi kerak.")
        academic_deadline_id = old["academic_deadline_id"] if academic_deadline_id is _UNSET else academic_deadline_id
        if academic_deadline_id is not None:
            academic_deadline_id = _akademik_idni_tekshirish(academic_deadline_id, "Muddat ID raqami")
        notes = old["notes"] if notes is _UNSET else _ixtiyoriy_matnni_tekshirish(notes, "Izoh")
        status = old["status"] if status is _UNSET else _akademik_holatni_tekshirish(status)
        completed_at = old["completed_at"]
        if status == "done" and completed_at is None:
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        elif status == "pending":
            completed_at = None
        conn.execute(
            """
            UPDATE exam_prep_items SET subject = ?, topic = ?, target_date = ?,
                exam_date = ?, mastery_score = ?,
                planned_minutes = ?, academic_deadline_id = ?, notes = ?,
                status = ?, completed_at = ? WHERE id = ?
            """,
            (subject, topic, target_date, exam_date, mastery_score, planned_minutes, academic_deadline_id,
             notes, status, completed_at, item_id),
        )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row)


def complete_exam_prep_item(item_id, db_path=DB_PATH):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if old is None:
            return None
        if old["status"] == "pending":
            conn.execute(
                "UPDATE exam_prep_items SET status = 'done', completed_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), item_id),
            )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row)


def delete_exam_prep_item(item_id, db_path=DB_PATH):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM exam_prep_items WHERE id = ?", (item_id,))
        return dict(row)


def add_ai_club_note(topic, content, db_path=DB_PATH):
    """Foydalanuvchi tasdiqlagan AI to'garagi konspektini yangi yozuv qilib saqlaydi."""
    topic = _matnni_tekshirish(topic, "Konspekt mavzusi")
    content = _matnni_tekshirish(content, "Konspekt matni")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "INSERT INTO ai_club_notes (topic, content) VALUES (?, ?)",
            (topic, content),
        )
        row = conn.execute(
            "SELECT * FROM ai_club_notes WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_ai_club_notes(limit=20, db_path=DB_PATH):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Konspektlar soni 1 dan 100 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM ai_club_notes ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def _bilim_tuguni_idni_tekshirish(node_id):
    if isinstance(node_id, bool) or not isinstance(node_id, int) or node_id < 1:
        raise ValueError("Bilim tuguni ID raqami 1 yoki undan katta bo'lishi kerak.")
    return node_id


def _bilim_matn_maydonini_tekshirish(qiymat, nom, eng_katta):
    qiymat = _matnni_tekshirish(qiymat, nom)
    if len(qiymat) > eng_katta:
        raise ValueError(f"{nom} {eng_katta} belgidan oshmasligi kerak.")
    if any(ord(belgi) < 32 and belgi not in "\n\t" for belgi in qiymat):
        raise ValueError(f"{nom} da boshqaruv belgilaridan foydalanmang.")
    return qiymat


def _birinchi_takror_sanasi():
    bugun = date.fromisoformat(_bugungi_sana_toshkent())
    return (bugun + timedelta(days=1)).isoformat()


def add_knowledge_node(name, description, subject, source, db_path=DB_PATH):
    """Tasdiqlangan bilim tugunini FTS5 indeksiga avtomatik kiritadi."""
    name = _bilim_matn_maydonini_tekshirish(name, "Tushuncha nomi", 200)
    description = _bilim_matn_maydonini_tekshirish(description, "Izoh", 8000)
    subject = _bilim_matn_maydonini_tekshirish(subject, "Fan", 200)
    source = _bilim_matn_maydonini_tekshirish(source, "Manba", 500)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO knowledge_nodes (
                name, description, subject, source, next_review_date, review_count
            ) VALUES (?, ?, ?, ?, ?, 0)
            """,
            (name, description, subject, source, _birinchi_takror_sanasi()),
        )
        row = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def add_knowledge_node_idempotent(name, description, subject, source, db_path=DB_PATH):
    """Takror saqlashni yagona manba kaliti bilan oldini oladi."""
    name = _bilim_matn_maydonini_tekshirish(name, "Tushuncha nomi", 200)
    description = _bilim_matn_maydonini_tekshirish(description, "Izoh", 8000)
    subject = _bilim_matn_maydonini_tekshirish(subject, "Fan", 200)
    source = _bilim_matn_maydonini_tekshirish(source, "Manba", 500)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT OR IGNORE INTO knowledge_nodes (
                name, description, subject, source, next_review_date, review_count
            ) VALUES (?, ?, ?, ?, ?, 0)
            """,
            (name, description, subject, source, _birinchi_takror_sanasi()),
        )
        qator = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE name = ? AND subject = ? AND source = ?",
            (name, subject, source),
        ).fetchone()
        if qator is None:
            raise DatabaseOperationError("Bilim tugunini bazadan qayta o'qib bo'lmadi.")
        return dict(qator)


def get_knowledge_node(node_id, db_path=DB_PATH):
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)
        ).fetchone()
        return dict(row) if row is not None else None


def get_knowledge_nodes(limit=20, db_path=DB_PATH):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Bilim tugunlari soni 1 dan 100 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM knowledge_nodes ORDER BY updated_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def update_knowledge_node(
    node_id, name=_UNSET, description=_UNSET, subject=_UNSET, source=_UNSET, db_path=DB_PATH
):
    """Bilim tugunini tahrirlaydi; FTS5 yangilanishini trigger bajaradi."""
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)
        ).fetchone()
        if old is None:
            return None
        yangi = {
            "name": (
                old["name"] if name is _UNSET else
                _bilim_matn_maydonini_tekshirish(name, "Tushuncha nomi", 200)
            ),
            "description": (
                old["description"] if description is _UNSET else
                _bilim_matn_maydonini_tekshirish(description, "Izoh", 8000)
            ),
            "subject": (
                old["subject"] if subject is _UNSET else
                _bilim_matn_maydonini_tekshirish(subject, "Fan", 200)
            ),
            "source": (
                old["source"] if source is _UNSET else
                _bilim_matn_maydonini_tekshirish(source, "Manba", 500)
            ),
        }
        conn.execute(
            """
            UPDATE knowledge_nodes
            SET name = ?, description = ?, subject = ?, source = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ?
            """,
            (yangi["name"], yangi["description"], yangi["subject"], yangi["source"], node_id),
        )
        row = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)
        ).fetchone()
        return dict(row)


def delete_knowledge_node(node_id, db_path=DB_PATH):
    """Bilim tugunini o'chiradi; bog'lanishlar va FTS5 yozuvi trigger bilan tozalanadi."""
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)
        ).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM knowledge_nodes WHERE id = ?", (node_id,))
        return dict(row)


def add_knowledge_edge(source_node_id, target_node_id, relation="aloqa", db_path=DB_PATH):
    """Ikki mavjud bilim tuguni orasida bitta yo'nalishli bog'lanish yaratadi."""
    source_node_id = _bilim_tuguni_idni_tekshirish(source_node_id)
    target_node_id = _bilim_tuguni_idni_tekshirish(target_node_id)
    relation = _bilim_matn_maydonini_tekshirish(relation, "Bog'lanish nomi", 120)
    if source_node_id == target_node_id:
        raise ValueError("Tugunni o'zi bilan bog'lab bo'lmaydi.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        tugunlar = conn.execute(
            "SELECT id FROM knowledge_nodes WHERE id IN (?, ?)",
            (source_node_id, target_node_id),
        ).fetchall()
        if len(tugunlar) != 2:
            return None
        conn.execute(
            """
            INSERT INTO knowledge_edges (source_node_id, target_node_id, relation)
            VALUES (?, ?, ?)
            ON CONFLICT(source_node_id, target_node_id, relation) DO NOTHING
            """,
            (source_node_id, target_node_id, relation),
        )
        row = conn.execute(
            """
            SELECT * FROM knowledge_edges
            WHERE source_node_id = ? AND target_node_id = ? AND relation = ?
            """,
            (source_node_id, target_node_id, relation),
        ).fetchone()
        return dict(row) if row is not None else None


def get_related_knowledge_nodes(node_id, db_path=DB_PATH):
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT other.id, other.name, other.subject, other.source,
                   edge.relation,
                   CASE WHEN edge.source_node_id = ? THEN 'chiquvchi' ELSE 'kiruvchi' END AS yonalish
            FROM knowledge_edges AS edge
            JOIN knowledge_nodes AS other
              ON other.id = CASE
                  WHEN edge.source_node_id = ? THEN edge.target_node_id
                  ELSE edge.source_node_id
              END
            WHERE edge.source_node_id = ? OR edge.target_node_id = ?
            ORDER BY other.subject COLLATE NOCASE, other.name COLLATE NOCASE, edge.id
            """,
            (node_id, node_id, node_id, node_id),
        ).fetchall()
        return [dict(row) for row in rows]


def _fts_qidiruv_ifodasini_yasash(query):
    query = _bilim_matn_maydonini_tekshirish(query, "Qidiruv so'zi", 300)
    sozlar = re.findall(r"[\w]+", query, flags=re.UNICODE)
    if not sozlar:
        raise ValueError("Qidiruv uchun harf yoki raqam kiriting.")
    return " OR ".join(f'"{soz}"' for soz in sozlar)


def search_knowledge_nodes(query, limit=10, db_path=DB_PATH):
    """Tushuncha, izoh, fan va manbani FTS5 orqali izlaydi."""
    fts_ifodasi = _fts_qidiruv_ifodasini_yasash(query)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Qidiruv natijalari soni 1 dan 50 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT node.*, bm25(knowledge_fts) AS qidiruv_bahosi
            FROM knowledge_fts
            JOIN knowledge_nodes AS node ON node.id = knowledge_fts.rowid
            WHERE knowledge_fts MATCH ?
            ORDER BY qidiruv_bahosi, node.id
            LIMIT ?
            """,
            (fts_ifodasi, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def _takrorlash_sanasini_tekshirish(today=None):
    today = today or _bugungi_sana_toshkent()
    sana = _sanani_tekshirish(today, "Takrorlash sanasi")
    if sana is None:
        raise ValueError("Takrorlash sanasi bo'sh bo'lmasligi kerak.")
    return sana


def get_due_knowledge_nodes(limit=3, today=None, db_path=DB_PATH):
    """Bugun yoki undan oldin takrorlanishi kerak bo'lgan ko'pi bilan uch mavzuni oladi."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 3:
        raise ValueError("Bir safarda 1 dan 3 tagacha mavzu olish mumkin.")
    today = _takrorlash_sanasini_tekshirish(today)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM knowledge_nodes
            WHERE next_review_date IS NOT NULL AND next_review_date <= ?
            ORDER BY next_review_date, id
            LIMIT ?
            """,
            (today, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def record_knowledge_review(review_id, node_id, answered_correctly, today=None, db_path=DB_PATH):
    """Javobni, yangi bosqichni va keyingi sanani bitta idempotent tranzaksiyada saqlaydi."""
    if not isinstance(review_id, str) or not re.fullmatch(r"[0-9a-f]{32}", review_id):
        raise ValueError("Takrorlash yozuvi raqami noto'g'ri.")
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    if not isinstance(answered_correctly, bool):
        raise ValueError("Javob natijasi to'g'ri yoki xato deb belgilanadi.")
    today = _takrorlash_sanasini_tekshirish(today)
    today_date = date.fromisoformat(today)

    initialize_database(db_path)
    natija = None
    mantiqiy_xato = None
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old_event = conn.execute(
            "SELECT * FROM knowledge_reviews WHERE review_id = ?",
            (review_id,),
        ).fetchone()
        if old_event is not None:
            if (
                old_event["node_id"] != node_id
                or old_event["answered_correctly"] != int(answered_correctly)
            ):
                mantiqiy_xato = "Bu takrorlash tugmasi boshqa javob uchun oldin ishlatilgan."
            else:
                natija = dict(old_event)
                natija["already_recorded"] = True
        else:
            tugun = conn.execute(
                "SELECT id, review_count, next_review_date FROM knowledge_nodes WHERE id = ?",
                (node_id,),
            ).fetchone()
            if tugun is None:
                mantiqiy_xato = "Takrorlanadigan bilim mavzusi topilmadi."
            else:
                due_date = _sanani_tekshirish(
                    tugun["next_review_date"], "Keyingi takrorlash sanasi"
                )
                if due_date is None or due_date > today:
                    mantiqiy_xato = "Bu mavzuning takrorlash sanasi hali kelmagan."

            if mantiqiy_xato is None:
                if answered_correctly:
                    review_count = tugun["review_count"] + 1
                    interval = {1: 3, 2: 7}.get(review_count, 21)
                else:
                    review_count = 0
                    interval = 1
                next_review_date = (today_date + timedelta(days=interval)).isoformat()

                yangilandi = conn.execute(
                    """
                    UPDATE knowledge_nodes
                    SET review_count = ?, next_review_date = ?,
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ? AND next_review_date <= ?
                    """,
                    (review_count, next_review_date, node_id, today),
                )
                if yangilandi.rowcount != 1:
                    mantiqiy_xato = (
                        "Mavzu boshqa takrorlashda yangilandi. /recall bilan qayta tekshiring."
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO knowledge_reviews (
                            review_id, node_id, answered_correctly, reviewed_on,
                            review_count_after, next_review_date
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            review_id, node_id, int(answered_correctly), today,
                            review_count, next_review_date,
                        ),
                    )
                    event = conn.execute(
                        "SELECT * FROM knowledge_reviews WHERE review_id = ?",
                        (review_id,),
                    ).fetchone()
                    natija = dict(event)
                    natija["already_recorded"] = False

    if mantiqiy_xato is not None:
        raise ValueError(mantiqiy_xato)
    return natija


def _bugungi_sana_toshkent():
    toshkent_vaqti = timezone(timedelta(hours=5))
    return datetime.now(timezone.utc).astimezone(toshkent_vaqti).date().isoformat()


def get_daily_note(note_date=None, db_path=DB_PATH):
    """Berilgan Toshkent sanasidagi kun yakuni qaydini oladi."""
    note_date = _sanani_tekshirish(note_date or _bugungi_sana_toshkent(), "Qayd sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM daily_notes WHERE note_date = ?",
            (note_date,),
        ).fetchone()
        return dict(row) if row is not None else None


def get_daily_notes(start_date=None, end_date=None, db_path=DB_PATH):
    """Haftalik yoki berilgan sana oralig'idagi kunlik qaydlarni oladi."""
    start_date = _sanani_tekshirish(start_date, "Boshlanish sanasi")
    end_date = _sanani_tekshirish(end_date, "Tugash sanasi")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")

    shartlar = []
    qiymatlar = []
    if start_date:
        shartlar.append("note_date >= ?")
        qiymatlar.append(start_date)
    if end_date:
        shartlar.append("note_date <= ?")
        qiymatlar.append(end_date)
    sql = "SELECT * FROM daily_notes"
    if shartlar:
        sql += " WHERE " + " AND ".join(shartlar)
    sql += " ORDER BY note_date"

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(qiymatlar)).fetchall()]


def save_daily_note(content, note_date=None, db_path=DB_PATH):
    """Kun yakuni qaydini saqlaydi yoki shu sanada mavjud qaydni yangilaydi."""
    content = _matnni_tekshirish(content, "Kun yakuni qaydi")
    note_date = _sanani_tekshirish(note_date or _bugungi_sana_toshkent(), "Qayd sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO daily_notes (note_date, content)
            VALUES (?, ?)
            ON CONFLICT(note_date) DO UPDATE SET
                content = excluded.content,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (note_date, content),
        )
        row = conn.execute(
            "SELECT * FROM daily_notes WHERE note_date = ?",
            (note_date,),
        ).fetchone()
        return dict(row)



def _hafta_sanasini_tekshirish(sana, nom):
    sana = _sanani_tekshirish(sana, nom)
    if sana is None:
        raise ValueError(f"{nom} bo'sh bo'lmasligi kerak.")
    return sana


def _haftalik_oraliqni_tekshirish(week_start, week_end):
    week_start = _hafta_sanasini_tekshirish(week_start, "Hafta boshlanish sanasi")
    week_end = _hafta_sanasini_tekshirish(week_end, "Hafta tugash sanasi")
    if week_start > week_end:
        raise ValueError("Hafta boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")
    return week_start, week_end


def _haftalik_vaqt_sanasini_olish(qiymat, mahalliy_hudud):
    """UTC yoki vaqt mintaqali vaqt tamg'asini Toshkent sanasiga o'tkazadi."""
    try:
        vaqt = datetime.fromisoformat(qiymat.replace("Z", "+00:00"))
        if vaqt.tzinfo is None:
            vaqt = vaqt.replace(tzinfo=timezone.utc)
        return vaqt.astimezone(mahalliy_hudud).date().isoformat()
    except (AttributeError, TypeError, ValueError):
        return None


def get_weekly_review_data(end_date=None, days=7, db_path=DB_PATH, owner_id=None):
    """Toshkent sanalari bo'yicha haftalik vazifa va shaxsiy soha faktlarini yig'adi."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 366:
        raise ValueError("Haftalik tahlil kunlari 1 dan 366 gacha butun son bo'lishi kerak.")
    if owner_id is not None:
        _musbat_butun_sonni_tekshirish(owner_id, "Haftalik tahlil egasining ID raqami")
    week_end = _hafta_sanasini_tekshirish(
        end_date or _bugungi_sana_toshkent(), "Hafta tugash sanasi"
    )
    week_start = (date.fromisoformat(week_end) - timedelta(days=days - 1)).isoformat()
    mahalliy_hudud = timezone(timedelta(hours=5))

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN")
        bajarilgan_qatorlar = conn.execute(
            "SELECT * FROM tasks WHERE status = 'done' AND completed_at IS NOT NULL"
        ).fetchall()
        bajarilganlar = []
        sana_noto_gri_son = 0
        for qator in bajarilgan_qatorlar:
            vazifa = dict(qator)
            try:
                tugagan_vaqt = datetime.fromisoformat(
                    vazifa["completed_at"].replace("Z", "+00:00")
                )
                if tugagan_vaqt.tzinfo is None:
                    tugagan_vaqt = tugagan_vaqt.replace(tzinfo=timezone.utc)
                tugagan_sana = tugagan_vaqt.astimezone(mahalliy_hudud).date().isoformat()
            except (AttributeError, TypeError, ValueError):
                sana_noto_gri_son += 1
                continue
            if week_start <= tugagan_sana <= week_end:
                vazifa["completed_local_date"] = tugagan_sana
                bajarilganlar.append(vazifa)

        bajarilganlar.sort(key=lambda vazifa: (vazifa["completed_local_date"], vazifa["id"]))
        bajarilmaganlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM tasks WHERE status = 'pending' ORDER BY id"
            ).fetchall()
        ]
        rejalar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM daily_plans WHERE plan_date BETWEEN ? AND ? ORDER BY plan_date",
                (week_start, week_end),
            ).fetchall()
        ]
        qaydlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM daily_notes WHERE note_date BETWEEN ? AND ? ORDER BY note_date",
                (week_start, week_end),
            ).fetchall()
        ]
        mutolaa_qaydlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM reading_log WHERE read_date BETWEEN ? AND ? ORDER BY read_date, id",
                (week_start, week_end),
            ).fetchall()
        ]
        salomatlik_qaydlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM wellness_log WHERE log_date BETWEEN ? AND ? ORDER BY log_date, id",
                (week_start, week_end),
            ).fetchall()
        ]

        savdo_qatorlari = conn.execute(
            "SELECT id, mode, created_at, planned_rr, result_r FROM trade_journal ORDER BY id"
        ).fetchall()
        til_qatorlari = conn.execute(
            """
            SELECT id, language, skill, practice_date, duration_minutes
            FROM language_tracker
            WHERE activity_type = 'practice' AND practice_date BETWEEN ? AND ?
            ORDER BY practice_date, id
            """,
            (week_start, week_end),
        ).fetchall()
        wat_sql = """
            SELECT id, country_code, program_name, program_year, stage, task_status,
                verification_status, deadline, created_by, created_at, completed_at
            FROM program_milestones
            WHERE country_code = 'DE' AND program_year = 2027
                AND program_name = 'Germaniya Work and Travel'
        """
        wat_params = ()
        if owner_id is not None:
            wat_sql += " AND created_by = ?"
            wat_params = (owner_id,)
        wat_sql += " ORDER BY stage, deadline, id"
        wat_qatorlari = conn.execute(wat_sql, wat_params).fetchall()

        yhq_attempt_sql = "SELECT id, created_at FROM yhq_quiz_attempts"
        yhq_attempt_params = ()
        if owner_id is not None:
            yhq_attempt_sql += " WHERE user_id = ?"
            yhq_attempt_params = (owner_id,)
        yhq_attempt_qatorlari = conn.execute(yhq_attempt_sql, yhq_attempt_params).fetchall()
        yhq_answers_sql = """
            SELECT a.id AS attempt_id, i.sequence_no, i.answered_at, i.is_correct
            FROM yhq_quiz_attempts AS a
            JOIN yhq_quiz_items AS i ON i.attempt_id = a.id
            WHERE i.answered_at IS NOT NULL
        """
        yhq_answers_params = ()
        if owner_id is not None:
            yhq_answers_sql += " AND a.user_id = ?"
            yhq_answers_params = (owner_id,)
        yhq_answers_sql += " ORDER BY i.answered_at, a.id, i.sequence_no"
        yhq_answer_qatorlari = conn.execute(yhq_answers_sql, yhq_answers_params).fetchall()
        progress_qatori = conn.execute(
            """
            SELECT count(*) AS total,
                coalesce(sum(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done
            FROM tasks
            """
        ).fetchone()

    jami = int(progress_qatori["total"])
    bajarilgan_jami = int(progress_qatori["done"])
    progress = {
        "total": jami,
        "done": bajarilgan_jami,
        "pending": jami - bajarilgan_jami,
        "percent": round(bajarilgan_jami / jami * 100, 1) if jami else 0.0,
    }
    mutolaa_yigindisi = {
        "pages": sum(qayd["amount"] for qayd in mutolaa_qaydlar if qayd["unit"] == "pages"),
        "minutes": sum(qayd["amount"] for qayd in mutolaa_qaydlar if qayd["unit"] == "minutes"),
        "entries_count": len(mutolaa_qaydlar),
    }
    kiritilgan_ekran_qaydlari = [
        qayd["screen_minutes"] for qayd in salomatlik_qaydlar
        if qayd["screen_minutes"] is not None
    ]
    salomatlik_yigindisi = {
        "sport_minutes": sum(qayd["sport_minutes"] for qayd in salomatlik_qaydlar),
        "sport_days_count": sum(1 for qayd in salomatlik_qaydlar if qayd["sport_minutes"] > 0),
        "fatigue_ratings": [qayd["fatigue_rating"] for qayd in salomatlik_qaydlar],
        "high_fatigue_days": sum(1 for qayd in salomatlik_qaydlar if qayd["fatigue_rating"] >= 4),
        "screen_minutes": sum(kiritilgan_ekran_qaydlari) if kiritilgan_ekran_qaydlari else None,
        "screen_entries_count": len(kiritilgan_ekran_qaydlari),
    }

    savdo_qaydlar = []
    for qator in savdo_qatorlari:
        local_date = _haftalik_vaqt_sanasini_olish(qator["created_at"], mahalliy_hudud)
        if local_date and week_start <= local_date <= week_end:
            savdo_qaydlar.append(
                {
                    "id": qator["id"],
                    "mode": qator["mode"],
                    "created_local_date": local_date,
                    "planned_rr": qator["planned_rr"],
                    "result_r": qator["result_r"],
                }
            )
    savdo_natijalari = [float(qayd["result_r"]) for qayd in savdo_qaydlar]
    foydali_r = sum(qiymat for qiymat in savdo_natijalari if qiymat > 0)
    zararli_r = sum(abs(qiymat) for qiymat in savdo_natijalari if qiymat < 0)
    savdo_yigindisi = {
        "entries_count": len(savdo_qaydlar),
        "demo_count": sum(qayd["mode"] == "demo" for qayd in savdo_qaydlar),
        "backtest_count": sum(qayd["mode"] == "backtest" for qayd in savdo_qaydlar),
        "wins": sum(qiymat > 0 for qiymat in savdo_natijalari),
        "losses": sum(qiymat < 0 for qiymat in savdo_natijalari),
        "breakeven": sum(qiymat == 0 for qiymat in savdo_natijalari),
        "net_result_r": round(sum(savdo_natijalari), 4),
        "gross_profit_r": round(foydali_r, 4),
        "gross_loss_r": round(zararli_r, 4),
        "profit_factor": round(foydali_r / zararli_r, 4) if zararli_r else None,
        "average_planned_rr": round(
            sum(float(qayd["planned_rr"]) for qayd in savdo_qaydlar) / len(savdo_qaydlar), 4
        ) if savdo_qaydlar else None,
    }

    til_qaydlar = [dict(qator) for qator in til_qatorlari]
    til_yigindisi = {
        til: {
            "entries_count": sum(qayd["language"] == til for qayd in til_qaydlar),
            "minutes": sum(
                qayd["duration_minutes"] for qayd in til_qaydlar if qayd["language"] == til
            ),
        }
        for til in ("en", "de", "ru")
    }

    wat_qaydlar = []
    for qator in wat_qatorlari:
        qayd = dict(qator)
        qayd["created_local_date"] = _haftalik_vaqt_sanasini_olish(
            qayd["created_at"], mahalliy_hudud
        )
        qayd["completed_local_date"] = _haftalik_vaqt_sanasini_olish(
            qayd["completed_at"], mahalliy_hudud
        ) if qayd["completed_at"] else None
        wat_qaydlar.append(qayd)
    wat_yigindisi = {
        "entries_count": len(wat_qaydlar),
        "created_count": sum(
            bool(qayd["created_local_date"] and week_start <= qayd["created_local_date"] <= week_end)
            for qayd in wat_qaydlar
        ),
        "open_count": sum(qayd["task_status"] == "open" for qayd in wat_qaydlar),
        "completed_count": sum(
            bool(
                qayd["task_status"] == "done"
                and qayd["completed_local_date"]
                and week_start <= qayd["completed_local_date"] <= week_end
            )
            for qayd in wat_qaydlar
        ),
    }

    yhq_urinishlar = []
    for qator in yhq_attempt_qatorlari:
        local_date = _haftalik_vaqt_sanasini_olish(qator["created_at"], mahalliy_hudud)
        if local_date and week_start <= local_date <= week_end:
            yhq_urinishlar.append({"attempt_id": qator["id"], "created_local_date": local_date})
    yhq_javoblar = []
    for qator in yhq_answer_qatorlari:
        local_date = _haftalik_vaqt_sanasini_olish(qator["answered_at"], mahalliy_hudud)
        if local_date and week_start <= local_date <= week_end:
            yhq_javoblar.append(
                {
                    "attempt_id": qator["attempt_id"],
                    "sequence_no": qator["sequence_no"],
                    "answered_local_date": local_date,
                    "is_correct": bool(qator["is_correct"]),
                }
            )
    yhq_yigindisi = {
        "attempts_started_count": len(yhq_urinishlar),
        "answers_count": len(yhq_javoblar),
        "correct_count": sum(qayd["is_correct"] for qayd in yhq_javoblar),
        "incorrect_count": sum(not qayd["is_correct"] for qayd in yhq_javoblar),
    }
    return {
        "week_start": week_start,
        "week_end": week_end,
        "days": days,
        "completed_tasks": bajarilganlar,
        "completed_count": len(bajarilganlar),
        "pending_tasks": bajarilmaganlar,
        "pending_count": len(bajarilmaganlar),
        "daily_plans": rejalar,
        "daily_plans_count": len(rejalar),
        "daily_notes": qaydlar,
        "daily_notes_count": len(qaydlar),
        "reading_logs": mutolaa_qaydlar,
        "reading_summary": mutolaa_yigindisi,
        "wellness_logs": salomatlik_qaydlar,
        "wellness_summary": salomatlik_yigindisi,
        "trade_logs": savdo_qaydlar,
        "trade_summary": savdo_yigindisi,
        "language_logs": til_qaydlar,
        "language_summary": til_yigindisi,
        "wat_logs": wat_qaydlar,
        "wat_summary": wat_yigindisi,
        "yhq_attempts": yhq_urinishlar,
        "yhq_answers": yhq_javoblar,
        "yhq_summary": yhq_yigindisi,
        "progress": progress,
        "invalid_completion_dates_count": sana_noto_gri_son,
    }


def record_reading_entry(book_title, unit, amount, created_by, read_date=None, db_path=DB_PATH):
    """Mutolaa qaydini kitob, sahifa yoki daqiqa birligi bilan yozadi."""
    book_title = _matnni_tekshirish(book_title, "Kitob nomi")
    if len(book_title) > 250:
        raise ValueError("Kitob nomi 250 belgidan oshmasligi kerak.")
    if unit in {"sahifa", "sahifalar", "page", "pages"}:
        unit = "pages"
    elif unit in {"daqiqa", "daqiqalar", "minute", "minutes"}:
        unit = "minutes"
    else:
        raise ValueError("Mutolaa birligi sahifa yoki daqiqa bo'lishi kerak.")
    if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= 10000:
        raise ValueError("O'qilgan miqdor 1 dan 10000 gacha butun son bo'lishi kerak.")
    read_date = _sanani_tekshirish(read_date or _bugungi_sana_toshkent(), "Mutolaa sanasi")
    _musbat_butun_sonni_tekshirish(created_by, "Mutolaa qaydi egasining ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO reading_log (book_title, unit, amount, read_date, created_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (book_title, unit, amount, read_date, created_by),
        )
        row = conn.execute("SELECT * FROM reading_log WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def get_reading_logs(start_date=None, end_date=None, limit=200, db_path=DB_PATH):
    """Berilgan sana oralig'idagi mutolaa qaydlarini oladi."""
    start_date = _sanani_tekshirish(start_date, "Boshlanish sanasi")
    end_date = _sanani_tekshirish(end_date, "Tugash sanasi")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("Mutolaa qaydlari soni 1 dan 1000 gacha bo'lishi kerak.")
    shartlar = []
    qiymatlar = []
    if start_date is not None:
        shartlar.append("read_date >= ?")
        qiymatlar.append(start_date)
    if end_date is not None:
        shartlar.append("read_date <= ?")
        qiymatlar.append(end_date)
    sql = "SELECT * FROM reading_log"
    if shartlar:
        sql += " WHERE " + " AND ".join(shartlar)
    sql += " ORDER BY read_date DESC, id DESC LIMIT ?"
    qiymatlar.append(limit)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(qiymatlar)).fetchall()]


def record_wellness_log(
    sport_minutes, fatigue_rating, screen_minutes=None, log_date=None,
    created_by=None, db_path=DB_PATH,
):
    """Kunlik sport, egasi belgilagan charchoq va ixtiyoriy ekran vaqtini yozadi."""
    if isinstance(sport_minutes, bool) or not isinstance(sport_minutes, int) or not 0 <= sport_minutes <= 1440:
        raise ValueError("Sport davomiyligi 0 dan 1440 daqiqagacha butun son bo'lishi kerak.")
    if isinstance(fatigue_rating, bool) or not isinstance(fatigue_rating, int) or not 1 <= fatigue_rating <= 5:
        raise ValueError("Charchoq bahosi 1 dan 5 gacha butun son bo'lishi kerak.")
    if screen_minutes is not None and (
        isinstance(screen_minutes, bool)
        or not isinstance(screen_minutes, int)
        or not 0 <= screen_minutes <= 1440
    ):
        raise ValueError("Ekran vaqti kiritilsa, 0 dan 1440 daqiqagacha butun son bo'lishi kerak.")
    log_date = _sanani_tekshirish(log_date or _bugungi_sana_toshkent(), "Salomatlik qaydi sanasi")
    _musbat_butun_sonni_tekshirish(created_by, "Salomatlik qaydi egasining ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM wellness_log WHERE log_date = ?", (log_date,)).fetchone()
        if old is None:
            cursor = conn.execute(
                """
                INSERT INTO wellness_log (
                    log_date, sport_minutes, fatigue_rating, screen_minutes, created_by
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (log_date, sport_minutes, fatigue_rating, screen_minutes, created_by),
            )
            row = conn.execute("SELECT * FROM wellness_log WHERE id = ?", (cursor.lastrowid,)).fetchone()
        else:
            if old["created_by"] != created_by:
                raise DatabaseOperationError("Bu sana salomatlik qaydi boshqa egaga tegishli.")
            if screen_minutes is None:
                screen_minutes = old["screen_minutes"]
            conn.execute(
                """
                UPDATE wellness_log SET sport_minutes = ?, fatigue_rating = ?, screen_minutes = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE log_date = ?
                """,
                (sport_minutes, fatigue_rating, screen_minutes, log_date),
            )
            row = conn.execute("SELECT * FROM wellness_log WHERE log_date = ?", (log_date,)).fetchone()
        return dict(row)


def get_wellness_log(log_date=None, db_path=DB_PATH):
    """Toshkent mahalliy sanasidagi salomatlik qaydini oladi."""
    log_date = _sanani_tekshirish(log_date or _bugungi_sana_toshkent(), "Salomatlik qaydi sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM wellness_log WHERE log_date = ?", (log_date,)).fetchone()
        return dict(row) if row else None


def respond_to_walk_suggestion(log_date, decision, responded_by, db_path=DB_PATH):
    """Qabul qilinganda bitta kechki sayr vazifasini yaratadi; rad javobi qaydni o'zgartirmaydi."""
    log_date = _sanani_tekshirish(log_date, "Sayr taklifi sanasi")
    if decision not in {"accepted", "rejected"}:
        raise ValueError("Sayr qarori qabul qilindi yoki rad etildi bo'lishi kerak.")
    _musbat_butun_sonni_tekshirish(responded_by, "Qaror bergan ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM wellness_log WHERE log_date = ?", (log_date,)).fetchone()
        if row is None:
            return None
        if row["created_by"] != responded_by:
            raise DatabaseOperationError("Sayr qarorini faqat qayd egasi berishi mumkin.")
        if row["fatigue_rating"] < 4:
            raise DatabaseOperationError("Charchoq bahosi yangilangan; sayr taklifi endi faol emas.")
        if row["walk_suggestion_status"] != "none":
            result = dict(row)
            result["already_decided"] = True
            return result

        walk_task_id = None
        if decision == "accepted":
            task_title = f"Kechki sayr {log_date}"
            existing_task = conn.execute(
                """
                SELECT id FROM tasks
                WHERE lower(trim(title)) = lower(?) AND lower(trim(domain)) = lower(?)
                ORDER BY id DESC LIMIT 1
                """,
                (task_title, "Salomatlik"),
            ).fetchone()
            if existing_task is not None:
                walk_task_id = existing_task["id"]
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO tasks (title, domain, priority, deadline)
                    VALUES (?, ?, 2, ?)
                    """,
                    (task_title, "Salomatlik", log_date),
                )
                walk_task_id = cursor.lastrowid
        conn.execute(
            """
            UPDATE wellness_log SET walk_suggestion_status = ?, walk_task_id = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE log_date = ? AND walk_suggestion_status = 'none'
            """,
            (decision, walk_task_id, log_date),
        )
        result = dict(conn.execute(
            "SELECT * FROM wellness_log WHERE log_date = ?", (log_date,)
        ).fetchone())
        result["already_decided"] = False
        return result


def _haftalik_javoblarni_tekshirish(answers):
    if not isinstance(answers, dict) or set(answers) != {"1", "2", "3", "4", "5"}:
        raise ValueError("Haftalik tahlil uchun besh savolning javobi kerak.")
    tekshirilgan = {}
    for raqam in ("1", "2", "3", "4", "5"):
        javob = answers[raqam]
        if not isinstance(javob, str) or not javob.strip() or len(javob.strip()) > 2000:
            raise ValueError(f"{raqam}-savol javobi bo'sh yoki juda uzun.")
        tekshirilgan[raqam] = javob.strip()
    return tekshirilgan



def get_weekly_review(week_start, week_end, db_path=DB_PATH):
    """Aniq sana oralig'i uchun saqlangan haftalik tahlilni oladi."""
    week_start, week_end = _haftalik_oraliqni_tekshirish(week_start, week_end)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        return dict(row) if row is not None else None


def get_latest_confirmed_weekly_review(db_path=DB_PATH):
    """Eng yangi tasdiqlangan haftalik tahlilni oladi; qoralamalarni qaytarmaydi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM weekly_reviews
            WHERE status = 'confirmed'
            ORDER BY week_end DESC, id DESC LIMIT 1
            """
        ).fetchone()
        return dict(row) if row is not None else None


def get_daily_completed_task_count(local_date=None, db_path=DB_PATH):
    """Toshkent sanasi oralig'ida bajarilgan vazifalar sonini qaytaradi."""
    kun = _hafta_sanasini_tekshirish(
        local_date or _bugungi_sana_toshkent(), "Hisobot sanasi"
    )
    boshlanish = datetime.fromisoformat(f"{kun}T00:00:00").replace(
        tzinfo=ZoneInfo("Asia/Tashkent")
    )
    tugash = boshlanish + timedelta(days=1)
    boshlanish_utc = boshlanish.astimezone(timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")
    tugash_utc = tugash.astimezone(timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total FROM tasks
            WHERE status = 'done' AND completed_at >= ? AND completed_at < ?
            """,
            (boshlanish_utc, tugash_utc),
        ).fetchone()
        return int(row["total"])


def save_weekly_review_draft(week_start, week_end, answers, ai_summary, db_path=DB_PATH):
    """Haftalik tahlilni tasdiqlanmagan qoralama sifatida saqlaydi yoki yangilaydi."""
    week_start, week_end = _haftalik_oraliqni_tekshirish(week_start, week_end)
    answers = _haftalik_javoblarni_tekshirish(answers)
    ai_summary = _matnni_tekshirish(ai_summary, "Haftalik tahlil")
    answers_json = json.dumps(answers, ensure_ascii=False, separators=(",", ":"))

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        avvalgi = conn.execute(
            "SELECT id, status FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        if avvalgi and avvalgi["status"] == "confirmed":
            raise DatabaseConstraintError(
                "Bu hafta uchun haftalik tahlil avval tasdiqlangan. Uni qayta yozib bo'lmaydi."
            )
        conn.execute(
            """
            INSERT INTO weekly_reviews (week_start, week_end, answers_json, ai_summary, status)
            VALUES (?, ?, ?, ?, 'draft')
            ON CONFLICT(week_start, week_end) DO UPDATE SET
                answers_json = excluded.answers_json,
                ai_summary = excluded.ai_summary,
                status = 'draft',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (week_start, week_end, answers_json, ai_summary),
        )
        row = conn.execute(
            "SELECT * FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        return dict(row)


def confirm_weekly_review(review_id, db_path=DB_PATH):
    """Tasdiqlanmagan haftalik tahlilni yakuniy deb belgilaydi."""
    if isinstance(review_id, bool) or not isinstance(review_id, int) or review_id < 1:
        raise ValueError("Haftalik tahlil ID raqami musbat butun son bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE weekly_reviews
            SET status = 'confirmed', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND status = 'draft'
            """,
            (review_id,),
        )
        row = conn.execute("SELECT * FROM weekly_reviews WHERE id = ?", (review_id,)).fetchone()
        return dict(row) if row is not None else None


def delete_weekly_review_draft(review_id, db_path=DB_PATH):
    """Faqat tasdiqlanmagan haftalik tahlil qoralamasini o'chiradi."""
    if isinstance(review_id, bool) or not isinstance(review_id, int) or review_id < 1:
        raise ValueError("Haftalik tahlil ID raqami musbat butun son bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "DELETE FROM weekly_reviews WHERE id = ? AND status = 'draft'",
            (review_id,),
        )
        return cursor.rowcount == 1


def get_daily_plan(plan_date=None, db_path=DB_PATH):
    """Berilgan Toshkent sanasidagi tasdiqlangan kunlik rejani oladi."""
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM daily_plans WHERE plan_date = ?",
            (plan_date,),
        ).fetchone()
        return dict(row) if row is not None else None


def save_daily_plan(content, model=None, plan_date=None, db_path=DB_PATH):
    """Foydalanuvchi tasdiqlagan rejani kunlik reja sifatida saqlaydi."""
    content = _matnni_tekshirish(content, "Kunlik reja")
    if model is not None:
        model = _matnni_tekshirish(model, "Model nomi")
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO daily_plans (plan_date, content, model)
            VALUES (?, ?, ?)
            ON CONFLICT(plan_date) DO UPDATE SET
                content = excluded.content,
                model = excluded.model,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (plan_date, content, model),
        )
        row = conn.execute(
            "SELECT * FROM daily_plans WHERE plan_date = ?",
            (plan_date,),
        ).fetchone()
        return dict(row)


def _reja_bloklarini_tekshirish(blocks):
    if not isinstance(blocks, (list, tuple)) or not blocks:
        raise ValueError("Kunlik rejada kamida bitta vaqt bloki bo'lishi kerak.")
    tekshirilgan = []
    for blok in blocks:
        if not isinstance(blok, dict):
            raise ValueError("Vaqt bloki lug'at ko'rinishida bo'lishi kerak.")
        task_id = blok.get("task_id")
        if task_id is not None:
            task_id = _akademik_idni_tekshirish(task_id, "Vazifa ID raqami")
        task_title = _matnni_tekshirish(blok.get("task_title"), "Vazifa nomi")
        start_time = _akademik_vaqtni_tekshirish(blok.get("start_time"), "Boshlanish vaqti")
        end_time = _akademik_vaqtni_tekshirish(blok.get("end_time"), "Tugash vaqti")
        if start_time >= end_time:
            raise ValueError("Vaqt bloki tugashi boshlanishidan keyin bo'lishi kerak.")
        duration = blok.get("duration_minutes")
        if isinstance(duration, bool) or not isinstance(duration, int) or duration < 1:
            raise ValueError("Vaqt bloki davomiyligi musbat butun daqiqa bo'lishi kerak.")
        start = int(start_time[:2]) * 60 + int(start_time[3:])
        end = int(end_time[:2]) * 60 + int(end_time[3:])
        if end - start != duration:
            raise ValueError("Vaqt bloki davomiyligi boshlanish va tugash vaqtiga mos emas.")
        tekshirilgan.append({
            "task_id": task_id,
            "task_title": task_title,
            "start_time": start_time,
            "end_time": end_time,
            "duration_minutes": duration,
        })
    tekshirilgan.sort(key=lambda item: item["start_time"])
    for oldingi, keyingi in zip(tekshirilgan, tekshirilgan[1:]):
        if oldingi["end_time"] > keyingi["start_time"]:
            raise ScheduleConflictError(
                f"#{oldingi['task_id']} va #{keyingi['task_id']} vazifalarining vaqt bloklari o'zaro kesishdi."
            )
    return tekshirilgan


def _sanadagi_jadval_va_band_vaqtlar(conn, plan_date):
    weekday = date.fromisoformat(plan_date).isoweekday()
    classes = conn.execute(
        """
        SELECT start_time, end_time, subject AS title, id, 'class' AS busy_type
        FROM class_schedule
        WHERE weekday = ? AND valid_from <= ?
          AND (valid_until IS NULL OR valid_until >= ?)
        """,
        (weekday, plan_date, plan_date),
    ).fetchall()
    manual = conn.execute(
        """
        SELECT start_time, end_time, title, id, 'busy' AS busy_type
        FROM busy_intervals WHERE busy_date = ?
        """,
        (plan_date,),
    ).fetchall()
    blocks = conn.execute(
        """
        SELECT b.start_time, b.end_time, b.task_title AS title, b.id, 'plan' AS busy_type
        FROM daily_plan_blocks AS b
        JOIN daily_plans AS p ON p.id = b.daily_plan_id
        WHERE p.plan_date = ?
        """,
        (plan_date,),
    ).fetchall()
    media_blocks = conn.execute(
        """
        SELECT start_time, end_time,
               'Media tayyorlovi #' || content_queue_id AS title,
               id, content_queue_id, 'media_preparation' AS busy_type
        FROM media_preparation_blocks
        WHERE preparation_date = ? AND status = 'scheduled'
        """,
        (plan_date,),
    ).fetchall()
    return [dict(row) for row in (*classes, *manual, *blocks, *media_blocks)]


def _kesishuvni_tekshirish(blocks, band_vaqtlar):
    for blok in blocks:
        for band in band_vaqtlar:
            if blok["start_time"] < band["end_time"] and blok["end_time"] > band["start_time"]:
                if band["busy_type"] == "class":
                    sabab = f"{band['title']} darsi ({band['start_time']}-{band['end_time']})"
                else:
                    sabab = f"{band['title']} band vaqti ({band['start_time']}-{band['end_time']})"
                raise ScheduleConflictError(
                    f"{blok['task_title']} vazifasi {sabab} bilan kesishdi. Jadvalni yangilab, rejani qayta ko'rib chiqing."
                )


def get_daily_plan_blocks(plan_date=None, db_path=DB_PATH):
    """Toshkent sanasiga tasdiqlangan vaqt bloklarini tartiblab qaytaradi."""
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT b.* FROM daily_plan_blocks AS b
            JOIN daily_plans AS p ON p.id = b.daily_plan_id
            WHERE p.plan_date = ? ORDER BY b.start_time, b.id
            """,
            (plan_date,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_busy_intervals(busy_date=None, db_path=DB_PATH):
    """Mahalliy sana uchun qo'lda kiritilgan va tasdiqlangan band vaqtlarni beradi."""
    busy_date = _sanani_tekshirish(busy_date or _bugungi_sana_toshkent(), "Band vaqt sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _sanadagi_jadval_va_band_vaqtlar(conn, busy_date)


def add_busy_interval(busy_date, start_time, end_time, title, db_path=DB_PATH):
    """Darsdan tashqari band vaqtni kesishuvsiz saqlaydi."""
    busy_date = _sanani_tekshirish(busy_date, "Band vaqt sanasi")
    start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
    end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
    if start_time >= end_time:
        raise ValueError("Band vaqt tugashi boshlanishidan keyin bo'lishi kerak.")
    title = _matnni_tekshirish(title, "Band vaqt nomi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        yangi = {"start_time": start_time, "end_time": end_time, "task_title": title}
        _kesishuvni_tekshirish([yangi], _sanadagi_jadval_va_band_vaqtlar(conn, busy_date))
        cursor = conn.execute(
            "INSERT INTO busy_intervals (busy_date, start_time, end_time, title) VALUES (?, ?, ?, ?)",
            (busy_date, start_time, end_time, title),
        )
        row = conn.execute("SELECT * FROM busy_intervals WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def delete_busy_interval(interval_id, db_path=DB_PATH):
    """Band vaqtni o'zgarmas ID raqami bilan o'chiradi."""
    interval_id = _akademik_idni_tekshirish(interval_id, "Band vaqt ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM busy_intervals WHERE id = ?", (interval_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM busy_intervals WHERE id = ?", (interval_id,))
        return dict(row)


def save_daily_plan_with_blocks(content, model, plan_date, blocks, db_path=DB_PATH):
    """Jadvalni qayta tekshirib, reja va uning vaqt bloklarini bitta tranzaksiyada saqlaydi."""
    content = _matnni_tekshirish(content, "Kunlik reja")
    if model is not None:
        model = _matnni_tekshirish(model, "Model nomi")
    plan_date = _sanani_tekshirish(plan_date, "Reja sanasi")
    blocks = _reja_bloklarini_tekshirish(blocks)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        _kesishuvni_tekshirish(blocks, _sanadagi_jadval_va_band_vaqtlar(conn, plan_date))
        mavjud = conn.execute(
            "SELECT id, content FROM daily_plans WHERE plan_date = ?", (plan_date,)
        ).fetchone()
        if mavjud is None:
            cursor = conn.execute(
                "INSERT INTO daily_plans (plan_date, content, model) VALUES (?, ?, ?)",
                (plan_date, content, model),
            )
            plan_id = cursor.lastrowid
        else:
            plan_id = mavjud["id"]
            yangi_matn = mavjud["content"].rstrip() + "\n\n" + content
            conn.execute(
                """UPDATE daily_plans SET content = ?, model = ?,
                   updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?""",
                (yangi_matn, model, plan_id),
            )
        for blok in blocks:
            conn.execute(
                """
                INSERT INTO daily_plan_blocks (
                    daily_plan_id, task_id, task_title, start_time, end_time, duration_minutes
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (plan_id, blok["task_id"], blok["task_title"], blok["start_time"],
                 blok["end_time"], blok["duration_minutes"]),
            )
        row = conn.execute("SELECT * FROM daily_plans WHERE id = ?", (plan_id,)).fetchone()
        return dict(row)


def _telegram_user_idni_tekshirish(user_id):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise ValueError("Telegram foydalanuvchi ID raqami musbat butun son bo'lishi kerak.")
    return user_id


def set_reminder_enabled(user_id, enabled, db_path=DB_PATH):
    """Egasining eslatma sozlamasini saqlaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    if not isinstance(enabled, bool):
        raise ValueError("Eslatma holati yoqilgan yoki o'chirilgan bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO reminder_settings (user_id, enabled)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                enabled = excluded.enabled,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (user_id, int(enabled)),
        )
        row = conn.execute(
            "SELECT user_id, enabled, updated_at FROM reminder_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return dict(row)


def is_reminder_enabled(user_id, db_path=DB_PATH):
    user_id = _telegram_user_idni_tekshirish(user_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT enabled FROM reminder_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return bool(row["enabled"]) if row is not None else False


def reserve_daily_reminder(user_id, reminder_date, db_path=DB_PATH):
    """Bir foydalanuvchi va sana uchun yuborish urinishini atomar belgilaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    if reminder_date is None:
        raise ValueError("Eslatma sanasi bo'sh bo'lmasligi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO reminder_log (user_id, reminder_date, status)
            VALUES (?, ?, 'sending')
            ON CONFLICT(user_id, reminder_date) DO NOTHING
            """,
            (user_id, reminder_date),
        )
        return cursor.rowcount == 1


def finish_daily_reminder(user_id, reminder_date, status, error_type=None, db_path=DB_PATH):
    """Yuborish urinishini yakunlaydi; xato matnini yoki tokenni saqlamaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    if reminder_date is None:
        raise ValueError("Eslatma sanasi bo'sh bo'lmasligi kerak.")
    if status not in ("sent", "failed"):
        raise ValueError("Eslatma yakuniy holati sent yoki failed bo'lishi kerak.")
    if error_type is not None:
        if not isinstance(error_type, str) or not error_type.isascii() or not error_type.replace("_", "").isalnum():
            error_type = "Noma'lumXato"
        error_type = error_type[:80]

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            UPDATE reminder_log
            SET status = ?, finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                error_type = ?
            WHERE user_id = ? AND reminder_date = ? AND status = 'sending'
            """,
            (status, error_type, user_id, reminder_date),
        )
        return cursor.rowcount == 1


def get_daily_reminder_log(user_id, reminder_date, db_path=DB_PATH):
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM reminder_log WHERE user_id = ? AND reminder_date = ?",
            (user_id, reminder_date),
        ).fetchone()
        return dict(row) if row is not None else None


def add_vip_subscriber(owner_id, subscriber_label, expires_on, db_path=DB_PATH):
    """Egaga tegishli yopiq obunani maxfiy jadvalda dublikatlarsiz qayd etadi."""
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    subscriber_label = _matnni_tekshirish(subscriber_label, "Obunachi belgisi")
    if len(subscriber_label) > 120 or "\n" in subscriber_label or "\r" in subscriber_label:
        raise ValueError("Obunachi belgisi bir qatorda va 120 belgigacha bo'lishi kerak.")
    subscriber_key = " ".join(subscriber_label.casefold().split())
    expires_on = _sanani_tekshirish(expires_on, "Obuna tugash sanasi")
    if expires_on is None:
        raise ValueError("Obuna tugash sanasi bo'sh bo'lmasligi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO vip_subscribers (
                owner_id, subscriber_label, subscriber_key, expires_on
            ) VALUES (?, ?, ?, ?)
            """,
            (owner_id, subscriber_label, subscriber_key, expires_on),
        )
        row = conn.execute(
            """
            SELECT * FROM vip_subscribers
            WHERE owner_id = ? AND subscriber_key = ? AND expires_on = ?
            """,
            (owner_id, subscriber_key, expires_on),
        ).fetchone()
        return dict(row)


def update_vip_subscriber(subscriber_id, owner_id, *, expires_on, status, db_path=DB_PATH):
    """Obuna muddatini yoki holatini faqat shu egaga tegishli qatorda yangilaydi."""
    subscriber_id = _musbat_butun_sonni_tekshirish(subscriber_id, "VIP obuna ID raqami")
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    expires_on = _sanani_tekshirish(expires_on, "Obuna tugash sanasi")
    if expires_on is None:
        raise ValueError("Obuna tugash sanasi bo'sh bo'lmasligi kerak.")
    if status not in {"active", "paused", "cancelled", "expired"}:
        raise ValueError("Obuna holati active, paused, cancelled yoki expired bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE vip_subscribers SET expires_on = ?, status = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND owner_id = ?
            """,
            (expires_on, status, subscriber_id, owner_id),
        )
        row = conn.execute(
            "SELECT * FROM vip_subscribers WHERE id = ? AND owner_id = ?",
            (subscriber_id, owner_id),
        ).fetchone()
        return dict(row) if row is not None else None


def get_vip_subscribers(owner_id, *, status=None, as_of=None, db_path=DB_PATH):
    """Egasining VIP obunalarini ko'rsatadi va muddati o'tgan faol yozuvlarni yopadi."""
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    if status is not None and status not in {"active", "paused", "cancelled", "expired"}:
        raise ValueError("Obuna holati active, paused, cancelled yoki expired bo'lishi kerak.")
    today = _sanani_tekshirish(as_of or _bugungi_sana_toshkent(), "Tekshiruv sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE vip_subscribers SET status = 'expired',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE owner_id = ? AND status = 'active' AND expires_on < ?
            """,
            (owner_id, today),
        )
        sql = "SELECT * FROM vip_subscribers WHERE owner_id = ?"
        params = [owner_id]
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY expires_on, id"
        return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def get_expiring_vip_subscribers(owner_id, *, as_of=None, days=7, db_path=DB_PATH):
    """Egasiga eslatish uchun bugundan boshlab belgilangan kun ichidagi obunalarni oladi."""
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 90:
        raise ValueError("VIP eslatma oynasi 0 dan 90 kungacha butun son bo'lishi kerak.")
    today = _sanani_tekshirish(as_of or _bugungi_sana_toshkent(), "Tekshiruv sanasi")
    if today is None:
        raise ValueError("Tekshiruv sanasi bo'sh bo'lmasligi kerak.")
    until = (date.fromisoformat(today) + timedelta(days=days)).isoformat()
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE vip_subscribers SET status = 'expired',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE owner_id = ? AND status = 'active' AND expires_on < ?
            """,
            (owner_id, today),
        )
        rows = conn.execute(
            """
            SELECT id, subscriber_label, expires_on, status FROM vip_subscribers
            WHERE owner_id = ? AND status = 'active' AND expires_on BETWEEN ? AND ?
            ORDER BY expires_on, id
            """,
            (owner_id, today, until),
        ).fetchall()
        return [dict(row) for row in rows]


def _uslub_kartasini_tekshirish(profile):
    if not isinstance(profile, dict) or set(profile) != {
        "murojaat", "odatiy_sozlar", "jumla_uzunligi", "ohang"
    }:
        raise ValueError("Uslub kartasi kutilgan maydonlarga ega bo'lishi kerak.")
    murojaat_ruxsatlari = {
        "Siz shakli", "Sen shakli", "Aralash siz va sen shakli",
        "Bevosita murojaat aniqlanmadi",
    }
    if not isinstance(profile["murojaat"], str) or profile["murojaat"] not in murojaat_ruxsatlari:
        raise ValueError("Uslub kartasidagi murojaat shakli noma'lum.")
    sozlar_ruxsati = {
        "aslida", "balki", "chunki", "demak", "juda", "lekin", "menimcha",
        "qisqasi", "rostini aytsam", "shunchaki", "to'g'risi", "xullas", "yana",
    }
    sozlar = profile["odatiy_sozlar"]
    if (
        not isinstance(sozlar, list)
        or len(sozlar) > 8
        or any(not isinstance(soz, str) or soz not in sozlar_ruxsati for soz in sozlar)
        or len({soz.casefold() for soz in sozlar}) != len(sozlar)
    ):
        raise ValueError("Uslub kartasidagi odatiy so'zlar ruxsat etilgan ro'yxatda bo'lishi kerak.")
    gap = profile["jumla_uzunligi"]
    if not isinstance(gap, dict) or set(gap) != {"ortacha_soz", "kamida_soz", "kopida_soz"}:
        raise ValueError("Uslub kartasidagi jumla uzunligi yaroqsiz.")
    ortacha = gap["ortacha_soz"]
    if (
        isinstance(ortacha, bool)
        or not isinstance(ortacha, (int, float))
        or not math.isfinite(ortacha)
        or not 0 < ortacha <= 200
    ):
        raise ValueError("Jumladagi o'rtacha so'z soni 0 dan 200 gacha bo'lishi kerak.")
    for nom in ("kamida_soz", "kopida_soz"):
        son = gap[nom]
        if isinstance(son, bool) or not isinstance(son, int) or not 1 <= son <= 200:
            raise ValueError("Jumla uzunligi 1 dan 200 gacha butun son bo'lishi kerak.")
    if gap["kamida_soz"] > gap["kopida_soz"]:
        raise ValueError("Jumla uzunligining quyi chegarasi yuqori chegaradan oshmasin.")
    ohang_ruxsatlari = {
        "Savol gaplar uchraydi", "Undov belgisi uchraydi", "Tinch bayon",
    }
    ohang = profile["ohang"]
    if (
        not isinstance(ohang, list)
        or not ohang
        or any(not isinstance(item, str) or item not in ohang_ruxsatlari for item in ohang)
    ):
        raise ValueError("Uslub kartasidagi ohang belgilari yaroqsiz.")
    if len(set(ohang)) != len(ohang):
        raise ValueError("Uslub kartasidagi ohang belgisi takrorlanmasin.")
    return {
        "murojaat": profile["murojaat"],
        "odatiy_sozlar": list(sozlar),
        "jumla_uzunligi": {
            "ortacha_soz": round(float(ortacha), 1),
            "kamida_soz": gap["kamida_soz"],
            "kopida_soz": gap["kopida_soz"],
        },
        "ohang": list(ohang),
    }


def save_voice_style_profile(owner_id, profile, *, sample_count=3, db_path=DB_PATH):
    """Uch namunadan chiqarilgan, xom matnsiz Bayzak0f uslub kartasini saqlaydi."""
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    if sample_count != 3:
        raise ValueError("Bayzak0f uslub kartasi aynan uchta namunaga tayanishi kerak.")
    safe_profile = _uslub_kartasini_tekshirish(profile)
    encoded = json.dumps(safe_profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO voice_style_profiles (owner_id, brand, profile_json, sample_count)
            VALUES (?, 'Bayzak0f', ?, 3)
            ON CONFLICT(owner_id, brand) DO UPDATE SET
                profile_json = excluded.profile_json,
                sample_count = excluded.sample_count,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (owner_id, encoded),
        )
        row = conn.execute(
            "SELECT * FROM voice_style_profiles WHERE owner_id = ? AND brand = 'Bayzak0f'",
            (owner_id,),
        ).fetchone()
        result = dict(row)
        result["profile"] = json.loads(result.pop("profile_json"))
        return result


def get_voice_style_profile(owner_id, db_path=DB_PATH):
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM voice_style_profiles WHERE owner_id = ? AND brand = 'Bayzak0f'",
            (owner_id,),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["profile"] = json.loads(result.pop("profile_json"))
        return result


def delete_voice_style_profile(owner_id, db_path=DB_PATH):
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM voice_style_profiles WHERE owner_id = ? AND brand = 'Bayzak0f'",
            (owner_id,),
        )
        return cursor.rowcount == 1


def _forum_chat_idni_tekshirish(chat_id):
    if isinstance(chat_id, bool) or not isinstance(chat_id, int) or chat_id >= 0:
        raise ValueError("Forum guruhining Telegram ID raqami manfiy butun son bo'lishi kerak.")
    return chat_id


def _forum_thread_idni_tekshirish(thread_id):
    if isinstance(thread_id, bool) or not isinstance(thread_id, int) or thread_id < 1:
        raise ValueError("Forum topigining ID raqami musbat butun son bo'lishi kerak.")
    return thread_id


def bind_telegram_topic(
    chat_id, thread_id, subject, created_by, topic_type="subject", db_path=DB_PATH
):
    """Egasi ruxsat bergan forum topigini fan yoki loyiha bilan bog'laydi."""
    chat_id = _forum_chat_idni_tekshirish(chat_id)
    thread_id = _forum_thread_idni_tekshirish(thread_id)
    subject = _matnni_tekshirish(subject, "Topik nomi")
    if len(subject) > 120:
        raise ValueError("Topik nomi 120 belgidan oshmasligi kerak.")
    if any(ord(belgi) < 32 for belgi in subject):
        raise ValueError("Topik nomida boshqaruv belgilaridan foydalanmang.")
    created_by = _telegram_user_idni_tekshirish(created_by)
    if topic_type not in {"subject", "project", "general"}:
        raise ValueError("Topik turi subject, project yoki general bo'lishi kerak.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO telegram_topics (
                chat_id, thread_id, subject, topic_type, status, created_by
            ) VALUES (?, ?, ?, ?, 'active', ?)
            ON CONFLICT(chat_id, thread_id) DO UPDATE SET
                subject = excluded.subject,
                topic_type = excluded.topic_type,
                status = 'active',
                created_by = excluded.created_by,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (chat_id, thread_id, subject, topic_type, created_by),
        )
        row = conn.execute(
            "SELECT * FROM telegram_topics WHERE chat_id = ? AND thread_id = ?",
            (chat_id, thread_id),
        ).fetchone()
        return dict(row)


def get_telegram_topic(chat_id, thread_id, active_only=True, db_path=DB_PATH):
    chat_id = _forum_chat_idni_tekshirish(chat_id)
    thread_id = _forum_thread_idni_tekshirish(thread_id)
    if not isinstance(active_only, bool):
        raise ValueError("active_only qiymati mantiqiy bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if active_only:
            row = conn.execute(
                """
                SELECT * FROM telegram_topics
                WHERE chat_id = ? AND thread_id = ? AND status = 'active'
                """,
                (chat_id, thread_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM telegram_topics WHERE chat_id = ? AND thread_id = ?",
                (chat_id, thread_id),
            ).fetchone()
        return dict(row) if row is not None else None


def get_telegram_topics(chat_id, active_only=True, db_path=DB_PATH):
    chat_id = _forum_chat_idni_tekshirish(chat_id)
    if not isinstance(active_only, bool):
        raise ValueError("active_only qiymati mantiqiy bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if active_only:
            rows = conn.execute(
                """
                SELECT * FROM telegram_topics
                WHERE chat_id = ? AND status = 'active'
                ORDER BY subject COLLATE NOCASE, thread_id
                """,
                (chat_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM telegram_topics WHERE chat_id = ? ORDER BY subject COLLATE NOCASE, thread_id",
                (chat_id,),
            ).fetchall()
        return [dict(row) for row in rows]


def unbind_telegram_topic(chat_id, thread_id, db_path=DB_PATH):
    """Topikni o'chirmay nofaol qiladi, shunda eski ID va audit ma'lumoti qoladi."""
    chat_id = _forum_chat_idni_tekshirish(chat_id)
    thread_id = _forum_thread_idni_tekshirish(thread_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE telegram_topics
            SET status = 'inactive', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE chat_id = ? AND thread_id = ? AND status = 'active'
            """,
            (chat_id, thread_id),
        )
        if cursor.rowcount != 1:
            return None
        row = conn.execute(
            "SELECT * FROM telegram_topics WHERE chat_id = ? AND thread_id = ?",
            (chat_id, thread_id),
        ).fetchone()
        return dict(row) if row is not None else None


def _vazifa_idini_tekshirish(task_id):
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id < 1:
        raise ValueError("Vazifa ID raqami 1 yoki undan katta butun son bo'lishi kerak.")
    return task_id


def get_task_telegram_topic(task_id, active_only=False, db_path=DB_PATH):
    """Vazifa topigini, kerak bo'lsa faqat faol holatini qaytaradi."""
    task_id = _vazifa_idini_tekshirish(task_id)
    if not isinstance(active_only, bool):
        raise ValueError("active_only qiymati mantiqiy bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if active_only:
            row = conn.execute(
                """
                SELECT * FROM telegram_topics
                WHERE task_id = ? AND status = 'active'
                """,
                (task_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM telegram_topics WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        return dict(row) if row is not None else None


def bind_task_telegram_topic(
    task_id, chat_id, thread_id, subject, created_by, topic_link=None, db_path=DB_PATH
):
    """Vazifaga topikni biriktiradi; takroriy chaqiriq mavjud bog'lanishni qaytaradi."""
    task_id = _vazifa_idini_tekshirish(task_id)
    chat_id = _forum_chat_idni_tekshirish(chat_id)
    thread_id = _forum_thread_idni_tekshirish(thread_id)
    subject = _matnni_tekshirish(subject, "Topik nomi")
    if len(subject) > 120:
        raise ValueError("Topik nomi 120 belgidan oshmasligi kerak.")
    if any(ord(belgi) < 32 for belgi in subject):
        raise ValueError("Topik nomida boshqaruv belgilaridan foydalanmang.")
    created_by = _telegram_user_idni_tekshirish(created_by)
    if topic_link is not None:
        topic_link = _matnni_tekshirish(topic_link, "Topik havolasi")
        if not topic_link.startswith("https://t.me/"):
            raise ValueError("Topik havolasi Telegram t.me manzili bo'lishi kerak.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = conn.execute("SELECT id FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            return None
        mavjud = conn.execute(
            "SELECT * FROM telegram_topics WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if mavjud is not None:
            return dict(mavjud)

        thread_binding = conn.execute(
            "SELECT * FROM telegram_topics WHERE chat_id = ? AND thread_id = ?",
            (chat_id, thread_id),
        ).fetchone()
        if thread_binding is None:
            conn.execute(
                """
                INSERT INTO telegram_topics (
                    chat_id, thread_id, task_id, subject, topic_type, status,
                    topic_link, created_by
                ) VALUES (?, ?, ?, ?, 'task', 'active', ?, ?)
                """,
                (chat_id, thread_id, task_id, subject, topic_link, created_by),
            )
        else:
            if thread_binding["status"] != "active" or thread_binding["task_id"] is not None:
                raise DatabaseConstraintError(
                    "Yangi vazifa topigini boshqa topik bog'lanishiga biriktirib bo'lmadi."
                )
            conn.execute(
                """
                UPDATE telegram_topics
                SET task_id = ?, subject = ?, topic_type = 'task',
                    topic_link = ?, created_by = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE chat_id = ? AND thread_id = ?
                """,
                (task_id, subject, topic_link, created_by, chat_id, thread_id),
            )
        row = conn.execute(
            "SELECT * FROM telegram_topics WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def archive_task_telegram_topic(task_id, db_path=DB_PATH):
    """Topikni yopilgan deb arxivlaydi; havola va bog'lanish qatori saqlanadi."""
    task_id = _vazifa_idini_tekshirish(task_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE telegram_topics
            SET status = 'closed',
                closed_at = COALESCE(closed_at, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE task_id = ? AND status = 'active'
            """,
            (task_id,),
        )
        row = conn.execute(
            "SELECT * FROM telegram_topics WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def import_tasks_from_json(vazifalar, source_path, source_sha256, db_path=DB_PATH):
    """Migratsiya yozuvlarini parametrli so'rovlar bilan bir tranzaksiyada ko'chiradi."""
    initialize_database(db_path)
    task_ids = []
    oldin_bajarilgan = False

    with connection_manager(db_path) as conn:
        qayd = conn.execute(
            "SELECT source_sha256, imported_count, task_ids_json "
            "FROM migration_log WHERE source_path = ?",
            (source_path,),
        ).fetchone()

        if qayd is not None:
            if qayd["source_sha256"] != source_sha256:
                raise MigrationConflictError(
                    "JSON migratsiyadan keyin o'zgargan. Takror yozuvlarning oldini olish uchun import to'xtatildi."
                )
            if qayd["imported_count"] != len(vazifalar):
                raise MigrationConflictError("Migratsiya qaydidagi vazifalar soni mos emas.")
            try:
                task_ids = json.loads(qayd["task_ids_json"])
            except json.JSONDecodeError as xato:
                raise MigrationConflictError("Migratsiya qaydini o'qib bo'lmadi.") from xato
            _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
            oldin_bajarilgan = True
        else:
            mavjud_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
            if mavjud_soni:
                raise MigrationConflictError(
                    "lifeos.db ichida vazifalar bor, lekin manba uchun migratsiya qaydi yo'q. "
                    "Takror yozuvlarning oldini olish uchun import qilinmadi."
                )
            for vazifa in vazifalar:
                cursor = conn.execute(
                    """
                    INSERT INTO tasks (
                        title, domain, status, priority, deadline,
                        created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vazifa["title"],
                        vazifa["domain"],
                        vazifa["status"],
                        vazifa["priority"],
                        vazifa["deadline"],
                        vazifa["created_at"],
                        vazifa["completed_at"],
                    ),
                )
                task_ids.append(cursor.lastrowid)
            _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
            conn.execute(
                """
                INSERT INTO migration_log (
                    source_path, source_sha256, imported_count,
                    task_ids_json, migrated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    source_path,
                    source_sha256,
                    len(vazifalar),
                    json.dumps(task_ids),
                    datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                ),
            )

        umumiy_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
        if not oldin_bajarilgan and umumiy_soni != len(vazifalar):
            raise MigrationConflictError("Ko'chirilgandan keyingi vazifalar soni JSON bilan mos emas.")

    if oldin_bajarilgan:
        task_ids = json.loads(qayd["task_ids_json"])
    with connection_manager(db_path) as conn:
        _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
        umumiy_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
    return {"count": len(vazifalar), "already_done": oldin_bajarilgan, "db_count": umumiy_soni}


def _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids):
    if len(vazifalar) != len(task_ids) or len(set(task_ids)) != len(task_ids):
        raise MigrationConflictError("JSON va migratsiya qaydlaridagi vazifalar soni mos emas.")
    for tartib, (kutilgan, task_id) in enumerate(zip(vazifalar, task_ids), start=1):
        qator = conn.execute(
            "SELECT title, domain, status FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if qator is None or (
            qator["title"] != kutilgan["title"]
            or qator["domain"] != kutilgan["domain"]
            or qator["status"] != kutilgan["status"]
        ):
            raise MigrationConflictError(f"{tartib}-vazifa migratsiya yozuvi bilan mos emas.")


# Oldingi darslardagi nomlar saqlanadi; ular ham shu moduldagi ulanishdan foydalanadi.
def db_ulaning(db_path=DB_PATH):
    return connection_manager(db_path)


def bazani_yaratish(db_path=DB_PATH):
    return initialize_database(db_path)


def sinov_bazasini_yaratish(db_path=TEST_DB_PATH):
    return initialize_database(db_path)


def vazifa_qoshish(title, domain="Umumiy", priority=2, deadline=None, db_path=DB_PATH):
    return add_task(title, domain, priority, deadline, db_path)["id"]


def vazifalarni_yuklash(db_path=DB_PATH):
    return get_tasks(db_path=db_path)


def vazifani_olish(task_id, db_path=DB_PATH):
    return get_task(task_id, db_path)


def vazifani_bajarildi_deb_belgilash(task_id, db_path=DB_PATH):
    return complete_task(task_id, db_path)


def vazifa_holatini_almashtirish(task_id, db_path=DB_PATH):
    return toggle_task_status(task_id, db_path)


def vazifani_tahrirlash(task_id, title=None, domain=None, db_path=DB_PATH):
    return update_task(task_id, title=title, domain=domain, db_path=db_path)


def vazifani_ochirish(task_id, db_path=DB_PATH):
    return delete_task(task_id, db_path)


def upsert_channel_registry(rows, db_path=DB_PATH):
    """Blueprint kanal ma'lumotlarini SRC kodi bo'yicha takrorlamasdan yangilaydi."""
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("Manbalar ro'yxati bo'sh bo'lmasligi kerak.")
    tayyor = []
    bugun = date.today().isoformat()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Har bir manba yozuvi maydonlardan tuzilgan bo'lishi kerak.")
        code = _matnni_tekshirish(row.get("source_code"), "SRC kodi")
        if not re.fullmatch(r"SRC-(0[1-9]|1[0-8])", code):
            raise ValueError("SRC kodi SRC-01 dan SRC-18 gacha bo'lishi kerak.")
        name = _matnni_tekshirish(row.get("name"), "Kanal nomi")
        area = _matnni_tekshirish(row.get("area"), "Soha")
        mode = _matnni_tekshirish(row.get("monitoring_mode"), "Kuzatuv rejimi")
        if mode not in {"COURSE_INGEST", "MONITOR_NEWS", "CONDITIONAL_COURSE"}:
            raise ValueError("Kuzatuv rejimi Blueprintdagi ruxsat etilgan qiymatlardan biri bo'lishi kerak.")
        goal_rule = _matnni_tekshirish(row.get("goal_rule"), "Maqsad qoidasi")
        original_url = row.get("original_url")
        if original_url is not None:
            original_url = _matnni_tekshirish(original_url, "Asl havola")
        platform_status = row.get("platform_permission_status", "unknown")
        if platform_status not in {"unknown", "reviewed_and_allowed", "denied"}:
            raise ValueError("Platforma sharti unknown, reviewed_and_allowed yoki denied bo'lishi kerak.")
        platform_source = row.get("platform_permission_source", TELEGRAM_CONTENT_LICENSE_URL)
        content_status = row.get("content_permission_status", "unknown")
        if content_status not in {"unknown", "approved", "denied"}:
            raise ValueError("Kontent egasi ruxsati unknown, approved yoki denied bo'lishi kerak.")
        content_source = row.get("content_permission_source")
        acquisition_method = row.get("acquisition_method")
        if platform_status == "reviewed_and_allowed" and not platform_source:
            raise ValueError("Platforma sharti ruxsat etilganda uning tekshiruv manbasi ham kiritilsin.")
        if content_status == "approved" and not content_source:
            raise ValueError("Kontent egasi ruxsati tasdiqlanganda uning dalil manbasi ham kiritilsin.")
        if (
            (platform_status == "reviewed_and_allowed" or content_status == "approved")
            and not acquisition_method
        ):
            raise ValueError("Ruxsatli materialning qanday olingani ham qayd etilsin.")
        verified_on = _sanani_tekshirish(row.get("verified_on", bugun), "Tekshiruv sanasi")
        tayyor.append((
            code, name, area, mode, goal_rule, original_url,
            platform_status, platform_source, content_status,
            content_source, acquisition_method, verified_on,
        ))

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO channels_registry (
                source_code, name, area, monitoring_mode, goal_rule,
                original_url, url_status, status, platform_permission_status,
                platform_permission_source, content_permission_status,
                content_permission_source, acquisition_method, verified_on
            ) VALUES (?, ?, ?, ?, ?, ?,
                CASE WHEN ? IS NULL THEN 'unresolved' ELSE 'provided' END,
                'catalog_only', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_code) DO UPDATE SET
                name = excluded.name,
                area = excluded.area,
                monitoring_mode = excluded.monitoring_mode,
                goal_rule = excluded.goal_rule,
                original_url = COALESCE(excluded.original_url, channels_registry.original_url),
                url_status = CASE
                    WHEN excluded.original_url IS NULL THEN channels_registry.url_status
                    ELSE 'provided'
                END,
                platform_permission_status = CASE
                    WHEN excluded.platform_permission_status = 'unknown' THEN channels_registry.platform_permission_status
                    ELSE excluded.platform_permission_status
                END,
                platform_permission_source = COALESCE(
                    excluded.platform_permission_source,
                    channels_registry.platform_permission_source
                ),
                content_permission_status = CASE
                    WHEN excluded.content_permission_status = 'unknown' THEN channels_registry.content_permission_status
                    ELSE excluded.content_permission_status
                END,
                content_permission_source = COALESCE(
                    excluded.content_permission_source,
                    channels_registry.content_permission_source
                ),
                acquisition_method = COALESCE(
                    excluded.acquisition_method, channels_registry.acquisition_method
                ),
                verified_on = excluded.verified_on,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            [
                (
                    code, name, area, mode, rule, url, url,
                    platform_status, platform_source, content_status,
                    content_source, acquisition_method, checked_on,
                )
                for (
                    code, name, area, mode, rule, url, platform_status,
                    platform_source, content_status, content_source,
                    acquisition_method, checked_on,
                ) in tayyor
            ],
        )
        return conn.execute(
            "SELECT COUNT(*) AS soni FROM channels_registry"
        ).fetchone()["soni"]


def get_channels_registry(db_path=DB_PATH):
    """Qaytarilgan kanal manbalarini SRC kodi bo'yicha tartiblaydi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM channels_registry ORDER BY source_code"
        ).fetchall()
        return [dict(row) for row in rows]


def _dayjest_web_havolasini_tekshirish(qiymat, nom):
    parsed = urlparse(qiymat)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host:
        raise ValueError(f"{nom} http yoki https havolasi bo'lishi kerak.")
    if any(host == domen or host.endswith("." + domen) for domen in ("telegram.org", "t.me", "telegram.me")):
        raise ValueError("Telegram postlari dayjest importi uchun qabul qilinmaydi.")
    if parsed.username or parsed.password:
        raise ValueError(f"{nom} ichida kirish ma'lumotlari bo'lmasligi kerak.")
    return qiymat


def import_authorized_digest(source, items, confirmed_by, cursor, db_path=DB_PATH):
    """Egasi ruxsat bergan, Telegramdan olinmagan dayjest faylini atomar import qiladi."""
    if not isinstance(source, dict):
        raise ValueError("Manba ma'lumotlari lug'at bo'lishi kerak.")
    source_key = _matnni_tekshirish(source.get("source_key"), "Manba kaliti")
    source_kind = source.get("source_kind")
    if source_kind not in {"official_page", "official_feed", "owner_file"}:
        raise ValueError("Telegram postlari dayjest importi uchun qabul qilinmaydi.")
    publisher = _matnni_tekshirish(source.get("publisher"), "Nashriyot nomi")
    original_url = source.get("original_url")
    if original_url is not None:
        original_url = _matnni_tekshirish(original_url, "Manbaning asl havolasi")
    platform_status = source.get("platform_permission_status")
    if platform_status != ("not_applicable" if source_kind == "owner_file" else "reviewed_and_allowed"):
        raise ValueError("Platformadan foydalanish sharti tasdiqlanmagan.")
    platform_source = _matnni_tekshirish(
        source.get("platform_permission_source"), "Platforma sharti manbasi"
    )
    content_status = source.get("content_permission_status")
    if content_status != "approved":
        raise ValueError("Kontent egasining ruxsati tasdiqlanmagan; import rad etildi.")
    content_source = _matnni_tekshirish(
        source.get("content_permission_source"), "Kontent ruxsati manbasi"
    )
    acquisition = source.get("acquisition_method")
    kutilgan_usullar = {
        "official_page": {"manual_metadata"},
        "official_feed": {"official_feed_export"},
        "owner_file": {"owner_provided_file"},
    }
    if acquisition not in kutilgan_usullar[source_kind]:
        raise ValueError("Materialni olish usuli manba turiga mos kelmaydi.")
    if isinstance(confirmed_by, bool) or not isinstance(confirmed_by, int) or confirmed_by < 1:
        raise ValueError("Ruxsatni tasdiqlagan egasining Telegram ID si noto'g'ri.")
    cursor = _matnni_tekshirish(cursor, "Oxirgi muvaffaqiyatli o'qish belgisi")
    if len(source_key) > 255 or len(publisher) > 200 or len(cursor) > 500:
        raise ValueError("Manba kaliti, nashriyot yoki o'qish belgisi belgilangan uzunlikdan oshdi.")
    if source_kind == "owner_file" and original_url is not None:
        raise ValueError("Mahalliy egasi bergan fayl uchun asl manba havolasini manba turi sifatida ishlatmang.")
    if source_kind != "owner_file" and original_url is None:
        raise ValueError("Rasmiy sahifa yoki tasma uchun asl havola talab qilinadi.")
    if original_url is not None:
        _dayjest_web_havolasini_tekshirish(original_url, "Manbaning asl havolasi")
    if source_kind != "owner_file":
        _dayjest_web_havolasini_tekshirish(platform_source, "Platforma sharti manbasi")
    if not isinstance(items, (list, tuple)) or not 1 <= len(items) <= 200:
        raise ValueError("Dayjest faylida 1 dan 200 tagacha e'lon bo'lishi kerak.")

    tayyor = []
    tashqi_ids = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Har bir e'lon yozuvi maydonlardan tuzilgan bo'lishi kerak.")
        external_id = _matnni_tekshirish(item.get("external_id"), "E'lon ID si")
        if external_id in tashqi_ids:
            raise ValueError("Bitta faylda takroriy e'lon ID si bor.")
        tashqi_ids.add(external_id)
        item_type = item.get("item_type")
        if item_type not in {"grant", "ad", "news"}:
            raise ValueError("E'lon turi grant, ad yoki news bo'lishi kerak.")
        title = _matnni_tekshirish(item.get("title"), "E'lon sarlavhasi")
        item_url = _matnni_tekshirish(item.get("original_url"), "E'lonning asl havolasi")
        _dayjest_web_havolasini_tekshirish(item_url, "E'lonning asl havolasi")
        published_date = _sanani_tekshirish(item.get("published_date"), "E'lon sanasi")
        deadline = _sanani_tekshirish(item.get("deadline"), "Muddat")
        reason = _matnni_tekshirish(item.get("importance_reason"), "Ahamiyat sababi")
        summary = item.get("summary", "")
        if not isinstance(summary, str):
            raise ValueError("Qisqa mazmun matn bo'lishi kerak.")
        summary = summary.strip()
        if len(external_id) > 255 or len(title) > 300 or len(item_url) > 2000 or len(reason) > 1000 or len(summary) > 4000:
            raise ValueError("E'lon maydonlaridan biri belgilangan uzunlikdan oshdi.")
        tayyor.append((external_id, item_type, title, item_url, published_date, deadline, reason, summary))

    initialize_database(db_path)
    added = updated = unchanged = 0
    with connection_manager(db_path) as conn:
        old_source = conn.execute(
            "SELECT source_kind FROM digest_sources WHERE source_key = ?", (source_key,)
        ).fetchone()
        if old_source is not None and old_source["source_kind"] != source_kind:
            raise ValueError("Mavjud manba kaliti boshqa manba turiga bog'langan.")
        conn.execute(
            """
            INSERT INTO digest_sources (
                source_key, source_kind, publisher, original_url,
                platform_permission_status, platform_permission_source,
                content_permission_status, content_permission_source,
                acquisition_method, permission_confirmed_by
            ) VALUES (?, ?, ?, ?, ?, ?, 'approved', ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                publisher = excluded.publisher,
                original_url = excluded.original_url,
                platform_permission_status = excluded.platform_permission_status,
                platform_permission_source = excluded.platform_permission_source,
                content_permission_status = 'approved',
                content_permission_source = excluded.content_permission_source,
                acquisition_method = excluded.acquisition_method,
                permission_confirmed_by = excluded.permission_confirmed_by,
                permission_confirmed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (
                source_key, source_kind, publisher, original_url,
                platform_status, platform_source, content_source,
                acquisition, confirmed_by,
            ),
        )
        for item in tayyor:
            external_id, item_type, title, item_url, published_date, deadline, reason, summary = item
            old = conn.execute(
                """
                SELECT item_type, title, original_url, published_date, deadline,
                       importance_reason, summary
                FROM digest_items WHERE source_key = ? AND external_id = ?
                """,
                (source_key, external_id),
            ).fetchone()
            if old is None:
                conn.execute(
                    """
                    INSERT INTO digest_items (
                        source_key, external_id, item_type, title, original_url,
                        published_date, deadline, importance_reason, summary
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (source_key, *item),
                )
                added += 1
            elif tuple(old) == item[1:]:
                unchanged += 1
            else:
                conn.execute(
                    """
                    UPDATE digest_items SET
                        item_type = ?, title = ?, original_url = ?,
                        published_date = ?, deadline = ?, importance_reason = ?,
                        summary = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE source_key = ? AND external_id = ?
                    """,
                    (*item[1:], source_key, external_id),
                )
                updated += 1
        conn.execute(
            """
            UPDATE digest_sources SET last_success_cursor = ?,
                last_success_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE source_key = ?
            """,
            (cursor, source_key),
        )
    return {
        "source_key": source_key,
        "added": added,
        "updated": updated,
        "unchanged": unchanged,
        "cursor": cursor,
    }


def get_digest_sources(db_path=DB_PATH):
    """Ruxsati, olish usuli va oxirgi muvaffaqiyatli belgisi bilan dayjest manbalarini oladi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM digest_sources ORDER BY publisher COLLATE NOCASE, source_key"
        ).fetchall()
        return [dict(row) for row in rows]


def get_digest_items(item_type=None, limit=50, db_path=DB_PATH):
    """Faqat ruxsati tasdiqlangan dayjest yozuvlarini tur bo'yicha qaytaradi."""
    if item_type is not None and item_type not in {"grant", "ad", "news"}:
        raise ValueError("E'lon filtri grant, ad yoki news bo'lishi kerak.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("Dayjest chegarasi 1 dan 200 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        sql = """
            SELECT i.*, s.publisher, s.source_kind, s.original_url AS source_url,
                   s.content_permission_status, s.content_permission_source,
                   s.platform_permission_status, s.platform_permission_source,
                   s.acquisition_method, s.permission_confirmed_at, s.last_success_at
            FROM digest_items AS i
            JOIN digest_sources AS s ON s.source_key = i.source_key
            WHERE s.content_permission_status = 'approved'
              AND s.platform_permission_status IN ('reviewed_and_allowed', 'not_applicable')
        """
        params = []
        if item_type is not None:
            sql += " AND i.item_type = ?"
            params.append(item_type)
        sql += " ORDER BY COALESCE(i.published_date, '') DESC, i.id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


_MEDIA_NUMBER_PATTERN = re.compile(r"(?<![\w])\d+(?:[.,]\d+)*(?:%|(?=\b))", re.UNICODE)
_MEDIA_VERIFIED_LINE_PATTERN = re.compile(
    r"^\s*Tekshirilgan raqamlar\s*:\s*(.+?)\s*$", re.IGNORECASE
)
_MEDIA_DESTINATIONS = {
    "telegram": "Fiscaluxe Telegram manzili sozlanmagan",
    "instagram": "Fiscaluxe Instagram manzili sozlanmagan",
    "youtube": "Fiscaluxe YouTube manzili sozlanmagan",
}


def _fiscaluxe_media_source_row(conn, source_item_id):
    row = conn.execute(
        """
        SELECT i.*, s.publisher, s.source_kind, s.original_url AS source_registry_url,
               s.content_permission_status, s.content_permission_source,
               s.platform_permission_status, s.platform_permission_source,
               s.acquisition_method, s.permission_confirmed_by, s.permission_confirmed_at
        FROM digest_items AS i
        JOIN digest_sources AS s ON s.source_key = i.source_key
        WHERE i.id = ?
          AND i.item_type = 'news'
          AND s.content_permission_status = 'approved'
          AND s.platform_permission_status IN ('reviewed_and_allowed', 'not_applicable')
        """,
        (source_item_id,),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    if not item.get("published_date"):
        raise ValueError("Media manbasi uchun nashr sanasi ko'rsatilmagan.")
    try:
        date.fromisoformat(item["published_date"])
    except (TypeError, ValueError):
        raise ValueError("Media manbasining nashr sanasi yaroqsiz.") from None
    if not item.get("summary", "").strip():
        raise ValueError("Media manbasida egasi tasdiqlagan mazmunli xulosa yo'q.")
    _dayjest_web_havolasini_tekshirish(item["original_url"], "Asl manba havolasi")
    tekshiruv_qatorlari = [
        match.group(1).strip()
        for qator in item["summary"].splitlines()
        if (match := _MEDIA_VERIFIED_LINE_PATTERN.fullmatch(qator))
    ]
    if len(tekshiruv_qatorlari) != 1:
        raise ValueError(
            "Xulosada alohida 'Tekshirilgan raqamlar: ...' qatori bo'lishi kerak."
        )
    raqamlar = list(dict.fromkeys(_MEDIA_NUMBER_PATTERN.findall(tekshiruv_qatorlari[0])))
    if not raqamlar:
        raise ValueError("Tekshirilgan raqamlar qatorida kamida bitta raqam bo'lishi kerak.")
    item["source_url"] = item["original_url"]
    item["checked_facts_line"] = "Tekshirilgan raqamlar: " + tekshiruv_qatorlari[0]
    item["verified_figures"] = raqamlar
    fingerprint_fields = (
        "source_key", "external_id", "title", "source_url", "published_date",
        "importance_reason", "summary", "publisher", "content_permission_source",
        "platform_permission_source", "content_permission_status",
        "platform_permission_status", "acquisition_method",
    )
    fingerprint_payload = json.dumps(
        {key: item.get(key) for key in fingerprint_fields},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    item["source_fingerprint"] = hashlib.sha256(fingerprint_payload.encode("utf-8")).hexdigest()
    return item


def get_fiscaluxe_media_source(source_item_id, db_path=DB_PATH):
    source_item_id = _musbat_butun_sonni_tekshirish(source_item_id, "Dayjest manbasi ID si")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _fiscaluxe_media_source_row(conn, source_item_id)


def _fiscaluxe_media_campaign_state(conn, row):
    result = dict(row)
    result["verified_figures"] = json.loads(result.pop("verified_figures_json"))
    try:
        current_source = _fiscaluxe_media_source_row(conn, result["source_digest_item_id"])
    except ValueError:
        current_source = None
    result["source_valid"] = bool(
        current_source
        and current_source["source_fingerprint"] == result["source_fingerprint"]
    )
    result["posts"] = {}
    for platform in ("telegram", "instagram", "youtube"):
        item_id = result[f"{platform}_queue_id"]
        item = conn.execute(
            "SELECT id, brand, platform, destination, scheduled_at, status, version, content "
            "FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, result["owner_id"]),
        ).fetchone()
        if item is not None:
            result["posts"][platform] = dict(item)
    return result


def create_fiscaluxe_media_campaign(
    owner_id,
    source_item_id,
    source_fingerprint,
    instagram_format,
    youtube_format,
    posts,
    db_path=DB_PATH,
):
    """Uch platforma qoralamasini, manba faktlarini va bog'lanishlarini atomar saqlaydi."""
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    source_item_id = _musbat_butun_sonni_tekshirish(source_item_id, "Dayjest manbasi ID si")
    if not isinstance(source_fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", source_fingerprint):
        raise ValueError("Media manbasi tekshiruv izi yaroqsiz.")
    if instagram_format not in {"karusel", "reels"}:
        raise ValueError("Instagram formati karusel yoki reels bo'lishi kerak.")
    if youtube_format not in {"shorts", "video5"}:
        raise ValueError("YouTube formati shorts yoki video5 bo'lishi kerak.")
    if not isinstance(posts, (list, tuple)) or len(posts) != 3:
        raise ValueError("Media kampaniyasida aynan uchta platforma qoralamasi bo'lishi kerak.")

    checked_posts = {}
    for post in posts:
        if not isinstance(post, dict):
            raise ValueError("Har bir platforma qoralamasi maydonlardan tuzilishi kerak.")
        platform = post.get("platform")
        if platform not in _MEDIA_DESTINATIONS or platform in checked_posts:
            raise ValueError("Telegram, Instagram va YouTube uchun bittadan qoralama kerak.")
        fields = post.get("public_fields")
        platform_value, destination, destination_key, scheduled_at, fields_json, content, content_sha256 = (
            _content_queue_kiritishni_tekshirish(
                created_by=owner_id,
                brand="Fiscaluxe",
                platform=platform,
                destination=_MEDIA_DESTINATIONS[platform],
                scheduled_at=post.get("scheduled_at"),
                public_fields=fields,
            )
        )
        safe_fields = json.loads(fields_json)
        if safe_fields.get("source_urls") is None or len(safe_fields["source_urls"]) != 1:
            raise ValueError("Har bir platforma qoralamasida bitta asl manba havolasi bo'lishi kerak.")
        checked_posts[platform] = {
            "platform": platform_value,
            "destination": destination,
            "destination_key": destination_key,
            "scheduled_at": scheduled_at,
            "fields_json": fields_json,
            "content": content,
            "content_sha256": content_sha256,
        }
    if set(checked_posts) != set(_MEDIA_DESTINATIONS):
        raise ValueError("Telegram, Instagram va YouTube qoralamalari to'liq bo'lishi kerak.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        source = _fiscaluxe_media_source_row(conn, source_item_id)
        if source is None:
            raise ValueError("Ruxsati tasdiqlangan yangilik manbasi topilmadi.")
        if source["source_fingerprint"] != source_fingerprint:
            raise ValueError("Manba o'zgargan; yangi ma'lumotni ko'rib, qoralamani qayta tuzing.")

        campaign_data = {
            "owner_id": owner_id,
            "source_item_id": source_item_id,
            "source_fingerprint": source_fingerprint,
            "instagram_format": instagram_format,
            "youtube_format": youtube_format,
            "times": {key: value["scheduled_at"] for key, value in checked_posts.items()},
        }
        campaign_key = hashlib.sha256(
            json.dumps(campaign_data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        prior = conn.execute(
            "SELECT * FROM fiscaluxe_media_campaigns WHERE owner_id = ? AND campaign_key = ?",
            (owner_id, campaign_key),
        ).fetchone()
        if prior is not None:
            return _fiscaluxe_media_campaign_state(conn, prior)

        queue_ids = {}
        for platform, post in checked_posts.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO content_queue (
                    created_by, brand, platform, destination, destination_key,
                    public_fields_json, content, content_sha256, scheduled_at,
                    source_type, source_reference, source_key, channel_type
                ) VALUES (?, 'Fiscaluxe', ?, ?, ?, ?, ?, ?, ?, 'manual', NULL, NULL, NULL)
                """,
                (
                    owner_id, platform, post["destination"], post["destination_key"],
                    post["fields_json"], post["content"], post["content_sha256"], post["scheduled_at"],
                ),
            )
            queue_row = conn.execute(
                """
                SELECT * FROM content_queue
                WHERE created_by = ? AND brand = 'Fiscaluxe' AND platform = ?
                  AND destination_key = ? AND content_sha256 = ? AND scheduled_at = ?
                  AND status NOT IN ('rejected', 'cancelled')
                ORDER BY id LIMIT 1
                """,
                (
                    owner_id, platform, post["destination_key"],
                    post["content_sha256"], post["scheduled_at"],
                ),
            ).fetchone()
            if queue_row is None:
                raise DatabaseOperationError("Fiscaluxe platforma qoralamasi saqlanmadi.")
            if queue_row["status"] == "draft":
                token = secrets.token_urlsafe(12)
                fingerprint = _content_queue_fingerprint(queue_row)
                conn.execute(
                    """
                    UPDATE content_queue SET status = 'pending_approval', confirmation_token = ?,
                        approval_fingerprint = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ? AND created_by = ? AND version = 1 AND status = 'draft'
                    """,
                    (token, fingerprint, queue_row["id"], owner_id),
                )
                queue_row = conn.execute(
                    "SELECT * FROM content_queue WHERE id = ?", (queue_row["id"],)
                ).fetchone()
            queue_ids[platform] = queue_row["id"]

        cursor = conn.execute(
            """
            INSERT INTO fiscaluxe_media_campaigns (
                owner_id, source_digest_item_id, source_key, external_id, source_kind,
                source_title, source_publisher, source_url, content_permission_source,
                platform_permission_status, platform_permission_source, acquisition_method,
                permission_confirmed_at, published_date,
                source_summary, checked_facts_line, verified_figures_json,
                source_fingerprint, instagram_format, youtube_format, campaign_key,
                telegram_queue_id, instagram_queue_id, youtube_queue_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_id, source_item_id, source["source_key"], source["external_id"],
                source["source_kind"], source["title"], source["publisher"], source["source_url"],
                source["content_permission_source"], source["platform_permission_status"],
                source["platform_permission_source"], source["acquisition_method"],
                source["permission_confirmed_at"], source["published_date"],
                source["summary"], source["checked_facts_line"],
                json.dumps(source["verified_figures"], ensure_ascii=False),
                source_fingerprint,
                instagram_format, youtube_format, campaign_key,
                queue_ids["telegram"], queue_ids["instagram"], queue_ids["youtube"],
            ),
        )
        row = conn.execute(
            "SELECT * FROM fiscaluxe_media_campaigns WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _fiscaluxe_media_campaign_state(conn, row)


def get_fiscaluxe_media_campaign(campaign_id, owner_id, db_path=DB_PATH):
    campaign_id = _musbat_butun_sonni_tekshirish(campaign_id, "Media kampaniya ID si")
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM fiscaluxe_media_campaigns WHERE id = ? AND owner_id = ?",
            (campaign_id, owner_id),
        ).fetchone()
        return _fiscaluxe_media_campaign_state(conn, row) if row is not None else None


def get_fiscaluxe_media_campaign_for_queue(queue_id, owner_id, db_path=DB_PATH):
    queue_id = _musbat_butun_sonni_tekshirish(queue_id, "Kontent ID raqami")
    owner_id = _telegram_user_idni_tekshirish(owner_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM fiscaluxe_media_campaigns
            WHERE owner_id = ? AND (
                telegram_queue_id = ? OR instagram_queue_id = ? OR youtube_queue_id = ?
            )
            """,
            (owner_id, queue_id, queue_id, queue_id),
        ).fetchone()
        return _fiscaluxe_media_campaign_state(conn, row) if row is not None else None


def upsert_course_catalog(source_code, materials, imported_by, db_path=DB_PATH):
    """Mahalliy kurs fayllari va ularning ruxsat metama'lumotlarini yangilaydi."""
    source_code = _matnni_tekshirish(source_code, "SRC kodi")
    if not re.fullmatch(r"SRC-(0[1-9]|1[0-8])", source_code):
        raise ValueError("SRC kodi SRC-01 dan SRC-18 gacha bo'lishi kerak.")
    if isinstance(imported_by, bool) or not isinstance(imported_by, int) or imported_by < 1:
        raise ValueError("Importni bajargan egasining ID si musbat bo'lishi kerak.")
    if not isinstance(materials, (list, tuple)) or not 1 <= len(materials) <= 500:
        raise ValueError("Kurs katalogida 1 dan 500 tagacha material bo'lishi kerak.")

    normalized = []
    seen_material_ids = set()
    for item in materials:
        if not isinstance(item, dict) or item.get("source_code") != source_code:
            raise ValueError("Har bir material so'ralgan SRC kodiga bog'langan bo'lishi kerak.")
        material_id = _matnni_tekshirish(item.get("material_id"), "Material ID si")
        lesson_key = _matnni_tekshirish(item.get("lesson_key"), "Dars kaliti")
        if material_id in seen_material_ids:
            raise ValueError("Katalogda takroriy material ID si bor.")
        seen_material_ids.add(material_id)
        if not re.fullmatch(r"[0-9a-f]{32}", lesson_key):
            raise ValueError("Dars kaliti 32 kichik o'n oltilik belgidan iborat bo'lishi kerak.")
        course_name = _matnni_tekshirish(item.get("course_name"), "Kurs nomi")
        module_name = _matnni_tekshirish(item.get("module_name"), "Modul nomi")
        lesson_title = _matnni_tekshirish(item.get("lesson_title"), "Dars nomi")
        lesson_number = item.get("lesson_number")
        if isinstance(lesson_number, bool) or not isinstance(lesson_number, int) or lesson_number < 1:
            raise ValueError("Dars tartib raqami musbat butun son bo'lishi kerak.")
        lesson_summary = item.get("lesson_summary", "")
        if not isinstance(lesson_summary, str) or len(lesson_summary) > 4000:
            raise ValueError("Dars izohi 4000 belgidan oshmasligi kerak.")
        material_type = item.get("material_type")
        if material_type not in {"pdf", "slayd", "video", "audio", "matn", "hujjat", "rasm", "boshqa"}:
            raise ValueError("Material turi qo'llab-quvvatlanmaydi.")
        local_path = _matnni_tekshirish(item.get("local_path"), "Mahalliy fayl yo'li")
        if os.path.isabs(local_path) or ".." in local_path.replace("\\", "/").split("/"):
            raise ValueError("Mahalliy fayl yo'li nisbiy bo'lishi va kurs papkasidan chiqmasligi kerak.")
        original_source = _matnni_tekshirish(item.get("original_source"), "Asl material manbasi")
        permission_status = item.get("permission_status", "unknown")
        if permission_status not in {"unknown", "approved", "denied"}:
            raise ValueError("Ruxsat holati unknown, approved yoki denied bo'lishi kerak.")
        permission_source = item.get("permission_source")
        acquisition_method = item.get("acquisition_method")
        if permission_status == "approved":
            permission_source = _matnni_tekshirish(permission_source, "Ruxsat dalili manbasi")
            if acquisition_method not in {"owner_provided_file", "course_owner_export", "licensed_download"}:
                raise ValueError("Tasdiqlangan materialning olish usuli ruxsat etilmagan.")
        elif acquisition_method is not None and acquisition_method not in {
            "owner_provided_file", "course_owner_export", "licensed_download"
        }:
            raise ValueError("Materialni olish usuli noto'g'ri.")
        size = item.get("file_size_bytes")
        modified_ns = item.get("file_modified_ns")
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (size, modified_ns)):
            raise ValueError("Fayl hajmi yoki o'zgargan vaqt belgisi noto'g'ri.")
        for value, maximum, label in (
            (material_id, 100, "Material ID si"), (course_name, 200, "Kurs nomi"),
            (module_name, 200, "Modul nomi"), (lesson_title, 300, "Dars nomi"),
            (local_path, 500, "Fayl yo'li"), (original_source, 1000, "Asl manba"),
        ):
            if len(value) > maximum:
                raise ValueError(f"{label} {maximum} belgidan oshmasligi kerak.")
        normalized.append({
            "source_code": source_code,
            "lesson_key": lesson_key,
            "course_name": course_name,
            "module_name": module_name,
            "lesson_number": lesson_number,
            "lesson_title": lesson_title,
            "lesson_summary": lesson_summary.strip(),
            "material_id": material_id,
            "material_type": material_type,
            "local_path": local_path.replace("\\", "/"),
            "original_source": original_source,
            "file_size_bytes": size,
            "file_modified_ns": modified_ns,
            "permission_status": permission_status,
            "permission_source": permission_source.strip() if isinstance(permission_source, str) and permission_source.strip() else None,
            "acquisition_method": acquisition_method,
        })

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        source = conn.execute(
            "SELECT source_code FROM channels_registry WHERE source_code = ?", (source_code,)
        ).fetchone()
        if source is None:
            raise ValueError("Bu SRC kodi manbalar reestrida topilmadi.")
        conn.execute(
            """
            UPDATE course_material_files SET active_in_manifest = 0,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE lesson_key IN (SELECT lesson_key FROM course_lessons WHERE source_code = ?)
            """,
            (source_code,),
        )
        conn.execute(
            "UPDATE course_lessons SET active_in_manifest = 0, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE source_code = ?",
            (source_code,),
        )
        for item in normalized:
            conn.execute(
                """
                INSERT INTO course_lessons (
                    lesson_key, source_code, course_name, module_name,
                    lesson_number, lesson_title, lesson_summary, active_in_manifest
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(lesson_key) DO UPDATE SET
                    source_code = excluded.source_code,
                    course_name = excluded.course_name,
                    module_name = excluded.module_name,
                    lesson_number = excluded.lesson_number,
                    lesson_title = excluded.lesson_title,
                    lesson_summary = excluded.lesson_summary,
                    active_in_manifest = 1,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    item["lesson_key"], item["source_code"], item["course_name"],
                    item["module_name"], item["lesson_number"], item["lesson_title"],
                    item["lesson_summary"],
                ),
            )
            old_file = conn.execute(
                "SELECT lesson_key FROM course_material_files WHERE material_id = ?",
                (item["material_id"],),
            ).fetchone()
            if old_file is not None and old_file["lesson_key"] != item["lesson_key"]:
                raise ValueError("Material ID si avvalgi darsga bog'langan; yangi ID tanlang.")
            conn.execute(
                """
                INSERT INTO course_material_files (
                    material_id, lesson_key, material_type, local_path, original_source,
                    file_size_bytes, file_modified_ns, permission_status,
                    permission_source, acquisition_method, permission_confirmed_by,
                    permission_confirmed_at, active_in_manifest
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    CASE WHEN ? = 'approved' THEN ? ELSE NULL END,
                    CASE WHEN ? = 'approved' THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now') ELSE NULL END,
                    1)
                ON CONFLICT(material_id) DO UPDATE SET
                    material_type = excluded.material_type,
                    local_path = excluded.local_path,
                    original_source = excluded.original_source,
                    file_size_bytes = excluded.file_size_bytes,
                    file_modified_ns = excluded.file_modified_ns,
                    permission_status = excluded.permission_status,
                    permission_source = excluded.permission_source,
                    acquisition_method = excluded.acquisition_method,
                    permission_confirmed_by = excluded.permission_confirmed_by,
                    permission_confirmed_at = excluded.permission_confirmed_at,
                    active_in_manifest = 1,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    item["material_id"], item["lesson_key"], item["material_type"],
                    item["local_path"], item["original_source"], item["file_size_bytes"],
                    item["file_modified_ns"], item["permission_status"],
                    item["permission_source"], item["acquisition_method"],
                    item["permission_status"], imported_by, item["permission_status"],
                ),
            )
        return {
            "material_count": len(normalized),
            "lesson_count": len({item["lesson_key"] for item in normalized}),
        }


def get_course_materials(source_code, course_name=None, db_path=DB_PATH):
    """Manba bo'yicha manifestdagi kurs fayllari va huquq holatini ko'rsatadi."""
    source_code = _matnni_tekshirish(source_code, "SRC kodi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        sql = """
            SELECT l.*, f.material_id, f.material_type, f.local_path, f.original_source,
                   f.file_size_bytes, f.file_modified_ns, f.permission_status,
                   f.permission_source, f.acquisition_method, f.permission_confirmed_by,
                   f.active_in_manifest AS material_active
            FROM course_lessons AS l
            JOIN course_material_files AS f ON f.lesson_key = l.lesson_key
            WHERE l.source_code = ? AND l.active_in_manifest = 1 AND f.active_in_manifest = 1
        """
        values = [source_code]
        if course_name is not None:
            sql += " AND l.course_name = ?"
            values.append(course_name)
        sql += " ORDER BY l.course_name COLLATE NOCASE, l.module_name COLLATE NOCASE, l.lesson_number, f.material_id"
        return [dict(row) for row in conn.execute(sql, values).fetchall()]


def create_course_ingest_draft(
    source_code, course_name, lessons, excluded_material_count, created_by, db_path=DB_PATH
):
    """Tasdiqlash uchun kurs mundarijasining doimiy qoralamasini yaratadi."""
    source_code = _matnni_tekshirish(source_code, "SRC kodi")
    course_name = _matnni_tekshirish(course_name, "Kurs nomi")
    if not isinstance(lessons, list) or not lessons:
        raise ValueError("Tasdiqlash qoralamasida kamida bitta ruxsatli dars bo'lishi kerak.")
    if isinstance(excluded_material_count, bool) or not isinstance(excluded_material_count, int) or excluded_material_count < 0:
        raise ValueError("Katalogda qoladigan materiallar soni noto'g'ri.")
    if isinstance(created_by, bool) or not isinstance(created_by, int) or created_by < 1:
        raise ValueError("Qoralamani yaratgan egasining ID si noto'g'ri.")
    draft_id = uuid.uuid4().hex
    payload = json.dumps(lessons, ensure_ascii=False, separators=(",", ":"))
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO course_ingest_drafts (
                draft_id, source_code, course_name, lesson_payload_json,
                excluded_material_count, created_by
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (draft_id, source_code, course_name, payload, excluded_material_count, created_by),
        )
        row = conn.execute(
            "SELECT * FROM course_ingest_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return dict(row)


def get_course_ingest_draft(draft_id, db_path=DB_PATH):
    draft_id = _router_idni_tekshirish(draft_id, "Kurs mundarijasi qoralama ID si")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM course_ingest_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return dict(row) if row is not None else None


def cancel_course_ingest_draft(draft_id, confirmed_by, db_path=DB_PATH):
    draft_id = _router_idni_tekshirish(draft_id, "Kurs mundarijasi qoralama ID si")
    if isinstance(confirmed_by, bool) or not isinstance(confirmed_by, int) or confirmed_by < 1:
        raise ValueError("Egasining ID si noto'g'ri.")
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            UPDATE course_ingest_drafts SET status = 'cancelled',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE draft_id = ? AND created_by = ? AND status = 'draft'
            """,
            (draft_id, confirmed_by),
        )
        row = conn.execute(
            "SELECT * FROM course_ingest_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return dict(row) if row is not None else None


def confirm_course_ingest_draft(draft_id, confirmed_by, db_path=DB_PATH):
    """Tasdiqlangan darslarni bitta tranzaksiyada Brain va manba bog'lanishlariga yozadi."""
    draft_id = _router_idni_tekshirish(draft_id, "Kurs mundarijasi qoralama ID si")
    if isinstance(confirmed_by, bool) or not isinstance(confirmed_by, int) or confirmed_by < 1:
        raise ValueError("Tasdiqlagan egasining ID si noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        draft = conn.execute(
            "SELECT * FROM course_ingest_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if draft is None:
            raise DatabaseOperationError("Kurs mundarijasi qoralamasi topilmadi.")
        lessons = json.loads(draft["lesson_payload_json"])
        if draft["created_by"] != confirmed_by:
            raise DatabaseOperationError("Bu qoralamani faqat uni boshlagan ega tasdiqlashi mumkin.")
        if draft["status"] == "confirmed":
            links = []
            for item in lessons:
                link = conn.execute(
                    """
                    SELECT n.id, n.name, n.subject, n.source
                    FROM course_knowledge_links AS k
                    JOIN knowledge_nodes AS n ON n.id = k.node_id
                    WHERE k.lesson_key = ?
                    """,
                    (item["lesson_key"],),
                ).fetchone()
                if link:
                    links.append(dict(link))
            return {"draft_id": draft_id, "nodes": links, "already_confirmed": True}
        if draft["status"] != "draft":
            raise DatabaseOperationError("Bu qoralamani faqat uni boshlagan ega tasdiqlashi mumkin.")

        nodes = []
        for item in lessons:
            lesson = conn.execute(
                """
                SELECT * FROM course_lessons
                WHERE lesson_key = ? AND source_code = ? AND active_in_manifest = 1
                """,
                (item["lesson_key"], draft["source_code"]),
            ).fetchone()
            if lesson is None or any((
                lesson["course_name"] != draft["course_name"],
                lesson["course_name"] != item["course_name"],
                lesson["module_name"] != item["module_name"],
                lesson["lesson_number"] != item["lesson_number"],
                lesson["lesson_title"] != item["lesson_title"],
                lesson["lesson_summary"] != item["lesson_summary"],
            )):
                raise DatabaseOperationError("Kurs darsi manifestda o'zgargan. Yangi /ingest_channel qoralamasini oling.")
            material_ids = [record["material_id"] for record in item.get("materials", [])]
            if not material_ids:
                raise DatabaseOperationError("Dars qoralamasida manba fayli yo'q.")
            current_files = conn.execute(
                f"""
                SELECT material_id, material_type, local_path, original_source,
                       file_size_bytes, file_modified_ns, permission_status,
                       permission_source, acquisition_method
                FROM course_material_files
                WHERE lesson_key = ? AND active_in_manifest = 1
                  AND permission_status = 'approved'
                  AND material_id IN ({','.join('?' for _ in material_ids)})
                """,
                [item["lesson_key"], *material_ids],
            ).fetchall()
            if len(current_files) != len(material_ids):
                raise DatabaseOperationError("Dars manbalaridan biri endi ruxsatli emas yoki manifestda yo'q.")
            current_by_id = {row["material_id"]: dict(row) for row in current_files}
            for frozen in item["materials"]:
                current = current_by_id.get(frozen["material_id"])
                if current is None or (
                    current["material_type"] != frozen["material_type"]
                    or current["local_path"] != frozen["local_path"]
                    or current["original_source"] != frozen["original_source"]
                    or current["file_size_bytes"] != frozen["file_size_bytes"]
                    or current["file_modified_ns"] != frozen["file_modified_ns"]
                    or current["permission_source"] != frozen["permission_source"]
                    or current["acquisition_method"] != frozen["acquisition_method"]
                    or not current["permission_source"]
                    or not current["acquisition_method"]
                ):
                    raise DatabaseOperationError("Mahalliy manba o'zgargan. Yangi /ingest_channel qoralamasini oling.")

            node_source = f"Kurs materiali | {draft['source_code']} | {item['lesson_key']}"
            description = "\n".join(
                line for line in (
                    f"Kurs: {lesson['course_name']}",
                    f"Modul: {lesson['module_name']}",
                    f"Dars: {lesson['lesson_number']} — {lesson['lesson_title']}",
                    f"Izoh: {lesson['lesson_summary']}" if lesson["lesson_summary"] else "",
                ) if line
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO knowledge_nodes (
                    name, description, subject, source, next_review_date, review_count
                ) VALUES (?, ?, ?, ?, ?, 0)
                """,
                (lesson["lesson_title"], description, lesson["course_name"], node_source, _birinchi_takror_sanasi()),
            )
            node = conn.execute(
                "SELECT * FROM knowledge_nodes WHERE name = ? AND subject = ? AND source = ?",
                (lesson["lesson_title"], lesson["course_name"], node_source),
            ).fetchone()
            if node is None:
                raise DatabaseOperationError("Kurs darsini Brain yozuviga bog'lab bo'lmadi.")
            if node["description"] != description:
                conn.execute(
                    "UPDATE knowledge_nodes SET description = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
                    (description, node["id"]),
                )
            conn.execute(
                """
                INSERT INTO course_knowledge_links (
                    lesson_key, source_code, node_id, confirmed_draft_id, confirmed_by
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(lesson_key) DO UPDATE SET
                    source_code = excluded.source_code,
                    node_id = excluded.node_id,
                    confirmed_draft_id = excluded.confirmed_draft_id,
                    confirmed_by = excluded.confirmed_by,
                    confirmed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (lesson["lesson_key"], draft["source_code"], node["id"], draft_id, confirmed_by),
            )
            nodes.append({"id": node["id"], "name": lesson["lesson_title"], "subject": lesson["course_name"], "source": node_source})

        conn.execute(
            """
            UPDATE course_ingest_drafts SET status = 'confirmed', confirmed_by = ?,
                confirmed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE draft_id = ? AND status = 'draft'
            """,
            (confirmed_by, draft_id),
        )
        return {"draft_id": draft_id, "nodes": nodes, "already_confirmed": False}


def get_course_material_sources(node_id, db_path=DB_PATH):
    """Brain tuguniga bog'langan, tasdiqlangan kurs fayllarining asl manbasini qaytaradi."""
    node_id = _bilim_tuguni_idni_tekshirish(node_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT f.material_id, f.material_type, f.local_path, f.original_source,
                   f.permission_source, l.source_code, l.course_name, l.module_name,
                   l.lesson_number, l.lesson_title
            FROM course_knowledge_links AS k
            JOIN course_lessons AS l ON l.lesson_key = k.lesson_key
            JOIN course_material_files AS f ON f.lesson_key = l.lesson_key
            WHERE k.node_id = ? AND f.permission_status = 'approved'
            ORDER BY f.material_id
            """,
            (node_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def _tool_maydonini_tekshirish(value, name, maximum):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} bo'sh bo'lmasligi kerak.")
    value = value.strip()
    if len(value) > maximum or any(ord(char) < 32 for char in value):
        raise ValueError(f"{name} uzunligi yoki belgilarini tekshiring.")
    return value


def _tool_manba_havolasini_tekshirish(source_url):
    source_url = _tool_maydonini_tekshirish(source_url, "Manba havolasi", 1000)
    parsed = urlparse(source_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(char.isspace() for char in source_url)
    ):
        raise ValueError("Manba havolasi maxfiy ma'lumotsiz HTTPS manzil bo'lishi kerak.")
    return source_url


def add_tool_registry_entry(
    domain, tool_name, source_url, version, platform, created_by, db_path=DB_PATH
):
    """Vosita tavsifini yozadi yoki ayni soha, nom va manbani yangilaydi."""
    domain = _tool_maydonini_tekshirish(domain, "Soha", 100)
    tool_name = _tool_maydonini_tekshirish(tool_name, "Vosita nomi", 200)
    source_url = _tool_manba_havolasini_tekshirish(source_url)
    version = _tool_maydonini_tekshirish(version, "Versiya", 100)
    platform = _tool_maydonini_tekshirish(platform, "Platforma", 200)
    if isinstance(created_by, bool) or not isinstance(created_by, int) or created_by < 1:
        raise ValueError("Reestrga kiritgan egasining ID si noto'g'ri.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, version, platform FROM tools_registry
            WHERE domain = ? COLLATE NOCASE AND tool_name = ? COLLATE NOCASE AND source_url = ?
            """,
            (domain, tool_name, source_url),
        ).fetchone()
        if existing:
            if existing["version"] != version or existing["platform"] != platform:
                conn.execute(
                    """
                    UPDATE tools_registry SET version = ?, platform = ?,
                        installed_status = 'unknown', installed_checked_at = NULL,
                        installed_evidence = NULL, installed_checked_by = NULL,
                        windows_test_status = 'not_tested', windows_tested_at = NULL,
                        windows_test_evidence = NULL, windows_tested_by = NULL,
                        lifeos_connection_status = 'not_connected',
                        lifeos_connection_checked_at = NULL,
                        lifeos_connection_evidence = NULL,
                        lifeos_connection_checked_by = NULL,
                        updated_by = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ?
                    """,
                    (version, platform, created_by, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    UPDATE tools_registry SET updated_by = ?,
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ?
                    """,
                    (created_by, existing["id"]),
                )
            tool_id = existing["id"]
        else:
            cur = conn.execute(
                """
                INSERT INTO tools_registry (
                    domain, tool_name, source_url, version, platform, created_by, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (domain, tool_name, source_url, version, platform, created_by, created_by),
            )
            tool_id = cur.lastrowid
        row = conn.execute("SELECT * FROM tools_registry WHERE id = ?", (tool_id,)).fetchone()
        return dict(row)


def get_tool_registry_entry(tool_id, db_path=DB_PATH):
    tool_id = _musbat_butun_sonni_tekshirish(tool_id, "Vosita ID si")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM tools_registry WHERE id = ?", (tool_id,)).fetchone()
        return dict(row) if row else None


def get_tools_registry(domain=None, db_path=DB_PATH):
    """Vositalarni soha va nom bo'yicha tartiblab qaytaradi; hech narsa ishga tushirmaydi."""
    initialize_database(db_path)
    values = []
    sql = "SELECT * FROM tools_registry"
    if domain is not None:
        domain = _tool_maydonini_tekshirish(domain, "Soha filtri", 100)
        sql += " WHERE domain = ? COLLATE NOCASE"
        values.append(domain)
    sql += " ORDER BY domain COLLATE NOCASE, tool_name COLLATE NOCASE, id"
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, values).fetchall()]


def update_tool_registry_state(tool_id, state_group, status, evidence, updated_by, db_path=DB_PATH):
    """O'rnatish, Windows sinovi yoki LifeOS aloqasini sana va dalil bilan qayd etadi."""
    tool_id = _musbat_butun_sonni_tekshirish(tool_id, "Vosita ID si")
    evidence = _tool_maydonini_tekshirish(evidence, "Tekshiruv dalili", 2000)
    if isinstance(updated_by, bool) or not isinstance(updated_by, int) or updated_by < 1:
        raise ValueError("Tekshiruvni qayd etgan egasining ID si noto'g'ri.")
    fields = {
        "installed": (
            "installed_status", "installed_checked_at", "installed_evidence", "installed_checked_by",
            {"unknown", "installed", "not_installed"},
        ),
        "windows": (
            "windows_test_status", "windows_tested_at", "windows_test_evidence", "windows_tested_by",
            {"not_tested", "passed", "failed"},
        ),
        "lifeos": (
            "lifeos_connection_status", "lifeos_connection_checked_at",
            "lifeos_connection_evidence", "lifeos_connection_checked_by",
            {"not_connected", "connected", "failed"},
        ),
    }
    if state_group not in fields:
        raise ValueError("Holat turi installed, windows yoki lifeos bo'lishi kerak.")
    status_col, date_col, evidence_col, owner_col, allowed = fields[state_group]
    if status not in allowed:
        raise ValueError("Tanlangan tekshiruv uchun holat qiymati mos emas.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            f"""
            UPDATE tools_registry SET {status_col} = ?,
                {date_col} = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                {evidence_col} = ?, {owner_col} = ?, updated_by = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ?
            """,
            (status, evidence, updated_by, updated_by, tool_id),
        )
        row = conn.execute("SELECT * FROM tools_registry WHERE id = ?", (tool_id,)).fetchone()
        return dict(row) if row else None


def create_tool_action_request(tool_id, action_type, expected_change, requested_by, db_path=DB_PATH):
    """O'rnatish yoki ishga tushirish uchun egasining alohida tasdiq qoralamasini ochadi."""
    tool_id = _musbat_butun_sonni_tekshirish(tool_id, "Vosita ID si")
    if action_type not in {"install", "run"}:
        raise ValueError("Amal o'rnatish yoki ishga tushirish bo'lishi kerak.")
    expected_change = _tool_maydonini_tekshirish(expected_change, "Kutilayotgan o'zgarish", 2000)
    if isinstance(requested_by, bool) or not isinstance(requested_by, int) or requested_by < 1:
        raise ValueError("So'rovni boshlagan egasining ID si noto'g'ri.")
    action_id = uuid.uuid4().hex
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        tool = conn.execute(
            "SELECT id, source_url FROM tools_registry WHERE id = ?", (tool_id,)
        ).fetchone()
        if tool is None:
            return None
        pending = conn.execute(
            "SELECT * FROM tool_action_requests WHERE tool_id = ? AND status = 'pending'",
            (tool_id,),
        ).fetchone()
        if pending:
            return {**dict(pending), "already_pending": True}
        conn.execute(
            """
            INSERT INTO tool_action_requests (
                action_id, tool_id, action_type, source_url, expected_change, requested_by
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (action_id, tool_id, action_type, tool["source_url"], expected_change, requested_by),
        )
        row = conn.execute(
            "SELECT * FROM tool_action_requests WHERE action_id = ?", (action_id,)
        ).fetchone()
        return dict(row)


def get_tool_action_request(action_id, db_path=DB_PATH):
    action_id = _router_idni_tekshirish(action_id, "Vosita amali ID si")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM tool_action_requests WHERE action_id = ?", (action_id,)
        ).fetchone()
        return dict(row) if row else None


def decide_tool_action_request(action_id, decided_by, approved, db_path=DB_PATH):
    """So'rovni faqat uni ochgan ega tasdiqlaydi yoki rad etadi; tashqi amal bajarilmaydi."""
    action_id = _router_idni_tekshirish(action_id, "Vosita amali ID si")
    if isinstance(decided_by, bool) or not isinstance(decided_by, int) or decided_by < 1:
        raise ValueError("Qarorni bergan egasining ID si noto'g'ri.")
    if not isinstance(approved, bool):
        raise ValueError("Qaror tasdiqlash yoki rad etish bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM tool_action_requests WHERE action_id = ?", (action_id,)
        ).fetchone()
        if row is None:
            return None
        target_status = "approved" if approved else "rejected"
        if row["requested_by"] != decided_by:
            raise DatabaseOperationError("Bu so'rovni faqat uni boshlagan ega hal qilishi mumkin.")
        if row["status"] == target_status and row["decided_by"] == decided_by:
            return dict(row)
        if row["status"] != "pending":
            raise DatabaseOperationError("Vosita so'rovi avval hal qilingan.")
        conn.execute(
            """
            UPDATE tool_action_requests SET status = ?, decided_by = ?,
                decided_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE action_id = ? AND status = 'pending' AND requested_by = ?
            """,
            (target_status, decided_by, action_id, decided_by),
        )
        updated = conn.execute(
            "SELECT * FROM tool_action_requests WHERE action_id = ?", (action_id,)
        ).fetchone()
        return dict(updated) if updated else None


def _trade_sonini_tekshirish(qiymat, nom, eng_kam, eng_kop):
    if isinstance(qiymat, bool) or not isinstance(qiymat, (int, float)):
        raise ValueError(f"{nom} son bo'lishi kerak.")
    son = float(qiymat)
    if not math.isfinite(son) or not eng_kam < son <= eng_kop:
        raise ValueError(f"{nom} {eng_kam} dan katta va {eng_kop} dan oshmagan bo'lishi kerak.")
    return son


def add_trade_journal_entry(
    *, mode, instrument, session, method, entry_reason, planned_risk_pct,
    planned_rr, result_r, discipline, mistake_tags=None,
    risk_rules_followed=None, db_path=DB_PATH,
):
    """Faqat demo yoki backtest mashqini bazaga qo'shadi; real savdo turi mavjud emas."""
    if mode not in {"demo", "backtest"}:
        raise ValueError("Savdo jurnali faqat demo yoki backtest yozuvini qabul qiladi.")
    matnlar = {
        "instrument": (instrument, "Instrument", 100),
        "session": (session, "Sessiya", 100),
        "method": (method, "Usul", 200),
        "entry_reason": (entry_reason, "Kirish sababi", 1000),
    }
    tozalangan = {}
    for nom, (qiymat, foydalanuvchi_nomi, eng_kop) in matnlar.items():
        qiymat = _matnni_tekshirish(qiymat, foydalanuvchi_nomi)
        if len(qiymat) > eng_kop:
            raise ValueError(f"{foydalanuvchi_nomi} {eng_kop} belgidan oshmasligi kerak.")
        tozalangan[nom] = qiymat
    planned_risk_pct = _trade_sonini_tekshirish(planned_risk_pct, "Rejalangan risk foizi", 0, 100)
    planned_rr = _trade_sonini_tekshirish(planned_rr, "Rejalangan foyda va risk nisbati", 0, 100)
    if isinstance(result_r, bool) or not isinstance(result_r, (int, float)):
        raise ValueError("Natija R son ko'rinishida bo'lishi kerak.")
    result_r = float(result_r)
    if not math.isfinite(result_r) or not -1000 <= result_r <= 1000:
        raise ValueError("Natija R -1000 dan 1000 gacha bo'lishi kerak.")
    if not isinstance(discipline, bool):
        raise ValueError("Intizom belgisi rost yoki yolg'on bo'lishi kerak.")
    if risk_rules_followed is not None and not isinstance(risk_rules_followed, bool):
        raise ValueError("Risk qoidalariga rioya belgisi ha, yo'q yoki noma'lum bo'lishi kerak.")
    if mistake_tags is None:
        mistake_tags = []
    if not isinstance(mistake_tags, (list, tuple)) or len(mistake_tags) > 10:
        raise ValueError("Xato belgilari ko'pi bilan 10 ta bo'lishi kerak.")
    teglar = []
    for teg in mistake_tags:
        teg = _matnni_tekshirish(teg, "Xato belgisi")
        if len(teg) > 80:
            raise ValueError("Har bir xato belgisi 80 belgidan oshmasligi kerak.")
        if teg.casefold() not in {bor.casefold() for bor in teglar}:
            teglar.append(teg)

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO trade_journal (
                mode, instrument, session, method, entry_reason, planned_risk_pct,
                planned_rr, result_r, discipline, mistake_tags_json, risk_rules_followed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mode, tozalangan["instrument"], tozalangan["session"],
                tozalangan["method"], tozalangan["entry_reason"],
                planned_risk_pct, planned_rr, result_r, int(discipline),
                json.dumps(teglar, ensure_ascii=False),
                None if risk_rules_followed is None else int(risk_rules_followed),
            ),
        )
        row = conn.execute(
            "SELECT * FROM trade_journal WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _trade_qatorini_ochish(row)


def _trade_qatorini_ochish(row):
    natija = dict(row)
    try:
        teglar = json.loads(natija["mistake_tags_json"])
    except (KeyError, TypeError, json.JSONDecodeError):
        teglar = []
    natija["mistake_tags"] = teglar if isinstance(teglar, list) else []
    return natija


def get_trade_journal_entries(mode=None, db_path=DB_PATH):
    """Savdo mashqlarini ID tartibida oladi; real pul savdosi bu jadvalda bo'lmaydi."""
    if mode not in {None, "all", "demo", "backtest"}:
        raise ValueError("Filtr all, demo yoki backtest bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if mode in {"demo", "backtest"}:
            rows = conn.execute(
                "SELECT * FROM trade_journal WHERE mode = ? ORDER BY id", (mode,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM trade_journal ORDER BY id").fetchall()
        return [_trade_qatorini_ochish(row) for row in rows]


def _live_check_configini_tekshirish(config):
    kalitlar = {
        "strategy_document_source",
        "min_backtest_count",
        "min_demo_period_days",
        "min_demo_profit_factor",
        "min_risk_compliance_percent",
        "min_discipline_percent",
        "observation_window_days",
    }
    if not isinstance(config, dict) or set(config) != kalitlar:
        raise ValueError("O'quv mezonlari sozlamasining tuzilmasi noto'g'ri.")
    source = config["strategy_document_source"]
    if source is not None:
        source = _matnni_tekshirish(source, "Strategiya hujjati manbasi")
        if len(source) > 500:
            raise ValueError("Strategiya hujjati manbasi 500 belgidan oshmasligi kerak.")

    int_fields = {
        "min_backtest_count": (1, 100000, "Eng kam backtest soni"),
        "min_demo_period_days": (1, 3650, "Eng kam demo muddati"),
        "observation_window_days": (1, 3650, "Kuzatuv oynasi"),
    }
    result = {"strategy_document_source": source}
    for field, (minimum, maximum, title) in int_fields.items():
        value = config[field]
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum
        ):
            raise ValueError(f"{title} {minimum} dan {maximum} gacha butun son bo'lishi kerak.")
        result[field] = value

    decimal_fields = {
        "min_demo_profit_factor": (0, 1000, "Eng kam demo foyda omili"),
        "min_risk_compliance_percent": (0, 100, "Eng kam risk qoidalariga rioya foizi"),
        "min_discipline_percent": (0, 100, "Eng kam intizom foizi"),
    }
    for field, (minimum, maximum, title) in decimal_fields.items():
        value = config[field]
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{title} son bo'lishi kerak.")
            value = float(value)
            if not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"{title} {minimum} dan {maximum} gacha bo'lishi kerak.")
        result[field] = value

    if (
        result["min_demo_period_days"] is not None
        and result["observation_window_days"] is not None
        and result["min_demo_period_days"] > result["observation_window_days"]
    ):
        raise ValueError("Demo muddati kuzatuv oynasidan uzun bo'lmasligi kerak.")
    return result


def _live_check_sozlamasini_ochish(row):
    if row is None:
        return None
    result = dict(row)
    try:
        result["config"] = json.loads(result["config_json"])
    except (TypeError, json.JSONDecodeError):
        result["config"] = None
    return result


def create_live_check_draft(config, created_by, db_path=DB_PATH):
    """Mezon sozlamalarini qoralama qilib saqlaydi; hisobot yaratmaydi."""
    config = _live_check_configini_tekshirish(config)
    if isinstance(created_by, bool) or not isinstance(created_by, int) or created_by < 1:
        raise ValueError("Qoralamani yaratgan egasining ID si noto'g'ri.")
    initialize_database(db_path)
    draft_id = uuid.uuid4().hex
    with connection_manager(db_path) as conn:
        conn.execute(
            "UPDATE live_check_settings SET status = 'cancelled' WHERE status = 'draft'"
        )
        cursor = conn.execute(
            """
            INSERT INTO live_check_settings (draft_id, config_json, created_by)
            VALUES (?, ?, ?)
            """,
            (draft_id, json.dumps(config, ensure_ascii=False, sort_keys=True), created_by),
        )
        row = conn.execute(
            "SELECT * FROM live_check_settings WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _live_check_sozlamasini_ochish(row)


def get_live_check_settings(status="confirmed", db_path=DB_PATH):
    """So'nggi tasdiqlangan mezon sozlamasini oladi; tashqi amal bajarmaydi."""
    if status not in {"draft", "confirmed"}:
        raise ValueError("Mezon sozlamasi holati draft yoki confirmed bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM live_check_settings WHERE status = ? ORDER BY id DESC LIMIT 1",
            (status,),
        ).fetchone()
        return _live_check_sozlamasini_ochish(row)


def get_live_check_draft(draft_id, db_path=DB_PATH):
    draft_id = _router_idni_tekshirish(draft_id, "Mezon qoralamasi raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM live_check_settings WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return _live_check_sozlamasini_ochish(row)


def confirm_live_check_draft(draft_id, confirmed_by, db_path=DB_PATH):
    """Faqat qoralamani yaratgan ega mezonlarni tasdiqlaydi."""
    draft_id = _router_idni_tekshirish(draft_id, "Mezon qoralamasi raqami")
    if isinstance(confirmed_by, bool) or not isinstance(confirmed_by, int) or confirmed_by < 1:
        raise ValueError("Tasdiqlagan egasining ID si noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM live_check_settings WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if row is None:
            return None
        if row["created_by"] != confirmed_by:
            raise DatabaseOperationError("Mezonlarni faqat qoralamani yaratgan ega tasdiqlashi mumkin.")
        if row["status"] == "confirmed" and row["confirmed_by"] == confirmed_by:
            return _live_check_sozlamasini_ochish(row)
        if row["status"] != "draft":
            return None
        conn.execute(
            """
            UPDATE live_check_settings
            SET status = 'confirmed', confirmed_by = ?,
                confirmed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE draft_id = ? AND status = 'draft'
            """,
            (confirmed_by, draft_id),
        )
        updated = conn.execute(
            "SELECT * FROM live_check_settings WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return _live_check_sozlamasini_ochish(updated)


def cancel_live_check_draft(draft_id, cancelled_by, db_path=DB_PATH):
    draft_id = _router_idni_tekshirish(draft_id, "Mezon qoralamasi raqami")
    if isinstance(cancelled_by, bool) or not isinstance(cancelled_by, int) or cancelled_by < 1:
        raise ValueError("Bekor qilgan egasining ID si noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM live_check_settings WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if row is None:
            return None
        if row["created_by"] != cancelled_by:
            raise DatabaseOperationError("Mezon qoralamasini faqat uni yaratgan ega bekor qiladi.")
        if row["status"] == "draft":
            conn.execute(
                "UPDATE live_check_settings SET status = 'cancelled' WHERE draft_id = ? AND status = 'draft'",
                (draft_id,),
            )
        updated = conn.execute(
            "SELECT * FROM live_check_settings WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return _live_check_sozlamasini_ochish(updated)


def save_live_check_report(report, config_snapshot, created_by, settings_id=None, db_path=DB_PATH):
    """Baholash natijasini o'zgarmas o'quv hisobot sifatida saqlaydi."""
    if not isinstance(report, dict) or not isinstance(config_snapshot, dict):
        raise ValueError("Hisobot va mezon nusxasi lug'at bo'lishi kerak.")
    if isinstance(created_by, bool) or not isinstance(created_by, int) or created_by < 1:
        raise ValueError("Hisobotni yaratgan egasining ID si noto'g'ri.")
    if settings_id is not None:
        _musbat_butun_sonni_tekshirish(settings_id, "Mezon sozlamasi ID si")
    report_id = uuid.uuid4().hex
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO live_check_reports (
                report_id, settings_id, config_snapshot_json, report_json, created_by
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                report_id, settings_id,
                json.dumps(config_snapshot, ensure_ascii=False, sort_keys=True),
                json.dumps(report, ensure_ascii=False, sort_keys=True),
                created_by,
            ),
        )
        row = conn.execute(
            "SELECT * FROM live_check_reports WHERE rowid = ?", (cursor.lastrowid,)
        ).fetchone()
        result = dict(row)
        result["config_snapshot"] = json.loads(result.pop("config_snapshot_json"))
        result["report"] = json.loads(result.pop("report_json"))
        return result


def get_live_check_reports(limit=10, db_path=DB_PATH):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Hisobotlar soni 1 dan 100 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM live_check_reports ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["config_snapshot"] = json.loads(item.pop("config_snapshot_json"))
            item["report"] = json.loads(item.pop("report_json"))
            result.append(item)
        return result


_TIL_KODLARI = {"en", "de", "ru"}
_TIL_KONIKMALARI = {"yozish", "gapirish", "oqish", "tinglash", "grammatika", "lugat", "umumiy"}
_IELTS_KONIKMALARI = {"yozish", "gapirish", "oqish", "tinglash"}


def _til_kodini_tekshirish(language):
    if not isinstance(language, str) or language.strip().lower() not in _TIL_KODLARI:
        raise ValueError("Til kodi en, de yoki ru bo'lishi kerak.")
    return language.strip().lower()


def _til_sanasini_tekshirish(value=None, nom="Mashq sanasi"):
    if value is None:
        return datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    if isinstance(value, datetime):
        raise ValueError(f"{nom} YYYY-MM-DD ko'rinishida bo'lishi kerak.")
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError(f"{nom} YYYY-MM-DD ko'rinishida bo'lishi kerak.")
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError as xato:
        raise ValueError(f"{nom} haqiqiy YYYY-MM-DD sana bo'lishi kerak.") from xato
    if parsed.isoformat() != value.strip():
        raise ValueError(f"{nom} YYYY-MM-DD ko'rinishida bo'lishi kerak.")
    return parsed.isoformat()


def _ielts_bahosini_tekshirish(value, nom):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{nom} 0 dan 9 gacha yarim bandli son bo'lishi kerak.")
    score = float(value)
    if not math.isfinite(score) or not 0 <= score <= 9 or not math.isclose(
        score * 2, round(score * 2), abs_tol=1e-8
    ):
        raise ValueError(f"{nom} 0 dan 9 gacha yarim bandli son bo'lishi kerak.")
    return score


def _til_tracker_qatorini_olish(conn, row_id):
    row = conn.execute("SELECT * FROM language_tracker WHERE id = ?", (row_id,)).fetchone()
    return dict(row) if row else None


def record_language_practice(
    *, language, skill, duration_minutes, details=None, practice_date=None, db_path=DB_PATH,
):
    """En, de yoki ru mashg'ulotini til kesimida qayd etadi."""
    language = _til_kodini_tekshirish(language)
    if not isinstance(skill, str) or skill.strip().lower() not in _TIL_KONIKMALARI:
        raise ValueError("Ko'nikma yozish, gapirish, oqish, tinglash, grammatika, lugat yoki umumiy bo'lishi kerak.")
    skill = skill.strip().lower()
    if skill == "umumiy":
        skill = "umumiy"
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int) or not 1 <= duration_minutes <= 1440:
        raise ValueError("Mashq davomiyligi 1 dan 1440 daqiqagacha butun son bo'lishi kerak.")
    practice_date = _til_sanasini_tekshirish(practice_date)
    if details is not None:
        details = _matnni_tekshirish(details, "Mashq qaydi")
        if len(details) > 2000:
            raise ValueError("Mashq qaydi 2000 belgidan oshmasligi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO language_tracker (
                language, activity_type, skill, practice_date, duration_minutes, details
            ) VALUES (?, 'practice', ?, ?, ?, ?)
            """,
            (language, skill, practice_date, duration_minutes, details),
        )
        return _til_tracker_qatorini_olish(conn, cursor.lastrowid)


def record_ielts_ai_practice(
    *, skill, score, source_note, details=None, practice_date=None, db_path=DB_PATH,
):
    """Ingliz tili bo'yicha AI bergan mashq bahosini alohida turda saqlaydi."""
    if not isinstance(skill, str) or skill.strip().lower() not in _IELTS_KONIKMALARI:
        raise ValueError("IELTS mashq ko'nikmasi yozish, gapirish, oqish yoki tinglash bo'lishi kerak.")
    skill = skill.strip().lower()
    score = _ielts_bahosini_tekshirish(score, "AI mashq bahosi")
    source_note = _matnni_tekshirish(source_note, "AI bahosi manbasi")
    if len(source_note) > 500:
        raise ValueError("AI bahosi manbasi 500 belgidan oshmasligi kerak.")
    if details is not None:
        details = _matnni_tekshirish(details, "Mashq qaydi")
        if len(details) > 2000:
            raise ValueError("Mashq qaydi 2000 belgidan oshmasligi kerak.")
    practice_date = _til_sanasini_tekshirish(practice_date, "Baholangan sana")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO language_tracker (
                language, activity_type, skill, practice_date, score, score_source,
                details, source_note
            ) VALUES ('en', 'ielts_ai_practice', ?, ?, ?, 'ai', ?, ?)
            """,
            (skill, practice_date, score, details, source_note),
        )
        return _til_tracker_qatorini_olish(conn, cursor.lastrowid)


def record_official_ielts_result(
    *, exam_date, overall, listening, reading, writing, speaking, source_note, db_path=DB_PATH,
):
    """Rasmiy IELTS natijasini AI mashq baholaridan ajratib saqlaydi."""
    exam_date = _til_sanasini_tekshirish(exam_date, "Rasmiy imtihon sanasi")
    overall = _ielts_bahosini_tekshirish(overall, "Rasmiy umumiy IELTS natijasi")
    listening = _ielts_bahosini_tekshirish(listening, "Rasmiy Listening natijasi")
    reading = _ielts_bahosini_tekshirish(reading, "Rasmiy Reading natijasi")
    writing = _ielts_bahosini_tekshirish(writing, "Rasmiy Writing natijasi")
    speaking = _ielts_bahosini_tekshirish(speaking, "Rasmiy Speaking natijasi")
    source_note = _matnni_tekshirish(source_note, "Rasmiy natija manbasi")
    if len(source_note) > 500:
        raise ValueError("Rasmiy natija manbasi 500 belgidan oshmasligi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO language_tracker (
                language, activity_type, skill, practice_date, score, score_source,
                listening_score, reading_score, writing_score, speaking_score, source_note
            ) VALUES ('en', 'ielts_official_result', 'umumiy', ?, ?, 'official', ?, ?, ?, ?, ?)
            """,
            (exam_date, overall, listening, reading, writing, speaking, source_note),
        )
        return _til_tracker_qatorini_olish(conn, cursor.lastrowid)


def get_language_tracker_entries(language, activity_type=None, limit=30, db_path=DB_PATH):
    """Tanlangan til bo'yicha mashqlarni oladi; boshqa tillar qo'shilmaydi."""
    language = _til_kodini_tekshirish(language)
    if activity_type not in {None, "practice", "ielts_ai_practice", "ielts_official_result"}:
        raise ValueError("Faoliyat turi noto'g'ri.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("Qaydlar soni 1 dan 200 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if activity_type is None:
            rows = conn.execute(
                """
                SELECT * FROM language_tracker WHERE language = ?
                ORDER BY practice_date DESC, id DESC LIMIT ?
                """,
                (language, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM language_tracker WHERE language = ? AND activity_type = ?
                ORDER BY practice_date DESC, id DESC LIMIT ?
                """,
                (language, activity_type, limit),
            ).fetchall()
        return [dict(row) for row in rows]


def _vocab_manba_kalitini_yasash(source_url):
    source_url = _matnni_tekshirish(source_url, "Maqola havolasi")
    if len(source_url) > 2000:
        raise ValueError("Maqola havolasi 2000 belgidan oshmasligi kerak.")
    parsed = urlparse(source_url)
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Maqola manbasi HTTPS havolasi bo'lishi va maxfiy kirish ma'lumoti tutmasligi kerak.")
    hostname = parsed.hostname.lower()
    host = f"[{hostname}]" if ":" in hostname else hostname
    if parsed.port:
        host = f"{host}:{parsed.port}"
    canonical = parsed._replace(scheme="https", netloc=host, fragment="")
    source_url = canonical.geturl()
    source_key = canonical.geturl().rstrip("/")
    return source_url, source_key


def add_vocab_cards_from_article(
    *, language, source_title, source_url, permission_evidence, cards,
    today=None, db_path=DB_PATH,
):
    """Ruxsat asosi qayd etilgan bitta maqoladan beshta noyob lug'at kartasini idempotent saqlaydi."""
    language = _til_kodini_tekshirish(language)
    source_title = _matnni_tekshirish(source_title, "Maqola sarlavhasi")
    if len(source_title) > 250:
        raise ValueError("Maqola sarlavhasi 250 belgidan oshmasligi kerak.")
    source_url, source_key = _vocab_manba_kalitini_yasash(source_url)
    permission_evidence = _matnni_tekshirish(permission_evidence, "Ruxsat asosi")
    if len(permission_evidence) > 500:
        raise ValueError("Ruxsat asosi 500 belgidan oshmasligi kerak.")
    if not isinstance(cards, (list, tuple)) or len(cards) != 5:
        raise ValueError("Bitta maqoladan aynan beshta so'z kartasi kiritilishi kerak.")
    prepared = []
    keys = set()
    for card in cards:
        if not isinstance(card, dict):
            raise ValueError("Har bir lug'at kartasi so'z va ma'nodan iborat bo'lishi kerak.")
        word = _matnni_tekshirish(card.get("word"), "So'z")
        meaning = _matnni_tekshirish(card.get("meaning"), "So'z ma'nosi")
        if len(word) > 120 or len(meaning) > 500:
            raise ValueError("So'z 120, ma'nosi 500 belgidan oshmasligi kerak.")
        word_key = " ".join(word.split()).casefold()
        if word_key in keys:
            raise ValueError("Maqoladagi besh karta so'zi takrorlanmasligi kerak.")
        keys.add(word_key)
        prepared.append((word, word_key, meaning))
    first_review = date.fromisoformat(_til_sanasini_tekshirish(today, "Karta sanasi")) + timedelta(days=1)

    initialize_database(db_path)
    inserted = 0
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            """
            SELECT id, word_key FROM vocab_cards
            WHERE language = ? AND source_key = ?
            ORDER BY id
            """,
            (language, source_key),
        ).fetchall()
        previous_keys = {row["word_key"] for row in previous}
        incoming_keys = {word_key for _, word_key, _ in prepared}
        if previous and (len(previous) != 5 or previous_keys != incoming_keys):
            raise DatabaseConstraintError(
                "Bu maqola uchun boshqa beshta so'z avval saqlangan. Mavjud kartalarni tekshiring."
            )
        for word, word_key, meaning in prepared:
            if previous:
                conn.execute(
                    """
                    UPDATE vocab_cards SET word = ?, meaning = ?, source_title = ?,
                        source_url = ?, permission_evidence = ?
                    WHERE language = ? AND source_key = ? AND word_key = ?
                    """,
                    (
                        word, meaning, source_title, source_url, permission_evidence,
                        language, source_key, word_key,
                    ),
                )
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO vocab_cards (
                        language, word, word_key, meaning, source_title, source_url,
                        source_key, permission_evidence, next_review_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(language, source_key, word_key) DO NOTHING
                    """,
                    (
                        language, word, word_key, meaning, source_title, source_url,
                        source_key, permission_evidence, first_review.isoformat(),
                    ),
                )
                inserted += cursor.rowcount
        rows = conn.execute(
            """
            SELECT * FROM vocab_cards WHERE language = ? AND source_key = ?
            ORDER BY id
            """,
            (language, source_key),
        ).fetchall()
    return {
        "inserted_count": inserted,
        "existing_count": len(rows) - inserted,
        "cards": [dict(row) for row in rows],
    }


def get_vocab_cards(language, due_on=None, limit=50, db_path=DB_PATH):
    """Tanlangan tildagi so'z kartalarini yoki takrorlash sanasi kelgan kartalarni oladi."""
    language = _til_kodini_tekshirish(language)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("Kartalar soni 1 dan 200 gacha bo'lishi kerak.")
    due_on = _til_sanasini_tekshirish(due_on, "Takrorlash sanasi") if due_on is not None else None
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if due_on is None:
            rows = conn.execute(
                """
                SELECT * FROM vocab_cards WHERE language = ?
                ORDER BY next_review_date, id LIMIT ?
                """,
                (language, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM vocab_cards
                WHERE language = ? AND next_review_date <= ?
                ORDER BY next_review_date, id LIMIT ?
                """,
                (language, due_on, limit),
            ).fetchall()
        return [dict(row) for row in rows]


_PROGRAM_MILESTONE_BOSQICHLARI = {
    "eligibility_check",
    "employer_response",
    "documents",
}


def _wat_havolasini_tekshirish(value, name):
    if value is None:
        return None
    value = _matnni_tekshirish(value, name)
    if len(value) > 2000:
        raise ValueError(f"{name} 2000 belgidan oshmasligi kerak.")
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
        raise ValueError(f"{name} ochiq va kirish ma'lumoti bo'lmagan HTTPS havolasi bo'lishi kerak.")
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    return parsed._replace(scheme="https", netloc=netloc, fragment="").geturl()


def _wat_bosqichini_tekshirish(stage):
    if not isinstance(stage, str) or stage not in _PROGRAM_MILESTONE_BOSQICHLARI:
        raise ValueError(
            "Bosqich imkoniyatni tekshirish, ish beruvchidan javob yoki hujjatlar bo'lishi kerak."
        )
    return stage


def _wat_dastur_qatorini_olish(conn, milestone_id):
    row = conn.execute(
        "SELECT * FROM program_milestones WHERE id = ?", (milestone_id,)
    ).fetchone()
    return dict(row) if row else None


def add_program_milestone(
    *, country_code, program_name, program_year, stage, requirement,
    official_source_title=None, official_source_url=None, source_checked_on=None,
    deadline=None, next_action, visalab_note=None, visalab_source_url=None,
    created_by, db_path=DB_PATH,
):
    """Rasmiy manbasi hali tekshirilishi mumkin bo'lgan dastur bosqichini qo'shadi."""
    if not isinstance(country_code, str) or not re.fullmatch(r"[A-Z]{2}", country_code):
        raise ValueError("Davlat kodi ikki katta lotin harfidan iborat bo'lishi kerak.")
    program_name = _matnni_tekshirish(program_name, "Dastur nomi")
    if len(program_name) > 200:
        raise ValueError("Dastur nomi 200 belgidan oshmasligi kerak.")
    if isinstance(program_year, bool) or not isinstance(program_year, int) or not 2020 <= program_year <= 2100:
        raise ValueError("Dastur yili 2020 dan 2100 gacha bo'lishi kerak.")
    stage = _wat_bosqichini_tekshirish(stage)
    requirement = _matnni_tekshirish(requirement, "Tekshiriladigan talab")
    if len(requirement) > 1000:
        raise ValueError("Talab matni 1000 belgidan oshmasligi kerak.")
    requirement_key = " ".join(requirement.casefold().split())
    if official_source_title is not None:
        official_source_title = _matnni_tekshirish(official_source_title, "Rasmiy manba nomi")
        if len(official_source_title) > 300:
            raise ValueError("Rasmiy manba nomi 300 belgidan oshmasligi kerak.")
    official_source_url = _wat_havolasini_tekshirish(official_source_url, "Rasmiy manba havolasi")
    if bool(official_source_title) != bool(official_source_url):
        raise ValueError("Rasmiy manba nomi va HTTPS havolasi birga kiritilishi kerak.")
    source_checked_on = _sanani_tekshirish(source_checked_on, "Manbani tekshirgan sana")
    if source_checked_on and not official_source_url:
        raise ValueError("Manbani tekshirgan sanani qayd etish uchun havola ham kerak.")
    deadline = _sanani_tekshirish(deadline, "Muddat")
    next_action = _matnni_tekshirish(next_action, "Keyingi amal")
    if len(next_action) > 1000:
        raise ValueError("Keyingi amal 1000 belgidan oshmasligi kerak.")
    if visalab_note is not None:
        visalab_note = _matnni_tekshirish(visalab_note, "Visalab qo'shimcha izohi")
        if len(visalab_note) > 2000:
            raise ValueError("Visalab qo'shimcha izohi 2000 belgidan oshmasligi kerak.")
    visalab_source_url = _wat_havolasini_tekshirish(
        visalab_source_url, "Visalab qo'shimcha manbasi"
    )
    _musbat_butun_sonni_tekshirish(created_by, "Yozuv egasining ID raqami")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO program_milestones (
                country_code, program_name, program_year, stage, requirement, requirement_key,
                official_source_title, official_source_url, source_checked_on, deadline,
                next_action, visalab_note, visalab_source_url, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(country_code, program_name, program_year, stage, requirement_key)
            DO NOTHING
            """,
            (
                country_code, program_name, program_year, stage, requirement, requirement_key,
                official_source_title, official_source_url, source_checked_on, deadline,
                next_action, visalab_note, visalab_source_url, created_by,
            ),
        )
        row = conn.execute(
            """
            SELECT * FROM program_milestones
            WHERE country_code = ? AND program_name = ? AND program_year = ?
                AND stage = ? AND requirement_key = ?
            """,
            (country_code, program_name, program_year, stage, requirement_key),
        ).fetchone()
        result = dict(row)
        result["already_exists"] = cursor.rowcount == 0
        return result


def get_program_milestone(milestone_id, db_path=DB_PATH):
    milestone_id = _musbat_butun_sonni_tekshirish(milestone_id, "Dastur bosqichi ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _wat_dastur_qatorini_olish(conn, milestone_id)


def get_next_program_milestone(
    country_code="DE", program_year=2027, program_name="Germaniya Work and Travel", db_path=DB_PATH,
):
    """Tanlangan davlat va yilning navbatdagi ochiq bosqichini qaytaradi."""
    if not isinstance(country_code, str) or not re.fullmatch(r"[A-Z]{2}", country_code):
        raise ValueError("Davlat kodi ikki katta lotin harfidan iborat bo'lishi kerak.")
    if isinstance(program_year, bool) or not isinstance(program_year, int) or not 2020 <= program_year <= 2100:
        raise ValueError("Dastur yili 2020 dan 2100 gacha bo'lishi kerak.")
    program_name = _matnni_tekshirish(program_name, "Dastur nomi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM program_milestones
            WHERE country_code = ? AND program_year = ? AND program_name = ?
                AND task_status = 'open'
            ORDER BY CASE stage
                    WHEN 'eligibility_check' THEN 1
                    WHEN 'employer_response' THEN 2
                    WHEN 'documents' THEN 3
                END,
                deadline IS NULL, deadline, id
            LIMIT 1
            """,
            (country_code, program_year, program_name),
        ).fetchone()
        return dict(row) if row else None


def verify_program_milestone_source(
    milestone_id, official_source_title, official_source_url, source_checked_on,
    checked_by, db_path=DB_PATH,
):
    """Egasi tekshirgan rasmiy manbani qayd etadi; tashqi sahifani bot tekshirmaydi."""
    milestone_id = _musbat_butun_sonni_tekshirish(milestone_id, "Dastur bosqichi ID raqami")
    official_source_title = _matnni_tekshirish(official_source_title, "Rasmiy manba nomi")
    if len(official_source_title) > 300:
        raise ValueError("Rasmiy manba nomi 300 belgidan oshmasligi kerak.")
    official_source_url = _wat_havolasini_tekshirish(official_source_url, "Rasmiy manba havolasi")
    if official_source_url is None:
        raise ValueError("Rasmiy manbaning HTTPS havolasi kerak.")
    source_checked_on = _sanani_tekshirish(source_checked_on, "Manbani tekshirgan sana")
    if source_checked_on is None:
        raise ValueError("Manbani tekshirgan sana majburiy.")
    today = datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    if source_checked_on > today:
        raise ValueError("Manbani tekshirgan sana kelajakda bo'lishi mumkin emas.")
    _musbat_butun_sonni_tekshirish(checked_by, "Tekshirgan ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM program_milestones WHERE id = ?", (milestone_id,)
        ).fetchone()
        if row is None:
            return None
        if row["created_by"] != checked_by:
            raise DatabaseOperationError("Manbani faqat yozuvni yaratgan ega tasdiqlashi mumkin.")
        conn.execute(
            """
            UPDATE program_milestones SET official_source_title = ?, official_source_url = ?,
                source_checked_on = ?, source_checked_by = ?, verification_status = 'owner_checked',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ?
            """,
            (official_source_title, official_source_url, source_checked_on, checked_by, milestone_id),
        )
        return _wat_dastur_qatorini_olish(conn, milestone_id)


def complete_program_milestone(milestone_id, completed_by, db_path=DB_PATH):
    """Tekshirilgan manbali ochiq bosqichni yakunlaydi."""
    milestone_id = _musbat_butun_sonni_tekshirish(milestone_id, "Dastur bosqichi ID raqami")
    _musbat_butun_sonni_tekshirish(completed_by, "Tugallagan ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM program_milestones WHERE id = ?", (milestone_id,)
        ).fetchone()
        if row is None:
            return None
        if row["created_by"] != completed_by:
            raise DatabaseOperationError("Bosqichni faqat yozuvni yaratgan ega tugallashi mumkin.")
        if row["verification_status"] != "owner_checked":
            raise DatabaseOperationError("Avval rasmiy manbani tekshirib qayd eting.")
        if row["task_status"] == "open":
            conn.execute(
                """
                UPDATE program_milestones SET task_status = 'done', completed_at = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND task_status = 'open'
                """,
                (
                    datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                    milestone_id,
                ),
            )
        return _wat_dastur_qatorini_olish(conn, milestone_id)


def save_wat_employer_letter_draft(
    milestone_id, recipient, subject, body, created_by, db_path=DB_PATH,
):
    """Ish beruvchiga yuborilmaydigan xat qoralamasini egasiga saqlaydi."""
    milestone_id = _musbat_butun_sonni_tekshirish(milestone_id, "Dastur bosqichi ID raqami")
    recipient = _matnni_tekshirish(recipient, "Qabul qiluvchi")
    subject = _matnni_tekshirish(subject, "Xat mavzusi")
    body = _matnni_tekshirish(body, "Xat matni")
    if len(recipient) > 250 or len(subject) > 500 or len(body) > 2500:
        raise ValueError("Qabul qiluvchi, mavzu yoki xat matni belgilangan hajmdan oshdi.")
    _musbat_butun_sonni_tekshirish(created_by, "Qoralama egasining ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        milestone = conn.execute(
            "SELECT * FROM program_milestones WHERE id = ?", (milestone_id,)
        ).fetchone()
        if milestone is None:
            return None
        if milestone["created_by"] != created_by:
            raise DatabaseOperationError("Xat qoralamasini faqat yozuvni yaratgan ega saqlashi mumkin.")
        if milestone["country_code"] != "DE" or milestone["program_year"] != 2027:
            raise DatabaseOperationError("Xat qoralamasi faqat Germaniya 2027 dasturi uchun saqlanadi.")
        cursor = conn.execute(
            """
            INSERT INTO wat_employer_letter_drafts (
                milestone_id, recipient, subject, body, created_by
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (milestone_id, recipient, subject, body, created_by),
        )
        row = conn.execute(
            "SELECT * FROM wat_employer_letter_drafts WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_wat_employer_letter_drafts(milestone_id, limit=5, db_path=DB_PATH):
    milestone_id = _musbat_butun_sonni_tekshirish(milestone_id, "Dastur bosqichi ID raqami")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Qoralama soni 1 dan 50 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM wat_employer_letter_drafts
            WHERE milestone_id = ? ORDER BY id DESC LIMIT ?
            """,
            (milestone_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]


LOGISTIKA_KURS_KODI = "SRC-13"


def _logistika_modul_qatorini_olish(conn, module_id):
    row = conn.execute(
        "SELECT * FROM logistics_modules WHERE id = ?", (module_id,)
    ).fetchone()
    return dict(row) if row else None


def add_logistics_module(module_name, target_end_date, source_note, created_by, db_path=DB_PATH):
    """Trucking Courses modulini muddat va manba qaydi bilan saqlaydi."""
    module_name = _matnni_tekshirish(module_name, "Modul nomi")
    if len(module_name) > 200:
        raise ValueError("Modul nomi 200 belgidan oshmasligi kerak.")
    module_key = " ".join(module_name.casefold().split())
    target_end_date = _sanani_tekshirish(target_end_date, "Modulning tugash sanasi")
    source_note = _matnni_tekshirish(source_note, "Kurs manbasi")
    if len(source_note) > 500:
        raise ValueError("Kurs manbasi 500 belgidan oshmasligi kerak.")
    _musbat_butun_sonni_tekshirish(created_by, "Modul egasining ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM logistics_modules WHERE course_code = ? AND module_key = ?",
            (LOGISTIKA_KURS_KODI, module_key),
        ).fetchone()
        if existing is not None:
            if existing["created_by"] != created_by:
                raise DatabaseOperationError("Bu modul boshqa ega tomonidan kiritilgan.")
            result = dict(existing)
            result["already_exists"] = True
            return result
        total = conn.execute(
            "SELECT COUNT(*) FROM logistics_modules WHERE course_code = ?",
            (LOGISTIKA_KURS_KODI,),
        ).fetchone()[0]
        if total >= 2:
            raise DatabaseOperationError("SRC-13 uchun ushbu reja ikki modul bilan cheklangan.")
        conn.execute(
            """
            INSERT INTO logistics_modules (
                course_code, module_name, module_key, target_end_date, source_note, created_by
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (LOGISTIKA_KURS_KODI, module_name, module_key, target_end_date, source_note, created_by),
        )
        row = conn.execute(
            "SELECT * FROM logistics_modules WHERE course_code = ? AND module_key = ?",
            (LOGISTIKA_KURS_KODI, module_key),
        ).fetchone()
        result = dict(row)
        result["already_exists"] = False
        return result


def get_logistics_modules(db_path=DB_PATH):
    """Modullarni ularga bog'langan inglizcha va nemischa lug'at kartalari bilan oladi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.*, c.id AS card_id, c.language AS card_language,
                c.word AS card_word, c.meaning AS card_meaning
            FROM logistics_modules AS m
            LEFT JOIN logistics_vocab_links AS l ON l.module_id = m.id
            LEFT JOIN vocab_cards AS c ON c.id = l.vocab_card_id
            WHERE m.course_code = ?
            ORDER BY m.id, c.language, c.word_key
            """,
            (LOGISTIKA_KURS_KODI,),
        ).fetchall()
        modules = {}
        for row in rows:
            item = modules.setdefault(
                row["id"], {key: row[key] for key in row.keys() if not key.startswith("card_")}
            )
            item["vocab_cards"] = item.get("vocab_cards", [])
            if row["card_id"] is not None:
                item["vocab_cards"].append(
                    {
                        "id": row["card_id"],
                        "language": row["card_language"],
                        "word": row["card_word"],
                        "meaning": row["card_meaning"],
                    }
                )
        return list(modules.values())


def get_logistics_progress(db_path=DB_PATH):
    """SRC-13 modullari bo'yicha bajarilgan va jami sonini hisoblaydi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done
            FROM logistics_modules WHERE course_code = ?
            """,
            (LOGISTIKA_KURS_KODI,),
        ).fetchone()
        return {"done": row["done"], "total": 2}


def complete_logistics_module(module_id, completed_by, db_path=DB_PATH):
    """Modulni faqat uni kiritgan ega tugallashi mumkin."""
    module_id = _musbat_butun_sonni_tekshirish(module_id, "Logistika modulining ID raqami")
    _musbat_butun_sonni_tekshirish(completed_by, "Tugallagan ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM logistics_modules WHERE id = ? AND course_code = ?",
            (module_id, LOGISTIKA_KURS_KODI),
        ).fetchone()
        if row is None:
            return None
        if row["created_by"] != completed_by:
            raise DatabaseOperationError("Modulni faqat uni kiritgan ega tugallashi mumkin.")
        if row["status"] == "pending":
            conn.execute(
                """
                UPDATE logistics_modules SET status = 'done', completed_at = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND status = 'pending'
                """,
                (
                    datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                    module_id,
                ),
            )
        return _logistika_modul_qatorini_olish(conn, module_id)


def link_logistics_vocab_cards(module_id, vocab_card_ids, language, linked_by, db_path=DB_PATH):
    """Modulni W08-L03 dagi mavjud inglizcha yoki nemischa kartalarga bog'laydi."""
    module_id = _musbat_butun_sonni_tekshirish(module_id, "Logistika modulining ID raqami")
    if language not in {"en", "de"}:
        raise ValueError("Logistika terminlari uchun til en yoki de bo'lishi kerak.")
    if not isinstance(vocab_card_ids, (list, tuple)) or not 1 <= len(vocab_card_ids) <= 50:
        raise ValueError("Bog'lanadigan karta ID lari 1 dan 50 tagacha bo'lishi kerak.")
    card_ids = [_musbat_butun_sonni_tekshirish(value, "Lug'at kartasi ID raqami") for value in vocab_card_ids]
    if len(card_ids) != len(set(card_ids)):
        raise ValueError("Bir buyruqda karta ID raqamini takrorlamang.")
    _musbat_butun_sonni_tekshirish(linked_by, "Bog'lagan ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        module = conn.execute(
            "SELECT * FROM logistics_modules WHERE id = ? AND course_code = ?",
            (module_id, LOGISTIKA_KURS_KODI),
        ).fetchone()
        if module is None:
            return None
        if module["created_by"] != linked_by:
            raise DatabaseOperationError("Kartalarni faqat modulni kiritgan ega bog'lashi mumkin.")
        placeholders = ",".join("?" for _ in card_ids)
        cards = conn.execute(
            f"SELECT id, language FROM vocab_cards WHERE id IN ({placeholders})",
            tuple(card_ids),
        ).fetchall()
        if len(cards) != len(card_ids):
            raise DatabaseOperationError("Karta ID laridan biri topilmadi.")
        if any(card["language"] != language for card in cards):
            raise DatabaseOperationError("Barcha tanlangan kartalar ko'rsatilgan tilga tegishli bo'lishi kerak.")
        conn.executemany(
            """
            INSERT OR IGNORE INTO logistics_vocab_links (module_id, vocab_card_id, linked_by)
            VALUES (?, ?, ?)
            """,
            [(module_id, card_id, linked_by) for card_id in card_ids],
        )
        result = conn.execute(
            """
            SELECT c.* FROM logistics_vocab_links AS l
            JOIN vocab_cards AS c ON c.id = l.vocab_card_id
            WHERE l.module_id = ? ORDER BY c.language, c.word_key
            """,
            (module_id,),
        ).fetchall()
        return [dict(row) for row in result]


def _yhq_attempt_state(conn, attempt_id, user_id):
    attempt_row = conn.execute(
        "SELECT * FROM yhq_quiz_attempts WHERE id = ? AND user_id = ?",
        (attempt_id, user_id),
    ).fetchone()
    if attempt_row is None:
        return None
    current_row = conn.execute(
        """
        SELECT i.sequence_no, q.* FROM yhq_quiz_items AS i
        JOIN yhq_questions AS q ON q.id = i.question_id
        WHERE i.attempt_id = ? AND i.selected_choice IS NULL
        ORDER BY i.sequence_no LIMIT 1
        """,
        (attempt_id,),
    ).fetchone()
    answered_count = conn.execute(
        """SELECT COUNT(*) FROM yhq_quiz_items
        WHERE attempt_id = ? AND selected_choice IS NOT NULL""",
        (attempt_id,),
    ).fetchone()[0]
    return {
        "attempt": dict(attempt_row),
        "current_question": dict(current_row) if current_row else None,
        "answered_count": answered_count,
    }


def get_yhq_question_count(db_path=DB_PATH):
    """Sinov uchun tekshirilgan savollar sonini qaytaradi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM yhq_questions WHERE status = 'verified'"
        ).fetchone()[0]


def start_yhq_quiz(user_id, question_count=10, db_path=DB_PATH):
    """Ko'pi bilan o'nta tekshirilgan savoldan iborat sinovni boshlaydi yoki davom ettiradi."""
    _musbat_butun_sonni_tekshirish(user_id, "Foydalanuvchi ID raqami")
    if isinstance(question_count, bool) or not isinstance(question_count, int) or not 1 <= question_count <= 10:
        raise ValueError("Savollar soni 1 dan 10 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            """
            SELECT id FROM yhq_quiz_attempts
            WHERE user_id = ? AND status = 'active' ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if active is not None:
            return _yhq_attempt_state(conn, active["id"], user_id)
        questions = conn.execute(
            "SELECT id FROM yhq_questions WHERE status = 'verified' ORDER BY RANDOM() LIMIT ?",
            (question_count,),
        ).fetchall()
        if not questions:
            raise DatabaseOperationError("Tekshirilgan YHQ savollari bankida savol topilmadi.")
        cursor = conn.execute(
            "INSERT INTO yhq_quiz_attempts (user_id, question_count) VALUES (?, ?)",
            (user_id, len(questions)),
        )
        attempt_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO yhq_quiz_items (attempt_id, sequence_no, question_id) VALUES (?, ?, ?)",
            [(attempt_id, index, question["id"]) for index, question in enumerate(questions, 1)],
        )
        return _yhq_attempt_state(conn, attempt_id, user_id)


CONTENT_QUEUE_BRANDS = ("Hisobot", "Dominant FX", "Bayzak0f", "Fiscaluxe")
CONTENT_QUEUE_PLATFORMS = (
    "telegram", "instagram", "facebook", "youtube", "tiktok", "x", "linkedin", "threads", "internal"
)
CONTENT_QUEUE_PUBLIC_FIELDS = frozenset({"title", "body", "hashtags", "source_urls"})


def _content_queue_public_maydonlarini_tekshirish(public_fields):
    if not isinstance(public_fields, dict):
        raise ValueError("Ommaviy matn maydonlari lug'at bo'lishi kerak.")

    # Noma'lum maydonlar, jumladan maxfiy kontekst, saqlanmaydi va ko'rinishga chiqmaydi.
    tayyor = {}
    for key in ("title", "body"):
        qiymat = public_fields.get(key)
        if qiymat is not None:
            tayyor[key] = _matnni_tekshirish(qiymat, "Sarlavha" if key == "title" else "Matn")
    if not tayyor.get("body"):
        raise ValueError("Ommaga chiqariladigan matn bo'sh bo'lmasligi kerak.")

    hashtags = public_fields.get("hashtags", [])
    if isinstance(hashtags, str):
        hashtags = hashtags.split()
    if not isinstance(hashtags, list) or len(hashtags) > 20:
        raise ValueError("Heshteglar 20 tagacha bo'lgan matnlar ro'yxati bo'lishi kerak.")
    tayyor_hashtags = []
    for tag in hashtags:
        qiymat = _matnni_tekshirish(tag, "Heshteg")
        if len(qiymat) > 80 or any(belgi.isspace() for belgi in qiymat):
            raise ValueError("Har bir heshteg 80 belgigacha va bo'sh joysiz bo'lishi kerak.")
        tayyor_hashtags.append(qiymat if qiymat.startswith("#") else f"#{qiymat}")
    if tayyor_hashtags:
        tayyor["hashtags"] = tayyor_hashtags

    source_urls = public_fields.get("source_urls", [])
    if not isinstance(source_urls, list) or len(source_urls) > 10:
        raise ValueError("Ommaviy manbalar 10 tagacha HTTPS havola bo'lishi kerak.")
    havolalar = []
    for havola in source_urls:
        havola = _matnni_tekshirish(havola, "Manba havolasi")
        parsed = urlparse(havola)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Ommaviy manba havolasi maxfiy qismsiz HTTPS manzil bo'lishi kerak.")
        havolalar.append(havola)
    if havolalar:
        tayyor["source_urls"] = havolalar
    return tayyor


def _content_queue_matnini_tuzish(public_fields):
    qatorlar = []
    if public_fields.get("title"):
        qatorlar.append(public_fields["title"])
    qatorlar.append(public_fields["body"])
    if public_fields.get("hashtags"):
        qatorlar.append(" ".join(public_fields["hashtags"]))
    if public_fields.get("source_urls"):
        qatorlar.append("Manba: " + " | ".join(public_fields["source_urls"]))
    content = "\n\n".join(qatorlar)
    if len(content) > 3000:
        raise ValueError("Yakuniy nashr matni 3000 belgidan oshmasligi kerak.")
    return content


def _content_queue_sanani_tekshirish(scheduled_at):
    scheduled_at = _matnni_tekshirish(scheduled_at, "Reja vaqti")
    try:
        qiymat = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    except ValueError as xato:
        raise ValueError("Reja vaqti vaqt mintaqasi bilan ISO ko'rinishida bo'lishi kerak.") from xato
    if qiymat.tzinfo is None or qiymat.utcoffset() is None:
        raise ValueError("Reja vaqtida vaqt mintaqasi bo'lishi kerak, masalan +05:00.")
    return qiymat.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _content_queue_row(qator):
    if qator is None:
        return None
    natija = dict(qator)
    natija["public_fields"] = json.loads(natija.pop("public_fields_json"))
    return natija


def _content_queue_fingerprint(qator):
    maydonlar = {
        "id": qator["id"],
        "version": qator["version"],
        "brand": qator["brand"],
        "platform": qator["platform"],
        "channel_type": qator["channel_type"],
        "destination": qator["destination"],
        "scheduled_at": qator["scheduled_at"],
        "content_sha256": qator["content_sha256"],
    }
    yuk = json.dumps(maydonlar, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(yuk.encode("utf-8")).hexdigest()


def _content_queue_kiritishni_tekshirish(
    *, created_by, brand, platform, destination, scheduled_at, public_fields
):
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    if brand not in CONTENT_QUEUE_BRANDS:
        raise ValueError("Brend Hisobot, Dominant FX, Bayzak0f yoki Fiscaluxe bo'lishi kerak.")
    if not isinstance(platform, str) or platform.strip().casefold() not in CONTENT_QUEUE_PLATFORMS:
        raise ValueError("Platforma ruxsat etilgan ro'yxatdan tanlanishi kerak.")
    platform = platform.strip().casefold()
    destination = _matnni_tekshirish(destination, "Nashr manzili")
    if len(destination) > 255 or "\n" in destination or "\r" in destination:
        raise ValueError("Nashr manzili 255 belgigacha bo'lishi kerak.")
    if "://" in destination:
        parsed = urlparse(destination)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Nashr manzili maxfiy qismsiz HTTPS havola bo'lishi kerak.")
        destination_key = parsed._replace(netloc=parsed.netloc.casefold()).geturl()
    elif destination.startswith("@"):
        destination_key = destination.casefold()
    else:
        destination_key = " ".join(destination.split()).casefold()
    scheduled_at = _content_queue_sanani_tekshirish(scheduled_at)
    public_fields = _content_queue_public_maydonlarini_tekshirish(public_fields)
    content = _content_queue_matnini_tuzish(public_fields)
    content_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
    public_fields_json = json.dumps(
        public_fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return (
        platform, destination, destination_key, scheduled_at,
        public_fields_json, content, content_sha256,
    )


def create_content_queue_draft(
    *, created_by, brand, platform, destination, scheduled_at, public_fields,
    source_type="manual", source_reference=None, source_key=None,
    channel_type=None, db_path=DB_PATH
):
    """Faqat ruxsat etilgan ommaviy maydonlardan takrorsiz nashr qoralamasi yaratadi."""
    if source_type not in {"manual", "daily_report", "weekly_review"}:
        raise ValueError("Kontent manbasi turi tan olinmadi.")
    if source_reference is not None:
        source_reference = _matnni_tekshirish(source_reference, "Kontent manbasi")
        if len(source_reference) > 255:
            raise ValueError("Kontent manbasi 255 belgidan oshmasligi kerak.")
    if source_key is not None:
        source_key = _matnni_tekshirish(source_key, "Kontent manbasi kaliti")
        if len(source_key) > 255:
            raise ValueError("Kontent manbasi kaliti 255 belgidan oshmasligi kerak.")
    if source_type == "manual" and channel_type is None and (
        source_reference is not None or source_key is not None
    ):
        raise ValueError("Qo'lda yozilgan qoralamada manba kaliti bo'lmaydi.")
    if source_type != "manual" and (source_reference is None or source_key is None):
        raise ValueError("Hisobot qoralamasida manba yozuvi va takrorni to'xtatuvchi kalit kerak.")
    if channel_type is not None and (
        brand != "Dominant FX"
        or channel_type not in {"open", "vip"}
        or source_type != "manual"
        or source_reference is None
        or source_key is None
    ):
        raise ValueError("Ochiq yoki VIP kanal turi faqat manbali Dominant FX demo postida ishlaydi.")
    platform, destination, destination_key, scheduled_at, fields_json, content, content_sha256 = (
        _content_queue_kiritishni_tekshirish(
            created_by=created_by,
            brand=brand,
            platform=platform,
            destination=destination,
            scheduled_at=scheduled_at,
            public_fields=public_fields,
        )
    )
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO content_queue (
                created_by, brand, platform, destination, destination_key,
                public_fields_json, content, content_sha256, scheduled_at,
                source_type, source_reference, source_key, channel_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_by, brand, platform, destination, destination_key,
                fields_json, content, content_sha256, scheduled_at,
                source_type, source_reference, source_key, channel_type,
            ),
        )
        if source_key is not None:
            qator = conn.execute(
                """
                SELECT * FROM content_queue
                WHERE created_by = ? AND source_key = ?
                    AND status NOT IN ('rejected', 'cancelled')
                ORDER BY id LIMIT 1
                """,
                (created_by, source_key),
            ).fetchone()
        else:
            qator = conn.execute(
                """
                SELECT * FROM content_queue
                WHERE created_by = ? AND brand = ? AND platform = ?
                    AND destination_key = ? AND content_sha256 = ? AND scheduled_at = ?
                    AND status NOT IN ('rejected', 'cancelled')
                ORDER BY id LIMIT 1
                """,
                (created_by, brand, platform, destination_key, content_sha256, scheduled_at),
            ).fetchone()
        if qator is None:
            raise DatabaseOperationError("Kontent qoralamasi saqlanmadi.")
        return _content_queue_row(qator)


def get_content_queue_item(item_id, created_by, db_path=DB_PATH):
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            """
            SELECT q.*,
                (SELECT a.status FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_status,
                (SELECT a.attempt_no FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_no,
                (SELECT a.started_at FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_started_at,
                (SELECT h.outcome FROM content_publication_attempt_history AS h
                 WHERE h.content_queue_id = q.id ORDER BY h.attempt_no DESC LIMIT 1)
                    AS last_publication_resolution
            FROM content_queue AS q WHERE q.id = ? AND q.created_by = ?
            """,
            (item_id, created_by),
        ).fetchone()
        return _content_queue_row(qator)


def list_content_queue(created_by, limit=20, db_path=DB_PATH):
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Navbat soni 1 dan 100 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        qatorlar = conn.execute(
            """
            SELECT q.*,
                (SELECT a.status FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_status,
                (SELECT a.attempt_no FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_no,
                (SELECT a.started_at FROM content_publication_attempts AS a
                 WHERE a.content_queue_id = q.id) AS publication_attempt_started_at,
                (SELECT h.outcome FROM content_publication_attempt_history AS h
                 WHERE h.content_queue_id = q.id ORDER BY h.attempt_no DESC LIMIT 1)
                    AS last_publication_resolution
            FROM content_queue AS q WHERE q.created_by = ?
            ORDER BY q.id DESC LIMIT ?
            """,
            (created_by, limit),
        ).fetchall()
        return [_content_queue_row(qator) for qator in qatorlar]


def _media_hafta_boshini_tekshirish(week_start):
    week_start = _sanani_tekshirish(week_start, "Media haftasi boshi")
    if date.fromisoformat(week_start).weekday() != 0:
        raise ValueError("Media hafta boshi dushanba sanasi bo'lishi kerak.")
    return week_start


def _media_byudjet_miqdorini_tekshirish(budget_minutes):
    if isinstance(budget_minutes, bool) or not isinstance(budget_minutes, int):
        raise ValueError("Haftalik media byudjeti butun daqiqada kiritilishi kerak.")
    if not 0 <= budget_minutes <= 10080:
        raise ValueError("Haftalik media byudjeti 0–10080 daqiqa oralig'ida bo'lishi kerak.")
    return budget_minutes


def _media_haftalik_byudjet_holati(conn, owner_id, week_start):
    week_end = (date.fromisoformat(week_start) + timedelta(days=7)).isoformat()
    row = conn.execute(
        "SELECT * FROM media_weekly_budgets WHERE owner_id = ? AND week_start = ?",
        (owner_id, week_start),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["week_end"] = (date.fromisoformat(week_end) - timedelta(days=1)).isoformat()
    result["planned_minutes"] = conn.execute(
        """
        SELECT COALESCE(SUM(duration_minutes), 0)
        FROM media_preparation_blocks
        WHERE owner_id = ? AND preparation_date >= ? AND preparation_date < ?
          AND status IN ('scheduled', 'completed')
        """,
        (owner_id, week_start, week_end),
    ).fetchone()[0]
    result["remaining_minutes"] = max(0, result["budget_minutes"] - result["planned_minutes"])
    result["over_budget_minutes"] = max(0, result["planned_minutes"] - result["budget_minutes"])
    return result


def set_media_weekly_budget(owner_id, week_start, budget_minutes, db_path=DB_PATH):
    """Egasining bir haftalik media tayyorlov daqiqa chegarasini saqlaydi."""
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    week_start = _media_hafta_boshini_tekshirish(week_start)
    budget_minutes = _media_byudjet_miqdorini_tekshirish(budget_minutes)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO media_weekly_budgets (owner_id, week_start, budget_minutes)
            VALUES (?, ?, ?)
            ON CONFLICT(owner_id, week_start) DO UPDATE SET
                budget_minutes = excluded.budget_minutes,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (owner_id, week_start, budget_minutes),
        )
        return _media_haftalik_byudjet_holati(conn, owner_id, week_start)


def get_media_weekly_budget(owner_id, week_start, db_path=DB_PATH):
    """Haftalik media daqiqa chegarasi va sarflangan vaqtni qaytaradi."""
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    week_start = _media_hafta_boshini_tekshirish(week_start)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _media_haftalik_byudjet_holati(conn, owner_id, week_start)


def get_media_preparation_for_queue(owner_id, content_queue_id, db_path=DB_PATH):
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    content_queue_id = _musbat_butun_sonni_tekshirish(content_queue_id, "Kontent ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM media_preparation_blocks
            WHERE owner_id = ? AND content_queue_id = ?
            """,
            (owner_id, content_queue_id),
        ).fetchone()
        return dict(row) if row is not None else None


def get_media_preparation_blocks(owner_id, preparation_date, db_path=DB_PATH):
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    preparation_date = _sanani_tekshirish(preparation_date, "Tayyorlov sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM media_preparation_blocks
            WHERE owner_id = ? AND preparation_date = ? AND status = 'scheduled'
            ORDER BY start_time, id
            """,
            (owner_id, preparation_date),
        ).fetchall()
        return [dict(row) for row in rows]


def reserve_media_preparation(
    owner_id, content_queue_id, preparation_date, start_time, end_time,
    duration_minutes, db_path=DB_PATH,
):
    """Tayyorlov vaqtini byudjet va darslar bilan bir tranzaksiyada tekshirib saqlaydi."""
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    content_queue_id = _musbat_butun_sonni_tekshirish(content_queue_id, "Kontent ID raqami")
    preparation_date = _sanani_tekshirish(preparation_date, "Tayyorlov sanasi")
    start_time = _akademik_vaqtni_tekshirish(start_time, "Tayyorlov boshlanish vaqti")
    end_time = _akademik_vaqtni_tekshirish(end_time, "Tayyorlov tugash vaqti")
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int):
        raise ValueError("Tayyorlov davomiyligi butun daqiqada kiritilishi kerak.")
    if not 1 <= duration_minutes <= 1440:
        raise ValueError("Tayyorlov davomiyligi 1–1440 daqiqa bo'lishi kerak.")
    start_minute = int(start_time[:2]) * 60 + int(start_time[3:])
    end_minute = int(end_time[:2]) * 60 + int(end_time[3:])
    if end_minute - start_minute != duration_minutes:
        raise ValueError("Tayyorlov davomiyligi boshlanish va tugash vaqtiga mos emas.")

    week_start = (
        date.fromisoformat(preparation_date)
        - timedelta(days=date.fromisoformat(preparation_date).weekday())
    ).isoformat()
    timezone_name = "Asia/Tashkent"
    preparation_end = datetime.combine(
        date.fromisoformat(preparation_date), datetime.strptime(end_time, "%H:%M").time(),
        tzinfo=ZoneInfo(timezone_name),
    ).astimezone(timezone.utc)

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        queue = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (content_queue_id, owner_id),
        ).fetchone()
        if queue is None:
            raise ValueError("Bu ID bilan egaga tegishli media qoralamasi topilmadi.")
        if queue["status"] in {"published", "cancelled", "rejected"}:
            raise ValueError("Yakunlangan yoki bekor qilingan postga tayyorlov rejalab bo'lmaydi.")
        publication_at = datetime.fromisoformat(
            queue["scheduled_at"].replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        if preparation_end > publication_at:
            raise ValueError("Tayyorlov bloki rejalashtirilgan nashrdan keyin tugamasligi kerak.")

        budget = conn.execute(
            "SELECT budget_minutes FROM media_weekly_budgets WHERE owner_id = ? AND week_start = ?",
            (owner_id, week_start),
        ).fetchone()
        if budget is None:
            raise ValueError(
                f"{week_start} haftasi uchun media byudjeti belgilanmagan. Avval /media_budget buyrug'ini ishlating."
            )
        existing = conn.execute(
            """
            SELECT * FROM media_preparation_blocks
            WHERE owner_id = ? AND content_queue_id = ?
            """,
            (owner_id, content_queue_id),
        ).fetchone()
        if existing is not None and existing["status"] == "completed":
            raise ValueError("Bajarilgan tayyorlov blokini qayta rejalab bo'lmaydi.")
        previous_minutes = conn.execute(
            """
            SELECT COALESCE(SUM(duration_minutes), 0)
            FROM media_preparation_blocks
            WHERE owner_id = ? AND preparation_date >= ? AND preparation_date < ?
              AND status IN ('scheduled', 'completed') AND content_queue_id <> ?
            """,
            (owner_id, week_start, (date.fromisoformat(week_start) + timedelta(days=7)).isoformat(), content_queue_id),
        ).fetchone()[0]
        requested_total = previous_minutes + duration_minutes
        if requested_total > budget["budget_minutes"]:
            raise ValueError(
                f"Haftalik media byudjeti oshadi: {requested_total}/{budget['budget_minutes']} daqiqa. "
                "Yangi blok saqlanmadi."
            )

        busy = _sanadagi_jadval_va_band_vaqtlar(conn, preparation_date)
        if existing is not None:
            busy = [
                interval for interval in busy
                if not (
                    interval.get("busy_type") == "media_preparation"
                    and interval.get("content_queue_id") == content_queue_id
                )
            ]
        _kesishuvni_tekshirish(
            [{
                "task_title": f"Media tayyorlovi #{content_queue_id}",
                "start_time": start_time,
                "end_time": end_time,
            }],
            busy,
        )
        conn.execute(
            """
            INSERT INTO media_preparation_blocks (
                owner_id, content_queue_id, preparation_date, start_time, end_time,
                duration_minutes, timezone_name, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled')
            ON CONFLICT(owner_id, content_queue_id) DO UPDATE SET
                preparation_date = excluded.preparation_date,
                start_time = excluded.start_time,
                end_time = excluded.end_time,
                duration_minutes = excluded.duration_minutes,
                timezone_name = excluded.timezone_name,
                status = 'scheduled',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (owner_id, content_queue_id, preparation_date, start_time, end_time, duration_minutes, timezone_name),
        )
        row = conn.execute(
            """
            SELECT * FROM media_preparation_blocks
            WHERE owner_id = ? AND content_queue_id = ?
            """,
            (owner_id, content_queue_id),
        ).fetchone()
        state = _media_haftalik_byudjet_holati(conn, owner_id, week_start)
        result = dict(row)
        result["budget_minutes"] = state["budget_minutes"]
        result["planned_minutes"] = state["planned_minutes"]
        result["remaining_minutes"] = state["remaining_minutes"]
        result["over_budget_minutes"] = state["over_budget_minutes"]
        return result


def get_content_calendar(owner_id, week_date=None, db_path=DB_PATH):
    """Hafta sanasi, platformalar va tayyorlov bloklarini egaga ko'rsatish uchun oladi."""
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    week_date = _sanani_tekshirish(week_date or _bugungi_sana_toshkent(), "Kalendar sanasi")
    week_start_date = date.fromisoformat(week_date) - timedelta(days=date.fromisoformat(week_date).weekday())
    week_start = week_start_date.isoformat()
    week_end_date = week_start_date + timedelta(days=7)
    timezone_name = ZoneInfo("Asia/Tashkent")
    start_utc = datetime.combine(week_start_date, datetime.min.time(), tzinfo=timezone_name)
    end_utc = datetime.combine(week_end_date, datetime.min.time(), tzinfo=timezone_name)
    start_utc_text = start_utc.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    end_utc_text = end_utc.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT q.*, p.id AS preparation_id, p.preparation_date, p.start_time AS preparation_start,
                   p.end_time AS preparation_end, p.duration_minutes AS preparation_minutes,
                   p.timezone_name AS preparation_timezone, p.status AS preparation_status
            FROM content_queue AS q
            LEFT JOIN media_preparation_blocks AS p
              ON p.owner_id = q.created_by AND p.content_queue_id = q.id
            WHERE q.created_by = ? AND (
                (q.scheduled_at >= ? AND q.scheduled_at < ?)
                OR (p.preparation_date >= ? AND p.preparation_date < ?
                    AND p.status <> 'cancelled')
            )
            ORDER BY q.scheduled_at, q.id
            """,
            (owner_id, start_utc_text, end_utc_text, week_start, week_end_date.isoformat()),
        ).fetchall()
        budget = _media_haftalik_byudjet_holati(conn, owner_id, week_start)
        entries = []
        for row in rows:
            item = dict(row)
            item["public_fields"] = json.loads(item.pop("public_fields_json"))
            entries.append(item)
        return {
            "week_start": week_start,
            "week_end": (week_end_date - timedelta(days=1)).isoformat(),
            "timezone": "Asia/Tashkent",
            "budget": budget,
            "items": entries,
        }


def update_content_queue_draft(
    item_id,
    created_by,
    expected_version,
    *,
    brand,
    platform,
    destination,
    scheduled_at,
    public_fields,
    channel_type=None,
    db_path=DB_PATH,
):
    """Matn yoki manzil o'zgarsa versiyani oshiradi va oldingi tasdiqni bekor qiladi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(expected_version, "Kontent versiyasi")
    platform, destination, destination_key, scheduled_at, fields_json, content, content_sha256 = (
        _content_queue_kiritishni_tekshirish(
            created_by=created_by,
            brand=brand,
            platform=platform,
            destination=destination,
            scheduled_at=scheduled_at,
            public_fields=public_fields,
        )
    )
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
        if qator["version"] != expected_version:
            raise ContentQueueConflictError("Kontent qoralamasi yangilangan. Yangi ko'rinishni tekshiring.")
        if qator["status"] in {"published", "cancelled"}:
            raise ContentQueueConflictError("Yakunlangan kontent qoralamasini tahrirlab bo'lmaydi.")
        preparation = conn.execute(
            """
            SELECT preparation_date, end_time FROM media_preparation_blocks
            WHERE owner_id = ? AND content_queue_id = ? AND status = 'scheduled'
            """,
            (created_by, item_id),
        ).fetchone()
        if preparation is not None:
            preparation_end = datetime.combine(
                date.fromisoformat(preparation["preparation_date"]),
                datetime.strptime(preparation["end_time"], "%H:%M").time(),
                tzinfo=ZoneInfo("Asia/Tashkent"),
            ).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            if scheduled_at < preparation_end:
                raise ContentQueueConflictError(
                    "Nashr vaqti tayyorlov bloki tugashidan oldin bo'lmaydi. Avval tayyorlov vaqtini yangilang."
                )
        if channel_type is None and qator["channel_type"] is not None:
            channel_type = qator["channel_type"]
        if channel_type not in {None, "open", "vip"} or (
            channel_type is not None and brand != "Dominant FX"
        ):
            raise ContentQueueConflictError("Dominant FX kanal turi tahrirda o'zgartirilmaydi.")
        urinish = conn.execute(
            "SELECT status FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        if urinish is not None:
            raise ContentQueueConflictError("Nashr urinishi boshlangan qoralama tahrirlanmaydi.")
        if (
            qator["brand"] == brand
            and qator["platform"] == platform
            and qator["channel_type"] == channel_type
            and qator["destination"] == destination
            and qator["scheduled_at"] == scheduled_at
            and qator["public_fields_json"] == fields_json
            and qator["content"] == content
        ):
            return _content_queue_row(qator)
        conn.execute(
            """
            UPDATE content_queue SET
                brand = ?, platform = ?, destination = ?, destination_key = ?, channel_type = ?, public_fields_json = ?,
                content = ?, content_sha256 = ?, scheduled_at = ?, version = version + 1,
                status = 'draft', confirmation_token = NULL, approval_fingerprint = NULL,
                approved_version = NULL, approved_content_sha256 = NULL,
                approved_destination = NULL, approved_scheduled_at = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ?
            """,
            (
                brand, platform, destination, destination_key, channel_type, fields_json, content, content_sha256,
                scheduled_at, item_id, created_by, expected_version,
            ),
        )
        yangi = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        return _content_queue_row(yangi)


def request_content_queue_approval(item_id, created_by, expected_version, db_path=DB_PATH):
    """Tasdiq tugmasini ayni matn, manzil, vaqt va versiyaga bog'laydi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(expected_version, "Kontent versiyasi")
    token = secrets.token_urlsafe(12)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
        if qator["version"] != expected_version or qator["status"] != "draft":
            raise ContentQueueConflictError("Qoralama o'zgargan. Avval joriy ko'rinishni tekshiring.")
        urinish = conn.execute(
            "SELECT status FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        if urinish is not None:
            raise ContentQueueConflictError("Nashr urinishi boshlangan qoralama tasdiqlanmaydi.")
        fingerprint = _content_queue_fingerprint(qator)
        conn.execute(
            """
            UPDATE content_queue SET status = 'pending_approval', confirmation_token = ?,
                approval_fingerprint = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'draft'
            """,
            (token, fingerprint, item_id, created_by, expected_version),
        )
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def approve_content_queue_item(item_id, created_by, version, token, db_path=DB_PATH):
    """Faqat joriy ko'rinishdagi, egaga tegishli tasdiqni approved holatiga o'tkazadi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    if not isinstance(token, str) or not token:
        raise ContentQueueConflictError("Tasdiq tugmasi eskirgan yoki noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
        joriy_fingerprint = _content_queue_fingerprint(qator)
        if (
            qator["status"] != "pending_approval"
            or qator["version"] != version
            or not secrets.compare_digest(qator["confirmation_token"] or "", token)
            or not secrets.compare_digest(qator["approval_fingerprint"] or "", joriy_fingerprint)
        ):
            raise ContentQueueConflictError("Tasdiq eskirgan. Yangi ko'rinishni ochib, qayta tekshiring.")
        conn.execute(
            """
            UPDATE content_queue SET status = 'approved', confirmation_token = NULL,
                approval_fingerprint = NULL, approved_version = version,
                approved_content_sha256 = content_sha256, approved_destination = destination,
                approved_scheduled_at = scheduled_at,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'pending_approval'
            """,
            (item_id, created_by, version),
        )
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def reject_content_queue_item(item_id, created_by, version, token, db_path=DB_PATH):
    """Rad etilgan qoralamani navbatda qoldiradi, lekin tasdiq tugmasini bekor qiladi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    if not isinstance(token, str) or not token:
        raise ContentQueueConflictError("Rad etish tugmasi eskirgan yoki noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if (
            qator is None
            or qator["status"] != "pending_approval"
            or qator["version"] != version
            or not secrets.compare_digest(qator["confirmation_token"] or "", token)
            or not secrets.compare_digest(
                qator["approval_fingerprint"] or "", _content_queue_fingerprint(qator)
            )
        ):
            raise ContentQueueConflictError("Rad etish tugmasi eskirgan yoki bu qoralamaga tegishli emas.")
        conn.execute(
            """
            UPDATE content_queue SET status = 'rejected', confirmation_token = NULL,
                approval_fingerprint = NULL,
                source_key = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'pending_approval'
            """,
            (item_id, created_by, version),
        )
        conn.execute(
            """
            UPDATE media_preparation_blocks SET status = 'cancelled',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE owner_id = ? AND content_queue_id = ? AND status = 'scheduled'
            """,
            (created_by, item_id),
        )
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def begin_content_queue_edit(item_id, created_by, version, token, db_path=DB_PATH):
    """Eski tasdiqni darhol bekor qilib, egaga xavfsiz tahrir oynasini ochadi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    if not isinstance(token, str) or not token:
        raise ContentQueueConflictError("Tahrirlash tugmasi eskirgan yoki noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if (
            qator is None
            or qator["status"] != "pending_approval"
            or qator["version"] != version
            or not secrets.compare_digest(qator["confirmation_token"] or "", token)
            or not secrets.compare_digest(
                qator["approval_fingerprint"] or "", _content_queue_fingerprint(qator)
            )
        ):
            raise ContentQueueConflictError("Tahrirlash tugmasi eskirgan. Joriy qoralamani oching.")
        conn.execute(
            """
            UPDATE content_queue SET status = 'draft', confirmation_token = NULL,
                approval_fingerprint = NULL, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'pending_approval'
            """,
            (item_id, created_by, version),
        )
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def cancel_content_queue_item(item_id, created_by, version, token, db_path=DB_PATH):
    """Egasi tasdiq kutayotgan qoralamani bekor qiladi; u nashrga yaroqsiz qoladi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    if not isinstance(token, str) or not token:
        raise ContentQueueConflictError("Bekor qilish tugmasi eskirgan yoki noto'g'ri.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if (
            qator is None
            or qator["status"] != "pending_approval"
            or qator["version"] != version
            or not secrets.compare_digest(qator["confirmation_token"] or "", token)
            or not secrets.compare_digest(
                qator["approval_fingerprint"] or "", _content_queue_fingerprint(qator)
            )
        ):
            raise ContentQueueConflictError("Bekor qilish tugmasi eskirgan yoki yaroqsiz.")
        conn.execute(
            """
            UPDATE content_queue SET status = 'cancelled', confirmation_token = NULL,
                approval_fingerprint = NULL, source_key = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'pending_approval'
            """,
            (item_id, created_by, version),
        )
        conn.execute(
            """
            UPDATE media_preparation_blocks SET status = 'cancelled',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE owner_id = ? AND content_queue_id = ? AND status = 'scheduled'
            """,
            (created_by, item_id),
        )
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def get_approved_content_payload(item_id, created_by, db_path=DB_PATH):
    """Nashr adapteriga faqat tasdiqlangan va tasdiq nusxasi bilan teng matnni beradi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
        if (
            qator["status"] != "approved"
            or qator["approved_version"] != qator["version"]
            or qator["approved_content_sha256"] != qator["content_sha256"]
            or qator["approved_destination"] != qator["destination"]
            or qator["approved_scheduled_at"] != qator["scheduled_at"]
        ):
            raise ContentQueueConflictError("Tasdiqlanmagan yoki o'zgargan kontent nashrga tayyor emas.")
        urinish = conn.execute(
            "SELECT status FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        if urinish is not None:
            raise ContentQueueConflictError("Bu qoralama uchun nashr allaqachon boshlangan.")
        return {
            "id": qator["id"],
            "version": qator["version"],
            "brand": qator["brand"],
            "platform": qator["platform"],
            "destination": qator["destination"],
            "scheduled_at": qator["scheduled_at"],
            "content": qator["content"],
            "content_sha256": qator["content_sha256"],
        }


def claim_content_queue_publication(
    item_id, created_by, version, expected_destination, db_path=DB_PATH
):
    """Tasdiqlangan Hisobot nusxasiga bitta nashr urinishini biriktiradi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    expected_destination = _matnni_tekshirish(expected_destination, "Sinov kanali")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, created_by),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu kontent qoralamasi topilmadi.")
        if (
            qator["status"] != "approved"
            or qator["approved_version"] != qator["version"]
            or qator["approved_content_sha256"] != qator["content_sha256"]
            or qator["approved_destination"] != qator["destination"]
            or qator["approved_scheduled_at"] != qator["scheduled_at"]
            or qator["version"] != version
        ):
            raise ContentQueueConflictError("Tasdiqlangan nusxa o'zgargan yoki yaroqsiz.")
        hisobot_posti = (
            qator["brand"] == "Hisobot"
            and qator["source_type"] in {"daily_report", "weekly_review"}
            and qator["channel_type"] is None
        )
        dominant_fx_demo = (
            qator["brand"] == "Dominant FX"
            and qator["source_type"] == "manual"
            and qator["channel_type"] in {"open", "vip"}
        )
        if (
            qator["platform"] != "telegram"
            or not (hisobot_posti or dominant_fx_demo)
            or qator["destination"] != expected_destination
        ):
            raise ContentQueueConflictError("Bu post tegishli sinov kanaliga yuborishga ruxsat etilmagan.")
        hozir = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        if qator["scheduled_at"] > hozir:
            raise ContentQueueConflictError("Belgilangan nashr vaqti hali kelmadi.")
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO content_publication_attempts (
                content_queue_id, attempt_no, status, destination
            ) VALUES (
                ?,
                (SELECT COALESCE(MAX(attempt_no), 0) + 1
                 FROM content_publication_attempt_history WHERE content_queue_id = ?),
                'sending', ?
            )
            """,
            (item_id, item_id, expected_destination),
        )
        if cursor.rowcount != 1:
            raise ContentQueueConflictError(
                f"Bu qoralama bo'yicha nashr urinishi oldin boshlangan. /post_check {item_id} orqali tekshiring."
            )
        return {
            "id": qator["id"],
            "version": qator["version"],
            "destination": qator["destination"],
            "content": qator["content"],
            "content_sha256": qator["content_sha256"],
        }


def complete_content_queue_publication(
    item_id, created_by, version, telegram_message_id, db_path=DB_PATH
):
    """Telegram qaytargan xabar ID sini saqlab, postni e'lon qilingan deb belgilaydi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    _musbat_butun_sonni_tekshirish(created_by, "Ega ID raqami")
    _musbat_butun_sonni_tekshirish(version, "Kontent versiyasi")
    if isinstance(telegram_message_id, bool) or not str(telegram_message_id).isdigit():
        raise ValueError("Telegram xabar ID raqami musbat son bo'lishi kerak.")
    telegram_message_id = str(telegram_message_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ? AND version = ?",
            (item_id, created_by, version),
        ).fetchone()
        urinish = conn.execute(
            "SELECT status FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        if row is None or urinish is None or urinish["status"] != "sending":
            raise ContentQueueConflictError("Nashr urinishining holati saqlashga mos emas.")
        conn.execute(
            """
            UPDATE content_publication_attempts SET status = 'sent',
                telegram_message_id = ?, completed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE content_queue_id = ? AND status = 'sending'
            """,
            (telegram_message_id, item_id),
        )
        cursor = conn.execute(
            """
            UPDATE content_queue SET status = 'published', external_message_id = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND created_by = ? AND version = ? AND status = 'approved'
            """,
            (telegram_message_id, item_id, created_by, version),
        )
        if cursor.rowcount != 1:
            raise ContentQueueConflictError("Nashr navbatiga natija yozilmadi.")
        return _content_queue_row(
            conn.execute("SELECT * FROM content_queue WHERE id = ?", (item_id,)).fetchone()
        )


def fail_content_queue_publication(item_id, error_type, db_path=DB_PATH):
    """Nashr xatosining faqat turini saqlaydi, mazmun yoki maxfiy qiymatni emas."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    error_type = re.sub(r"[^A-Za-z0-9_]", "", str(error_type))[:80] or "Noma'lumXato"
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE content_publication_attempts SET status = 'failed', error_type = ?,
                completed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE content_queue_id = ? AND status = 'sending'
            """,
            (error_type, item_id),
        )
        row = conn.execute(
            "SELECT * FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def resolve_content_publication_attempt(
    item_id, owner_id, attempt_no, outcome, telegram_message_id=None, db_path=DB_PATH
):
    """Egasi kanalni tekshirgach noma'lum nashr urinishini yakunlaydi."""
    item_id = _musbat_butun_sonni_tekshirish(item_id, "Kontent ID raqami")
    owner_id = _musbat_butun_sonni_tekshirish(owner_id, "Ega ID raqami")
    attempt_no = _musbat_butun_sonni_tekshirish(attempt_no, "Nashr urinish raqami")
    if outcome not in {"sent", "not_sent"}:
        raise ValueError("Natija yuborildi yoki yuborilmadi bo'lishi kerak.")
    if outcome == "sent":
        if (
            isinstance(telegram_message_id, bool)
            or not str(telegram_message_id or "").isdigit()
            or int(telegram_message_id) < 1
        ):
            raise ValueError("Yuborilgan post uchun musbat Telegram xabar ID si kerak.")
        telegram_message_id = str(telegram_message_id)
    elif telegram_message_id is not None:
        raise ValueError("Yuborilmadi holatida xabar ID si kiritilmaydi.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        qator = conn.execute(
            "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
            (item_id, owner_id),
        ).fetchone()
        if qator is None:
            raise ContentQueueConflictError("Bu egaga tegishli qoralama topilmadi.")
        urinish = conn.execute(
            "SELECT * FROM content_publication_attempts WHERE content_queue_id = ?",
            (item_id,),
        ).fetchone()
        tarix = conn.execute(
            """
            SELECT * FROM content_publication_attempt_history
            WHERE content_queue_id = ? AND attempt_no = ?
            """,
            (item_id, attempt_no),
        ).fetchone()

        if urinish is None:
            if (
                tarix is not None
                and outcome == "not_sent"
                and tarix["outcome"] == "owner_confirmed_not_sent"
                and qator["status"] == "approved"
            ):
                return _content_queue_row(qator)
            if (
                tarix is not None
                and outcome == "sent"
                and tarix["outcome"] == "owner_confirmed_sent"
                and tarix["telegram_message_id"] == telegram_message_id
                and qator["status"] == "published"
                and qator["external_message_id"] == telegram_message_id
            ):
                return _content_queue_row(qator)
            raise ContentQueueConflictError("Bu urinish topilmadi yoki boshqa amal bilan yakunlangan.")

        if urinish["attempt_no"] != attempt_no:
            raise ContentQueueConflictError("Urinish raqami eskirgan. /post_queue holatini yangilang.")
        if urinish["status"] == "sent":
            if (
                outcome == "sent"
                and urinish["telegram_message_id"] == telegram_message_id
                and qator["status"] == "published"
            ):
                return _content_queue_row(qator)
            raise ContentQueueConflictError("Bu urinish allaqachon yakunlangan.")
        if urinish["status"] not in {"sending", "failed"}:
            raise ContentQueueConflictError("Bu urinishni egasi tekshirishi shart emas yoki u yaroqsiz.")
        if urinish["status"] == "sending":
            try:
                boshlangan = datetime.fromisoformat(
                    urinish["started_at"].replace("Z", "+00:00")
                )
            except (AttributeError, ValueError):
                raise ContentQueueConflictError(
                    "Yuborish urinishining vaqti tekshirilmadi. Kanalni qo'lda tekshiring."
                ) from None
            if datetime.now(timezone.utc) - boshlangan.astimezone(timezone.utc) < timedelta(minutes=2):
                raise ContentQueueConflictError(
                    "Yuborish jarayoni hali yakunlanmagan. Ikki daqiqa kutib, kanalni qayta tekshiring."
                )
        if qator["status"] != "approved":
            raise ContentQueueConflictError("Tekshirilayotgan urinish tasdiqlangan qoralamaga tegishli emas.")
        if tarix is not None:
            raise ContentQueueConflictError("Bu urinish bo'yicha egasining qarori oldin saqlangan.")

        yakun = "owner_confirmed_sent" if outcome == "sent" else "owner_confirmed_not_sent"
        conn.execute(
            """
            INSERT INTO content_publication_attempt_history (
                content_queue_id, attempt_no, version, outcome, destination,
                telegram_message_id, error_type, confirmed_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id, attempt_no, qator["version"], yakun, urinish["destination"],
                telegram_message_id, urinish["error_type"], owner_id,
            ),
        )
        if outcome == "sent":
            conn.execute(
                """
                UPDATE content_publication_attempts SET status = 'sent',
                    telegram_message_id = ?,
                    completed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE content_queue_id = ? AND attempt_no = ? AND status IN ('sending', 'failed')
                """,
                (telegram_message_id, item_id, attempt_no),
            )
            conn.execute(
                """
                UPDATE content_queue SET status = 'published', external_message_id = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND created_by = ? AND status = 'approved'
                """,
                (telegram_message_id, item_id, owner_id),
            )
            saved = conn.execute(
                "SELECT status, external_message_id FROM content_queue WHERE id = ? AND created_by = ?",
                (item_id, owner_id),
            ).fetchone()
            if saved is None or saved["status"] != "published" or saved["external_message_id"] != telegram_message_id:
                raise ContentQueueConflictError("Tasdiqlangan yuborish ID si qoralamaga bog'lanmadi.")
        else:
            conn.execute(
                "DELETE FROM content_publication_attempts WHERE content_queue_id = ? AND attempt_no = ?",
                (item_id, attempt_no),
            )
        return _content_queue_row(
            conn.execute(
                "SELECT * FROM content_queue WHERE id = ? AND created_by = ?",
                (item_id, owner_id),
            ).fetchone()
        )


def get_yhq_quiz_state(attempt_id, user_id, db_path=DB_PATH):
    attempt_id = _musbat_butun_sonni_tekshirish(attempt_id, "Sinov ID raqami")
    _musbat_butun_sonni_tekshirish(user_id, "Foydalanuvchi ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _yhq_attempt_state(conn, attempt_id, user_id)


def submit_yhq_answer(attempt_id, sequence_no, selected_choice, user_id, db_path=DB_PATH):
    """Javobni bir marta yozadi; takror bosilgan tugma natijani o'zgartirmaydi."""
    attempt_id = _musbat_butun_sonni_tekshirish(attempt_id, "Sinov ID raqami")
    if isinstance(sequence_no, bool) or not isinstance(sequence_no, int) or not 1 <= sequence_no <= 10:
        raise ValueError("Savol tartib raqami 1 dan 10 gacha bo'lishi kerak.")
    if not isinstance(selected_choice, str) or selected_choice.upper() not in {"A", "B", "C"}:
        raise ValueError("Javob A, B yoki C bo'lishi kerak.")
    selected_choice = selected_choice.upper()
    _musbat_butun_sonni_tekshirish(user_id, "Foydalanuvchi ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        attempt = conn.execute(
            "SELECT * FROM yhq_quiz_attempts WHERE id = ? AND user_id = ?",
            (attempt_id, user_id),
        ).fetchone()
        if attempt is None:
            return None
        item = conn.execute(
            """
            SELECT i.*, q.question_text, q.choices_json, q.correct_choice,
                q.explanation, q.rule_reference, q.source_title, q.source_url, q.verified_on
            FROM yhq_quiz_items AS i JOIN yhq_questions AS q ON q.id = i.question_id
            WHERE i.attempt_id = ? AND i.sequence_no = ?
            """,
            (attempt_id, sequence_no),
        ).fetchone()
        if item is None:
            raise ValueError("Bu tartib raqamli savol ushbu sinovga tegishli emas.")
        item_data = dict(item)
        if item["selected_choice"] is not None:
            state = _yhq_attempt_state(conn, attempt_id, user_id)
            return {
                "attempt": state["attempt"],
                "answer": item_data,
                "already_answered": True,
                "state": state,
            }
        if attempt["status"] != "active":
            raise DatabaseOperationError("Bu sinov yakunlangan.")
        next_item = conn.execute(
            """SELECT sequence_no FROM yhq_quiz_items WHERE attempt_id = ?
            AND selected_choice IS NULL ORDER BY sequence_no LIMIT 1""",
            (attempt_id,),
        ).fetchone()
        if next_item is None or next_item["sequence_no"] != sequence_no:
            raise DatabaseOperationError("Avval oldingi savolga javob bering.")
        is_correct = int(selected_choice == item["correct_choice"])
        answered_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            """
            UPDATE yhq_quiz_items SET selected_choice = ?, is_correct = ?, answered_at = ?
            WHERE attempt_id = ? AND sequence_no = ? AND selected_choice IS NULL
            """,
            (selected_choice, is_correct, answered_at, attempt_id, sequence_no),
        )
        score = conn.execute(
            "SELECT COALESCE(SUM(is_correct), 0) FROM yhq_quiz_items WHERE attempt_id = ?",
            (attempt_id,),
        ).fetchone()[0]
        remaining = conn.execute(
            "SELECT COUNT(*) FROM yhq_quiz_items WHERE attempt_id = ? AND selected_choice IS NULL",
            (attempt_id,),
        ).fetchone()[0]
        if remaining == 0:
            conn.execute(
                """UPDATE yhq_quiz_attempts SET correct_count = ?, status = 'completed', completed_at = ?
                WHERE id = ? AND user_id = ? AND status = 'active'""",
                (score, answered_at, attempt_id, user_id),
            )
        else:
            conn.execute(
                "UPDATE yhq_quiz_attempts SET correct_count = ? WHERE id = ? AND user_id = ?",
                (score, attempt_id, user_id),
            )
        state = _yhq_attempt_state(conn, attempt_id, user_id)
        item_data["selected_choice"] = selected_choice
        item_data["is_correct"] = is_correct
        item_data["answered_at"] = answered_at
        return {
            "attempt": state["attempt"],
            "answer": item_data,
            "already_answered": False,
            "state": state,
        }


if __name__ == "__main__":
    initialize_database()
    print(f"LifeOS bazasi tayyor: {DB_PATH}")
