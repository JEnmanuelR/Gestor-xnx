from __future__ import annotations

import aiosqlite


class Database:
    def __init__(self, path: str) -> None:
        self.path = path

    async def init(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS dest_channels (
                    chat_id INTEGER PRIMARY KEY
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS schedules (
                    hhmm TEXT PRIMARY KEY
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS content_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_chat_id INTEGER NOT NULL,
                    source_message_id INTEGER NOT NULL,
                    final_caption TEXT,
                    media_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS dispatch_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content_id INTEGER NOT NULL,
                    dest_chat_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    error_text TEXT,
                    sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(content_id, dest_chat_id)
                )
                """
            )
            await db.commit()

    async def set_setting(self, key: str, value: str) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            await db.commit()

    async def get_setting(self, key: str) -> str | None:
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = await cursor.fetchone()
            return row[0] if row else None

    async def add_channel(self, chat_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("INSERT OR IGNORE INTO dest_channels(chat_id) VALUES(?)", (chat_id,))
            await db.commit()

    async def remove_channel(self, chat_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("DELETE FROM dest_channels WHERE chat_id = ?", (chat_id,))
            await db.commit()

    async def list_channels(self) -> list[int]:
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("SELECT chat_id FROM dest_channels ORDER BY chat_id")
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def add_schedule(self, hhmm: str) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("INSERT OR IGNORE INTO schedules(hhmm) VALUES(?)", (hhmm,))
            await db.commit()

    async def remove_schedule(self, hhmm: str) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("DELETE FROM schedules WHERE hhmm = ?", (hhmm,))
            await db.commit()

    async def list_schedules(self) -> list[str]:
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("SELECT hhmm FROM schedules ORDER BY hhmm")
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def enqueue_content(
        self,
        source_chat_id: int,
        source_message_id: int,
        final_caption: str,
        media_type: str,
    ) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO content_queue(source_chat_id, source_message_id, final_caption, media_type)
                VALUES(?, ?, ?, ?)
                """,
                (source_chat_id, source_message_id, final_caption, media_type),
            )
            await db.commit()

    async def get_pending_content(self) -> list[tuple[int, int, int, str]]:
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute(
                """
                SELECT id, source_chat_id, source_message_id, COALESCE(final_caption, '')
                FROM content_queue
                WHERE status = 'pending'
                ORDER BY created_at ASC
                """
            )
            rows = await cursor.fetchall()
            return [(row[0], row[1], row[2], row[3]) for row in rows]

    async def mark_content_sent(self, content_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("UPDATE content_queue SET status = 'sent' WHERE id = ?", (content_id,))
            await db.commit()

    async def log_dispatch(self, content_id: int, dest_chat_id: int, status: str, error_text: str) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO dispatch_log(content_id, dest_chat_id, status, error_text)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(content_id, dest_chat_id)
                DO UPDATE SET status=excluded.status, error_text=excluded.error_text, sent_at=CURRENT_TIMESTAMP
                """,
                (content_id, dest_chat_id, status, error_text),
            )
            await db.commit()
