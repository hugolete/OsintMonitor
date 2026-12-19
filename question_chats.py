"""Follow-up conversations for /question, one Gemini chat per Discord thread.

State lives in memory only: a bot restart ends every conversation (the listener tells the user
once, see `expired_threads`).
"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC

from db.db import SessionLocal
from db.models import Tweet
from gemini_utils import build_tweet_context

# The session ends once the size of the last Gemini call goes over this. Kept under the 250k
# tokens/minute quota so a single call can never use up the quota on its own.
SESSION_TOKEN_BUDGET = 200_000
# Budget for the "MISE À JOUR" block of one follow-up.
MAX_UPDATE_TWEETS_TOKENS = 30_000
# Max output of a follow-up answer (the first answer uses the per-period limit of /question).
FOLLOWUP_MAX_OUTPUT_TOKENS = 2048
CHAT_TTL = timedelta(hours=2)
# The collector commits a batch in one go: a row flushed just before our query could carry an
# inserted_at slightly *older* than the last sync. Looking back a few seconds avoids losing it;
# the tweets already sent by the previous update are filtered out by id, so nothing is sent twice.
SYNC_SAFETY_MARGIN = timedelta(seconds=5)
MAX_EXPIRED_REMEMBERED = 1000


@dataclass
class ChatSession:
    chat: object                 # google.genai AsyncChat
    owner_id: int                # Discord id of the user who ran /question
    last_sync: datetime          # tweets saved after this moment are "new" for this chat
    last_used: datetime = field(default_factory=lambda: datetime.now(UTC))
    pending_sync: datetime | None = None   # set by fetch_update, copied to last_sync once the call succeeded
    sent_ids: set[str] = field(default_factory=set)       # tweets of the last update (they sit inside the safety margin)
    pending_ids: set[str] = field(default_factory=set)    # set by fetch_update, copied to sent_ids once the call succeeded
    prompt_tokens: int = 0       # size of the last Gemini call (usage_metadata.prompt_token_count)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


active_chats: dict[int, ChatSession] = {}   # key = thread id
expired_threads: set[int] = set()           # threads whose session ended; the user is told once


def sync_point() -> datetime:
    """Value to store as `last_sync` for a query that is about to run."""
    return datetime.now(UTC) - SYNC_SAFETY_MARGIN


def end_session(thread_id: int) -> None:
    if active_chats.pop(thread_id, None) is not None:
        expired_threads.add(thread_id)


def cleanup_sessions(now: datetime | None = None) -> int:
    """End sessions idle for longer than CHAT_TTL. Returns how many were ended."""
    now = now or datetime.now(UTC)
    idle = [tid for tid, s in active_chats.items() if now - s.last_used > CHAT_TTL]
    for tid in idle:
        end_session(tid)

    if len(expired_threads) > MAX_EXPIRED_REMEMBERED:
        expired_threads.clear()

    return len(idle)


def fetch_update(session: ChatSession) -> tuple[str, int]:
    """Tweets saved since the last successful sync, as a "MISE À JOUR" block for Gemini.

    Returns (block, number of tweets in the block); ("", 0) when nothing new. `last_sync` is NOT
    moved here: the caller does it (from `pending_sync`) once Gemini answered, so a failed call
    sends the same update again next time instead of losing it.
    """
    pending = sync_point()
    with SessionLocal() as db:
        rows = (db.query(Tweet)
                  .filter(Tweet.inserted_at > session.last_sync)
                  .order_by(Tweet.created_at.asc())
                  .all())

    session.pending_sync = pending
    session.pending_ids = {t.id for t in rows}
    new = [t for t in rows if t.id not in session.sent_ids]
    text, kept, total = build_tweet_context(new, budget_tokens=MAX_UPDATE_TWEETS_TOKENS)

    if kept == 0:
        return "", 0

    sample = f" (échantillon sur {total})" if kept < total else ""
    block = (f"### MISE À JOUR — {kept} nouveaux tweets{sample} collectés depuis "
             f"{session.last_sync:%H:%M} UTC (heures en UTC) :\n{text}")

    return block, kept
