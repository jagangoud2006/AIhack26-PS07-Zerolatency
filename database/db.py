"""SQLite connection management and parameterized query helpers for RouteOpt AI."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from database.schema import SCHEMA_SQL
from src.config import DATABASE_PATH, DEFAULT_DEPOT, DEFAULT_SETTINGS

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Thread-safe SQLite database helper with schema initialization."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DATABASE_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with row factory and foreign keys enabled."""
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            logger.exception("Database operation failed: %s", exc)
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create database tables and seed default depot and settings if missing."""
        with self.connection() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.execute(
                """
                INSERT OR IGNORE INTO warehouses (id, name, address, latitude, longitude, is_default)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (
                    DEFAULT_DEPOT["id"],
                    DEFAULT_DEPOT["name"],
                    DEFAULT_DEPOT["address"],
                    DEFAULT_DEPOT["latitude"],
                    DEFAULT_DEPOT["longitude"],
                ),
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO app_config (key, value)
                    VALUES (?, ?)
                    """,
                    (key, str(value)),
                )

    def fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Execute a SELECT query and return all rows as dictionaries."""
        with self.connection() as conn:
            cursor = conn.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def fetch_one(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """Execute a SELECT query and return one row as a dictionary or None."""
        with self.connection() as conn:
            cursor = conn.execute(query, params)
            row = cursor.fetchone()
            return dict(row) if row is not None else None

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> int:
        """Execute a write statement and return affected row count."""
        with self.connection() as conn:
            cursor = conn.execute(query, params)
            return cursor.rowcount

    def execute_many(self, query: str, rows: list[tuple[Any, ...]]) -> int:
        """Execute a parameterized batch statement."""
        if not rows:
            return 0
        with self.connection() as conn:
            cursor = conn.executemany(query, rows)
            return cursor.rowcount

    def get_config(self) -> dict[str, str]:
        """Return all key-value application settings."""
        rows = self.fetch_all("SELECT key, value FROM app_config ORDER BY key")
        return {row["key"]: row["value"] for row in rows}

    def set_config(self, key: str, value: str) -> None:
        """Upsert a configuration setting."""
        self.execute(
            """
            INSERT INTO app_config (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, str(value)),
        )


def get_db(db_path: Path | str | None = None) -> DatabaseManager:
    """Return a DatabaseManager instance."""
    return DatabaseManager(db_path=db_path)

