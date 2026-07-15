import twikit.x_client_transaction.transaction as transaction_mod

# On définit la version patchée de la méthode
original_generate = transaction_mod.ClientTransaction.generate_transaction_id

def patched_generate_transaction_id(self, method, path, response=None, key=None):
    # On force la présence de l'attribut 'key' s'il manque à l'appel
    if not hasattr(self, 'key'):
        self.key = None 
    
    # On appelle la logique originale (qui ne plantera plus sur l'AttributeError)
    return original_generate(self, method, path, response=response, key=key)

# On injecte le patch dans la classe originale
transaction_mod.ClientTransaction.generate_transaction_id = patched_generate_transaction_id

print("Monkey patch applique : ClientTransaction.key")

# MONKEY PATCH: Remove this block when twikit is updated to fix ON_DEMAND_FILE_REGEX
import random
import re

_tx_mod = __import__('twikit.x_client_transaction.transaction', fromlist=['ClientTransaction'])
_tx_mod.ON_DEMAND_FILE_REGEX = re.compile(
    r""",(\d+):["']ondemand\.s["']""", flags=(re.VERBOSE | re.MULTILINE))
_tx_mod.ON_DEMAND_HASH_PATTERN = r',{}:"([0-9a-f]+)"'

async def _patched_get_indices(self, home_page_response, session, headers):
    key_byte_indices = []
    response = self.validate_response(home_page_response) or self.home_page_response
    on_demand_file_index = _tx_mod.ON_DEMAND_FILE_REGEX.search(str(response)).group(1)
    regex = re.compile(_tx_mod.ON_DEMAND_HASH_PATTERN.format(on_demand_file_index))
    filename = regex.search(str(response)).group(1)
    on_demand_file_url = f"https://abs.twimg.com/responsive-web/client-web/ondemand.s.{filename}a.js"
    on_demand_file_response = await session.request(method="GET", url=on_demand_file_url, headers=headers)
    key_byte_indices_match = _tx_mod.INDICES_REGEX.finditer(str(on_demand_file_response.text))
    for item in key_byte_indices_match:
        key_byte_indices.append(item.group(2))
    if not key_byte_indices:
        raise Exception("Couldn't get KEY_BYTE indices")
    key_byte_indices = list(map(int, key_byte_indices))
    return key_byte_indices[0], key_byte_indices[1:]

_tx_mod.ClientTransaction.get_indices = _patched_get_indices
# ===================== END MONKEY PATCH
# MONKEY PATCH USER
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

import asyncio
import os
from twikit import Client
from dotenv import load_dotenv
from datetime import datetime
import json
from db.models import Tweet
from db.db import SessionLocal


load_dotenv()
#client twikit
client = Client(language='en-US',user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")


def load_cookies_from_json(client: Client, file_path: str):
    with open(file_path, 'r', encoding='utf-8') as f:
        cookies_list = json.load(f)

    cookies = {cookie['name']: cookie['value'] for cookie in cookies_list}

    # On injecte les cookies dans le client Twikit
    client.set_cookies(cookies)
    client.http.headers.update({
        "x-csrf-token": cookies["ct0"],
    })
    print("Cookies chargÃ©s avec succÃ¨s !")


def parse_twitter_date(date_str: str):
    # Format Twitter standard : Day Month DD HH:MM:SS +0000 YYYY
    fmt = '%a %b %d %H:%M:%S %z %Y'
    return datetime.strptime(date_str, fmt)


async def read_tweets():
    load_cookies_from_json(client, "x_cookies.json")
    #count = 0
    db = SessionLocal()

    delay = random.uniform(5.88, 13.57)
    await asyncio.sleep(delay)

    try:
        list = await client.get_list(os.getenv('LIST_ID'))
        tweets = await list.get_tweets()

        for tweet in tweets:
            """count += 1
            print("Tweet nÂ°", count)

            print(tweet.id)
            print(tweet.user.screen_name)
            print(tweet.created_at)
            print(tweet.text)
            print("\n")"""

            tweet_datetime = parse_twitter_date(tweet.created_at)

            new_tweet = Tweet(id=tweet.id, author=tweet.user.screen_name, created_at=tweet_datetime, text=tweet.text)
            db.merge(new_tweet)

        db.commit()
        print(f"{len(tweets)} nouveaux tweets enregistrÃ©s")
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

#asyncio.run(read_tweets())
