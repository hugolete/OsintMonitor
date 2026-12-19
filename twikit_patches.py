"""
All monkey patches for twikit, in one place. Import before using twikit:

    import twikit_patches  # noqa: F401

  - ClientTransaction.get_indices            -> new x-web chunk discovery (below)
  - ClientTransaction.get_frames             -> ignore non-SVG loading-x-anim-* elements
  - ClientTransaction.generate_transaction_id -> ensure self.key exists (legacy safety)
  - User.__init__                            -> tolerate missing fields in user payloads

get_indices details:

X moved from the old "responsive-web" client to the new "x-web" (Vite) client.
The homepage no longer has the `"ondemand.s":"<hash>"` chunk map. The key byte
indices (the `(e[12],16)` pattern) now sit in a lazily imported chunk, found
like this:

    homepage -> entry-client-*.js -> startup-dynamic-*.js
             -> import(`./<hash>.js`).then(e=>e.default())  -> indices

All file names are content hashes that change with each deploy, so they are
discovered at runtime. The old responsive-web lookup is kept as a fallback.


"""
import re

import twikit.x_client_transaction.transaction as _tx_mod

XWEB_BASE = "https://abs.twimg.com/x-web/x-web/"

# Old (responsive-web) layout
_OLD_ONDEMAND_INDEX_REGEX = re.compile(r""",(\d+):["']ondemand\.s["']""")
_OLD_ONDEMAND_HASH_PATTERN = r',{}:"([0-9a-f]+)"'

# New (x-web) layout
_ENTRY_REGEX = re.compile(r"""https://abs\.twimg\.com/x-web/x-web/(entry-client[\w.-]*\.js)""")
_STARTUP_DYNAMIC_REGEX = re.compile(r"""assets/(startup-dynamic-[\w-]+\.js)""")
_TX_CHUNK_REGEX = re.compile(
    r"""import\(\s*[`'"]\./([\w-]+\.js)[`'"]\s*\)\s*\.then\(\s*(\w+)\s*=>\s*\2\.default\(\)\s*\)""")


def _extract_indices(js_text):
    indices = [int(m.group(2)) for m in _tx_mod.INDICES_REGEX.finditer(js_text)]
    return indices if len(indices) >= 2 else None


async def _fetch(session, url, headers):
    resp = await session.request(method="GET", url=url, headers=headers)
    return resp.text


async def _indices_from_old_layout(html, session, headers):
    m = _OLD_ONDEMAND_INDEX_REGEX.search(html)
    if not m:
        return None
    h = re.search(_OLD_ONDEMAND_HASH_PATTERN.format(m.group(1)), html)
    if not h:
        return None
    url = f"https://abs.twimg.com/responsive-web/client-web/ondemand.s.{h.group(1)}a.js"
    return _extract_indices(await _fetch(session, url, headers))


async def _indices_from_xweb_layout(html, session, headers):
    entry = _ENTRY_REGEX.search(html)
    if not entry:
        return None
    entry_js = await _fetch(session, XWEB_BASE + entry.group(1), headers)

    dyn = _STARTUP_DYNAMIC_REGEX.search(entry_js)
    if not dyn:
        return None
    dyn_js = await _fetch(session, XWEB_BASE + "assets/" + dyn.group(1), headers)

    # Usually exactly one match; try each candidate and keep the first that has indices
    for chunk in dict.fromkeys(m.group(1) for m in _TX_CHUNK_REGEX.finditer(dyn_js)):
        indices = _extract_indices(await _fetch(session, XWEB_BASE + "assets/" + chunk, headers))
        if indices:
            return indices
    return None


async def _patched_get_indices(self, home_page_response, session, headers):
    response = self.validate_response(home_page_response) or self.home_page_response
    html = str(response)

    indices = (await _indices_from_xweb_layout(html, session, headers)
               or await _indices_from_old_layout(html, session, headers))
    if not indices:
        raise Exception("Couldn't get KEY_BYTE indices (X changed its web client again?)")
    return indices[0], indices[1:]


def _patched_get_frames(self, response=None):
    # The x-web page also has <style id="loading-x-anim-css"> and
    # <div id="loading-x-anim-svgs">, which twikit's "[id^='loading-x-anim']"
    # selector picks up. Keep only the numbered SVGs loading-x-anim-0..3.
    response = self.validate_response(response) or self.home_page_response
    frames = response.select("svg[id^='loading-x-anim-']")
    return [f for f in frames if re.fullmatch(r"loading-x-anim-\d+", f.get("id", ""))]


_tx_mod.ClientTransaction.get_indices = _patched_get_indices
_tx_mod.ClientTransaction.get_frames = _patched_get_frames


# ---------------------------------------------------------------------------
# generate_transaction_id: make sure `self.key` exists even if init() did not
# set it. Probably obsolete (init() always sets it now), but harmless.
# ---------------------------------------------------------------------------
_original_generate = _tx_mod.ClientTransaction.generate_transaction_id


def _patched_generate_transaction_id(self, method, path, response=None, key=None):
    if not hasattr(self, 'key'):
        self.key = None
    return _original_generate(self, method, path, response=response, key=key)


_tx_mod.ClientTransaction.generate_transaction_id = _patched_generate_transaction_id


# ---------------------------------------------------------------------------
# User.__init__: tolerate missing fields in X's user payloads (.get instead of [])
# ---------------------------------------------------------------------------
from twikit.user import User

_original_init = User.__init__

def _patched_init(self, client, data):
    legacy = data.get('legacy', {})

    self._client = client
    self.id = data.get('rest_id')
    self.created_at = legacy.get('created_at')
    self.name = legacy.get('name')
    self.screen_name = legacy.get('screen_name')
    self.profile_image_url = legacy.get('profile_image_url_https')
    self.profile_banner_url = legacy.get('profile_banner_url')
    self.url = legacy.get('url')
    self.location = legacy.get('location')
    self.description = legacy.get('description')

    try:
        self.description_urls = legacy.get('entities', {}).get('description', {}).get('urls', [])
    except:
        self.description_urls = []

    self.urls = legacy.get('entities', {}).get('url', {}).get('urls')
    self.pinned_tweet_ids = legacy.get('pinned_tweet_ids_str', [])

    self.is_blue_verified = data.get('is_blue_verified')
    self.verified = legacy.get('verified')
    self.possibly_sensitive = legacy.get('possibly_sensitive')
    self.can_dm = legacy.get('can_dm')
    self.can_media_tag = legacy.get('can_media_tag')
    self.want_retweets = legacy.get('want_retweets')
    self.default_profile = legacy.get('default_profile')
    self.default_profile_image = legacy.get('default_profile_image')
    self.has_custom_timelines = legacy.get('has_custom_timelines')
    self.followers_count = legacy.get('followers_count')
    self.fast_followers_count = legacy.get('fast_followers_count')
    self.normal_followers_count = legacy.get('normal_followers_count')
    self.following_count = legacy.get('friends_count')
    self.favourites_count = legacy.get('favourites_count')
    self.listed_count = legacy.get('listed_count')
    self.media_count = legacy.get('media_count')
    self.statuses_count = legacy.get('statuses_count')
    self.is_translator = legacy.get('is_translator')
    self.translator_type = legacy.get('translator_type')
    self.withheld_in_countries = legacy.get('withheld_in_countries', [])
    self.protected = legacy.get('protected', False)

User.__init__ = _patched_init
