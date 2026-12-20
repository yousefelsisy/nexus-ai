"""SQLite FTS5 setup for memory search.

Standalone FTS5 table keyed by memory_id (UUID text). An external-content
table with content_rowid='id' cannot work here: FTS5 rowids are integers
and memory ids are UUID strings (datatype mismatch on insert).
"""

FTS_DDL = [
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
        memory_id UNINDEXED, title, content, tokenize='unicode61'
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
        INSERT INTO memories_fts(memory_id, title, content)
        VALUES (new.id, new.title, new.content);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
        DELETE FROM memories_fts WHERE memory_id = old.id;
        INSERT INTO memories_fts(memory_id, title, content)
        VALUES (new.id, new.title, new.content);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
        DELETE FROM memories_fts WHERE memory_id = old.id;
    END
    """,
]


def ensure_memory_fts(sync_conn) -> None:
    """Create FTS table/triggers if missing and backfill unindexed rows."""
    from sqlalchemy import text

    tables = {
        row[0]
        for row in sync_conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        )
    }
    if "memories" not in tables:
        return
    # Drop a legacy external-content FTS table if present (broken with UUID ids).
    row = sync_conn.execute(
        text("SELECT sql FROM sqlite_master WHERE name='memories_fts'")
    ).fetchone()
    if row and row[0] and "content=" in row[0]:
        for trig in ("memories_ai", "memories_au", "memories_ad"):
            sync_conn.execute(text(f"DROP TRIGGER IF EXISTS {trig}"))
        sync_conn.execute(text("DROP TABLE IF EXISTS memories_fts"))
        row = None
    for ddl in FTS_DDL:
        sync_conn.execute(text(ddl))
    sync_conn.execute(
        text(
            """
            INSERT INTO memories_fts(memory_id, title, content)
            SELECT id, title, content FROM memories
            WHERE id NOT IN (SELECT memory_id FROM memories_fts)
            """
        )
    )
