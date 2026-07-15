from datetime import datetime, UTC, timedelta
import discord
import os
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv
from google.genai import types, Client
from db.models import Group, Keyword, Tweet, Summary, Base
from db_funcs import addGroup, addKeyword, deleteGroup, deleteKeyword, updateKeyword, cleanup_old_tweets, get_cached_summary, delete_all_summaries
from news_collector import read_tweets
from system_prompt import SYSTEM_PROMPT, QUESTION_PROMPT
import asyncio
from db.create_db import engine
from db.db import SessionLocal


load_dotenv()
TOKEN = os.getenv('DISCORD_BOT_TOKEN')

intents = discord.Intents.default()
intents.message_content = True # Required to read messages

bot = commands.Bot(command_prefix='!', intents=intents)
tree = bot.tree
gemini_client = Client(api_key=os.getenv("GEMINI_API_KEY"))
server_id = discord.Object(id=os.getenv("SERVER_ID"))

print(f"--- DATABASE INITIALIZED AT: {engine.url} ---")


@bot.event
async def on_ready():
    #await tree.sync(guild=server_id)
    await tree.sync()

    print(f'{bot.user} has connected to Discord!')
    print(f"Base de données connectée sur : {engine.url}")

    asyncio.create_task(read_tweets())

    if not fetch_tweets_task.is_running():
        fetch_tweets_task.start()

    if not maintenance_loop.is_running():
        maintenance_loop.start()


@tasks.loop(minutes=60)
async def maintenance_loop():
    try:
        cleanup_old_tweets()
        print("Old tweets cleared")
    except Exception as e:
        print("Error while clearing old tweets",e)


@tasks.loop(minutes=10)
async def fetch_tweets_task():
    print("Mise à jour du flux X...")
    await read_tweets()


@tree.command(name="hello", description="Says hello!")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message("Hello, world!")


@tree.command(name="add-group", description="Add a group")
async def add_group(interaction: discord.Interaction, name: str):
    await interaction.response.defer(ephemeral=True)

    try:
        newGroup_name = addGroup(name)
        await interaction.followup.send(f"Group {newGroup_name} added !")
    except Exception as e:
        await interaction.followup.send(f"Error while adding this group : {e}")


@tree.command(name="add-keyword", description="Add a keyword")
async def add_keyword(interaction: discord.Interaction, name: str, group_name: str):
    await interaction.response.defer(ephemeral=True)

    try:
        newKeyword_name = addKeyword(name, group_name)
        await interaction.followup.send(f"Keyword {newKeyword_name} added !")
    except Exception as e:
        await interaction.followup.send(f"Error while adding this keyword : {e}")


@tree.command(name="delete-group", description="Delete a group")
async def delete_group(interaction: discord.Interaction, name: str):
    await interaction.response.defer(ephemeral=True)

    try:
        group_name = deleteGroup(name)
        await interaction.followup.send(f"Group {group_name} deleted !")
    except Exception as e:
        await interaction.followup.send(f"Error while deleting this group : {e}")


@tree.command(name="delete-keyword", description="Delete a keyword")
async def delete_keyword(interaction: discord.Interaction, name: str):
    await interaction.response.defer(ephemeral=True)

    try:
        keyword_name = deleteKeyword(name)
        await interaction.followup.send(f"Keyword {keyword_name} deleted !")
    except Exception as e:
        await interaction.followup.send(f"Error while deleting this keyword : {e}")


@tree.command(name="edit-keyword", description="Edit a keyword")
async def edit_keyword(interaction: discord.Interaction, id:int,activity:bool=None,group_id:int=None):
    await interaction.response.defer(ephemeral=True)

    try:
        keyword_id = updateKeyword(id,group_id,activity)
        await interaction.followup.send(f"Keyword with the id {keyword_id} updated !")
    except Exception as e:
        await interaction.followup.send(f"Error while editing this keyword : {e}")


@tree.command(name="scan-tweets",description="Scan for new tweets in the list")
@app_commands.checks.has_permissions(administrator=True)
async def scan_tweets(interaction:discord.Interaction):
    await interaction.response.defer(ephemeral=True)

    try:
        await read_tweets()
        await interaction.followup.send(f"List scanned!")
    except Exception as e:
        await interaction.followup.send(f"Error while scanning for new tweets : {e}")


