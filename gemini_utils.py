"""Shared helpers for the Gemini-powered commands (/summary, /question, ...).

Kept out of discord_bot.py so the size logic (tweet budget, answer length, Discord splitting)
lives in one place and can be tested without a Discord connection.
"""
import re
from dataclasses import dataclass
from google.genai import errors, types

MODEL = "gemini-3.5-flash-lite"

# --- Input size -------------------------------------------------------------------------------
# Budget for the tweets section of a prompt. Measured on the local DB: ~65 tokens per tweet once
# formatted, i.e. ~1,500 tweets. The estimate below (chars / 3) overestimates a little on purpose.
MAX_TWEET_TOKENS = 100_000
CHARS_PER_TOKEN = 3 # estimation

# --- Output size ------------------------------------------------------------------------------
# Longer periods contain more events, so they get a longer answer. The token cap is deliberately
# higher than the character limit given in the prompt: it leaves headroom (Gemini may spend part of
# it on internal reasoning) so a normal answer is never cut off.
MAX_OUTPUT_BY_HOURS = {1: 2048, 2: 2048, 3: 2048, 6: 3072, 12: 4096, 24: 4096}
# Character limit announced to Gemini in the prompt (see {limite_caracteres} in system_prompt.py).
MAX_CHARS_BY_HOURS = {1: 2000, 2: 2000, 3: 2000, 6: 3000, 12: 4000, 24: 4000}

DISCORD_LIMIT = 2000
CHUNK_SIZE = 1990  # a little under the limit, as a safety margin

TRUNCATED_WARNING = "\n\n⚠️ *Réponse tronquée (limite de longueur atteinte).*"

_URL_RE = re.compile(r"https?://\S+")
_SPACES_RE = re.compile(r"\s+")


# --- Tweets -----------------------------------------------------------------------------------
def estimate_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN + 1


def _clean_text(text: str) -> str:
    """Remove links (Gemini can't open them) and collapse whitespace."""
    return _SPACES_RE.sub(" ", _URL_RE.sub("", text or "")).strip()


def format_tweets(tweets) -> list[str]:
    """One compact line per tweet, in chronological order, without duplicates.

    Tweets that are empty once links are removed, or whose text is identical to an earlier one
    (retweets, repeated posts), are dropped.
    """
    lines = []
    seen = set()

    for t in sorted(tweets, key=lambda t: t.created_at):
        text = _clean_text(t.text)
        key = text.casefold()

        if not text or key in seen:
            continue

        seen.add(key)
        lines.append(f"[{t.created_at:%d/%m %H:%M}] [@{t.author}]: {text}")

    return lines


def build_tweet_context(tweets, budget_tokens: int = MAX_TWEET_TOKENS) -> tuple[str, int, int]:
    """Format tweets for a prompt, staying under a token budget.

    If everything fits, everything is sent. Otherwise tweets are sampled **evenly over time**
    (rather than keeping only the most recent ones), so the whole requested period stays covered.

    Returns (text, number of tweets kept, number of tweets available after cleaning).
    """
    lines = format_tweets(tweets)
    total = len(lines)
    if total == 0:
        return "", 0, 0

    total_tokens = estimate_tokens("\n".join(lines))
    if total_tokens <= budget_tokens:
        return "\n".join(lines), total, total

    kept = max(1, int(total * budget_tokens / total_tokens))

    while True:
        indices = [i * total // kept for i in range(kept)]  # evenly spaced, strictly increasing
        text = "\n".join(lines[i] for i in indices)
        # The first guess uses the average line length; the sampled lines can be longer than
        # average, so shrink until the budget is really respected.
        if kept == 1 or estimate_tokens(text) <= budget_tokens:
            return text, kept, total

        kept = min(kept - 1, int(kept * 0.95))


def tweets_header(kept: int, total: int) -> str:
    header = "### TWEETS À ANALYSER (heures en UTC)"
    if kept < total:
        header += (f" — ÉCHANTILLON de {kept} tweets sur {total} "
                   f"(volume élevé, répartis uniformément sur la période)")

    return header + " :"


# --- Gemini call ------------------------------------------------------------------------------
def make_config(max_output_tokens: int, system_instruction: str | None = None) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        temperature=0,
        top_p=0.95,
        top_k=20,
        max_output_tokens=max_output_tokens,
        system_instruction=system_instruction,
        safety_settings=[
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
        ],
    )


@dataclass
class GeminiAnswer:
    text: str | None   # None when Gemini returned nothing usable
    truncated: bool    # True when the max_output_tokens limit was hit
    reason: str        # finish reason (or block reason) as text, for messages and logs

    @property
    def ok(self) -> bool:
        return self.text is not None


def parse_response(response) -> GeminiAnswer:
    """Turn a Gemini response into a safe-to-use answer.

    Handles the two cases the bot used to ignore: an empty/blocked answer (response.text is None)
    and an answer cut at max_output_tokens (a warning line is appended to the text).
    """
    candidate = response.candidates[0] if response.candidates else None

    if candidate is not None and candidate.finish_reason is not None:
        reason = candidate.finish_reason.name
    elif response.prompt_feedback is not None and response.prompt_feedback.block_reason is not None:
        reason = f"PROMPT_{response.prompt_feedback.block_reason.name}"
    else:
        reason = "UNKNOWN"

    text = response.text
    if not text or not text.strip():
        return GeminiAnswer(text=None, truncated=False, reason=reason)

    truncated = reason == "MAX_TOKENS"
    if truncated:
        text = text.rstrip() + TRUNCATED_WARNING

    return GeminiAnswer(text=text, truncated=truncated, reason=reason)


def empty_answer_message(answer: GeminiAnswer) -> str:
    return f"Gemini n'a renvoyé aucune réponse exploitable (raison : {answer.reason}). Reformule ou réessaie."


def log_token_usage(prompt: str, response) -> None:
    """Compare our local estimate with Gemini's exact count, to tune CHARS_PER_TOKEN over time."""
    usage = response.usage_metadata
    real = usage.prompt_token_count if usage else "?"
    print(f"Tokens du prompt : estimé {estimate_tokens(prompt)} / réel {real}")


def gemini_error_message(error: Exception, action: str) -> str:
    """User-facing message for an exception raised while calling Gemini."""
    if isinstance(error, errors.APIError) and error.code == 429:
        return "Quota Gemini atteint, réessaie dans une minute."

    return f"Error while {action} : {error}"


# --- Discord ----------------------------------------------------------------------------------
def split_message(text: str, limit: int = CHUNK_SIZE) -> list[str]:
    """Split text into chunks of at most `limit` characters, preferably at line breaks."""
    text = text.strip()
    chunks = []

    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit

        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()

    if text:
        chunks.append(text)

    return chunks


async def send_long(channel, text: str) -> None:
    """Send text to a channel/thread in as many messages as needed."""
    for chunk in split_message(text):
        await channel.send(chunk)
