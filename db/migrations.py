"""Tiny idempotent schema migrations.

`Base.metadata.create_all` creates missing tables but never adds a column to a table that already
exists, so new columns have to be added by hand. These functions are safe to call on every start.
"""
from sqlalchemy import inspect, text


def ensure_inserted_at_column(engine) -> bool:
    """Add `tweets.inserted_at` (+ index) if missing. Returns True when a migration was applied.

    Old rows keep NULL, which is fine: they are older than any conversation, so they never count as
    "new tweets".
    """
    inspector = inspect(engine)
    if "tweets" not in inspector.get_table_names():
        return False  # fresh database: create_all will build the table with the column

    if any(col["name"] == "inserted_at" for col in inspector.get_columns("tweets")):
        return False

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE tweets ADD COLUMN inserted_at DATETIME"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tweets_inserted_at ON tweets (inserted_at)"))
    print("Migration appliquée : colonne tweets.inserted_at ajoutée")
    return True
