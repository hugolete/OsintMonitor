# Monkey patches for twikit (X web client changes) - see twikit_patches.py
import twikit_patches  # noqa: F401

import asyncio
import json
import os
from twikit import Client
from dotenv import load_dotenv


load_dotenv()
USERNAME = os.getenv("TWT_USERNAME")
EMAIL = os.getenv("TWT_EMAIL")
PASSWORD = os.getenv("TWT_PASSWORD")
COOKIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "x_cookies.json")

client = Client(language='en-US',user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")

async def main():
    """await client.login(
        auth_info_1=USERNAME,
        auth_info_2=EMAIL,
        password=PASSWORD,
    )"""

    # Same cookie source as the bot (news_collector.py), refreshed by utils/cookie_retriever.py
    with open(COOKIES_FILE, 'r', encoding='utf-8') as f:
        cookies = {c['name']: c['value'] for c in json.load(f)}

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