@tree.command(name="question",description="Ask a question to Gemini about the recent events")
@app_commands.describe(
    heures="Analysis period",
)
@app_commands.choices(heures=[
    app_commands.Choice(name="1 hour", value=1),
    app_commands.Choice(name="2 hours", value=2),
    app_commands.Choice(name="3 hours", value=3),
    app_commands.Choice(name="6 hours", value=6),
    app_commands.Choice(name="12 hours", value=12),
    app_commands.Choice(name="24 hours", value=24),
])
async def ask_question(interaction: discord.Interaction, heures: app_commands.Choice[int], question:str=None):
    await interaction.response.defer(thinking=True)
    duree_heures = heures.value
    db = SessionLocal()
    time_limit = datetime.now(UTC) - timedelta(hours=duree_heures)

    try:
        # Fetch tweets
        tweets = db.query(Tweet).filter(Tweet.created_at >= time_limit).order_by(Tweet.created_at.desc()).all()

        if not tweets:
            await interaction.followup.send(f"Désolé, je n'ai aucun tweet en base pour les dernières {duree_heures}h.")
            return

        # prompt système + variables
        tweets_ia = "\n".join(
            [f"[{t.created_at.replace(tzinfo=UTC)}] [@{t.author}]: {t.text}" for t in tweets[:100]])

        print(f"Analyse de {len(tweets)} tweets lancée pour répondre a la question de l'utilisateur...")
        print("Question : ", question)

        prompt = QUESTION_PROMPT.format(
            heures=duree_heures,
            question=question
        )

        prompt_final = f"{prompt}\n### TWEETS À ANALYSER :\n{tweets_ia}"

        response = await gemini_client.aio.models.generate_content(
            model="gemini-3.1-flash-lite",
            contents=prompt_final,
            config=types.GenerateContentConfig(
                temperature=0,
                top_p=0.95,
                top_k=20,
                max_output_tokens=2048,
                safety_settings=[
                    types.SafetySetting(
                        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                        threshold=types.HarmBlockThreshold.BLOCK_NONE,
                    ),
                    types.SafetySetting(
                        category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                        threshold=types.HarmBlockThreshold.BLOCK_NONE,
                    ),
                ]
            ),
        )

        reponse = response.text

        # envoyer sur Discord
        header = f"# **[Réponse à la question: {duree_heures}h]**\n"
        await interaction.followup.send(header)

        if len(reponse) > 2000:
            # On coupe en deux si vraiment ça dépasse (sécurité ultime)
            await interaction.channel.send(reponse[:1990])
            await interaction.channel.send(f"... (suite)\n{reponse[1990:]}")
        else:
            await interaction.channel.send(reponse)
    except Exception as e:
        await interaction.followup.send(f"Error while creating the summary : {e}")
        print(f"Erreur lors de la création du summary : {e}")
    finally:
        db.close()


