# MONKEY PATCH: Remove this block when twikit is updated to fix ON_DEMAND_FILE_REGEX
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


load_dotenv()
USERNAME = os.getenv("TWT_USERNAME")
EMAIL = os.getenv("TWT_EMAIL")
PASSWORD = os.getenv("TWT_PASSWORD")

client = Client(language='en-US',user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")

async def main():
    """await client.login(
        auth_info_1=USERNAME,
        auth_info_2=EMAIL,
        password=PASSWORD,
    )"""

    cookies = {
        "auth_token": os.getenv("AUTH_TOKEN"),
        "ct0": os.getenv("CT0"),
        "_twitter_sess": os.getenv("_TWITTER_SESS"),
        "twid": os.getenv("TWID"),
        "kdt": os.getenv("KDT"),
        "__cf_bm": os.getenv("__CF_BM"),
    }

    client.set_cookies(cookies)
    client.http.headers.update({
        "x-csrf-token": cookies["ct0"],
    })

    list = await client.get_list(os.getenv('LIST_ID'))

    tweets = await list.get_tweets()
    count = 0

    for tweet in tweets:
        count+=1
        print("Tweet n°", count)

        print(tweet.id)
        print(tweet.user.screen_name)
        print(tweet.created_at)
        print(tweet.text)
        print("\n")


asyncio.run(main())
