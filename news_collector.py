# Monkey patches for twikit (X web client changes) - see twikit_patches.py
import twikit_patches  # noqa: F401

import asyncio
import os
from twikit import Client
from dotenv import load_dotenv
from datetime import datetime
import json
from db.models import Tweet
from db.db import SessionLocal
import random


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