@bot.tree.command(name="summary", description="Generate a summary of recent events")
@app_commands.describe(
    heures="Analysis period",
    groupe="Specific group to generate a summary for"
)
@app_commands.choices(heures=[
    app_commands.Choice(name="1 hour", value=1),
    app_commands.Choice(name="2 hours", value=2),
    app_commands.Choice(name="3 hours", value=3),
    app_commands.Choice(name="6 hours", value=6),
    app_commands.Choice(name="12 hours", value=12),
    app_commands.Choice(name="24 hours", value=24),
])
async def summary(
    interaction: discord.Interaction,
    heures: app_commands.Choice[int],
    groupe: str=None
):
    await interaction.response.defer(thinking=True)
    duree_heures = heures.value
    db = SessionLocal()
    group_id = None
    keywords_list = []
    time_limit = datetime.now(UTC) - timedelta(hours=duree_heures)

    try:
        #récupérer groupe & cache
        if groupe:
            group = db.query(Group).filter(Group.name == groupe).first()
            print("Groupe trouvé : ",group.name)
            if not group:
                await interaction.followup.send(f"Le groupe {groupe} n'existe pas.")
                return

            group_id = group.id
            keywords = db.query(Keyword).filter(Keyword.group_id == group_id, Keyword.is_active == True).all()
            keywords_list = [k.word for k in keywords]
            print("Liste keywords :", keywords_list)

        cached_report = get_cached_summary(duree_heures,group_id)

        if cached_report:
            header = f"**[{duree_heures}h]** - (Généré il y a {int((datetime.now(UTC) - cached_report.generated_at.replace(tzinfo=UTC)).total_seconds() / 60)} min)_\n\n"
            #await interaction.followup.send(header + cached_report.report_text)
            rapport = cached_report.report_text
            await interaction.followup.send(header)

            if len(rapport) > 2000:
                # On coupe en deux si vraiment ça dépasse (sécurité ultime)
                await interaction.channel.send(rapport[:1990])
                await interaction.channel.send(f"... (suite)\n{rapport[1990:]}")
            else:
                await interaction.channel.send(rapport)

            return

        # si pas de cache, fetch les tweets depuis la table SQL
        tweets = db.query(Tweet).filter(Tweet.created_at >= time_limit).order_by(Tweet.created_at.desc()).all()

        if not tweets:
            await interaction.followup.send(f"Désolé, je n'ai aucun tweet en base pour les dernières {duree_heures}h.")
            return

        # prompt système + variables
        tweets_ia = "\n".join([f"[{t.created_at.replace(tzinfo=UTC)}] [@{t.author}]: {t.text}" for t in tweets[:100]])

        print(f"Analyse de {len(tweets)} tweets lancée...")
        contexte = f"Focus sur les mots-clés : {', '.join(keywords_list)}" if keywords_list else "Veille générale."
        print("Contexte : ",contexte)

        prompt = SYSTEM_PROMPT.format(
            heures=duree_heures,
            contexte_specifique=contexte
        )

        prompt_final = f"{prompt}\n### TWEETS À ANALYSER :\n{tweets_ia}"
        #print("Prompt final : ",prompt_final)

        # envoi a gemini
        response = await gemini_client.aio.models.generate_content(
            model="gemini-3.1-flash-lite",
            contents=prompt_final,
            config=types.GenerateContentConfig(
                temperature=0,
                top_p=0.95,
                top_k=20,
                max_output_tokens=2048,
                safety_settings=[
                    types.SafetySetting(
                        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                        threshold=types.HarmBlockThreshold.BLOCK_NONE,
                    ),
                    types.SafetySetting(
                        category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                        threshold=types.HarmBlockThreshold.BLOCK_NONE,
                    ),
                ]
            ),
        )

        # sauvegarder le résumé reçu en cache
        rapport = response.text
        keywords_string = ", ".join(keywords_list) if keywords_list else "Global"

        insert_rapport = Summary(
            group_id=group_id,
            time_range_hours=duree_heures,
            generated_at=datetime.now(UTC),
            keywords_snapshot=keywords_string,
            report_text=rapport
        )

        try:
            db.add(insert_rapport)
            db.commit()
        except Exception as e:
            print(f"Erreur lors de la mise en cache : {e}")
            db.rollback()

        #envoyer sur Discord
        header = f"# **[Résumé {duree_heures}h]**\n"
        await interaction.followup.send(header)

        if len(rapport) > 2000:
            # On coupe en deux si vraiment ça dépasse (sécurité ultime)
            await interaction.channel.send(rapport[:1990])
            await interaction.channel.send(f"... (suite)\n{rapport[1990:]}")
        else:
            await interaction.channel.send(rapport)
    except Exception as e:
        await interaction.followup.send(f"Error while creating the summary : {e}")
        print(f"Erreur lors de la création du summary : {e}")
    finally:
        db.close()


@tree.command(name="clear-summaries",description="Clear summaries from the table")
@app_commands.checks.has_permissions(administrator=True)
async def clear_summaries(interaction:discord.Interaction):
    await interaction.response.defer(ephemeral=True)

    try:
        delete_all_summaries()
        await interaction.followup.send(f"Summaries cleared !")
    except Exception as e:
        await interaction.followup.send(f"Error while clearing summaries : {e}")


bot.run(TOKEN)
