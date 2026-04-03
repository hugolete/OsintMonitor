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
    print("Cookies chargés avec succès !")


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
            print("Tweet n°", count)

            print(tweet.id)
            print(tweet.user.screen_name)
            print(tweet.created_at)
            print(tweet.text)
            print("\n")"""

            tweet_datetime = parse_twitter_date(tweet.created_at)

            new_tweet = Tweet(id=tweet.id, author=tweet.user.screen_name, created_at=tweet_datetime, text=tweet.text)
            db.merge(new_tweet)

        db.commit()
        print(f"{len(tweets)} nouveaux tweets enregistrés")
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

#asyncio.run(read_tweets())
