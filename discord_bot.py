from datetime import datetime, UTC, timedelta
import discord
import os
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv
from google.genai import Client
from db.models import Group, Keyword, Tweet, Summary, Base
from db_funcs import addGroup, addKeyword, deleteGroup, deleteKeyword, updateKeyword, cleanup_old_tweets, get_cached_summary, delete_all_summaries
from news_collector import read_tweets
from system_prompt import SYSTEM_PROMPT, QUESTION_PROMPT, FOLLOWUP_RULES
from gemini_utils import (MODEL, MAX_OUTPUT_BY_HOURS, MAX_CHARS_BY_HOURS, build_tweet_context, tweets_header,
                          make_config, parse_response, empty_answer_message, log_token_usage,
                          gemini_error_message, send_long, split_message, estimate_tokens)
from question_chats import (ChatSession, active_chats, expired_threads, end_session, cleanup_sessions,
                            fetch_update, sync_point, SESSION_TOKEN_BUDGET, FOLLOWUP_MAX_OUTPUT_TOKENS, CHAT_TTL)
import asyncio
from db.create_db import engine
from db.db import SessionLocal
from db.migrations import ensure_inserted_at_column


load_dotenv()
TOKEN = os.getenv('DISCORD_BOT_TOKEN')

intents = discord.Intents.default()
intents.message_content = True # Required to read messages

bot = commands.Bot(command_prefix='!', intents=intents)
tree = bot.tree
gemini_client = Client(api_key=os.getenv("GEMINI_API_KEY"))
server_id = discord.Object(id=os.getenv("SERVER_ID"))

print(f"--- DATABASE INITIALIZED AT: {engine.url} ---")
ensure_inserted_at_column(engine)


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

    ended = cleanup_sessions()
    if ended:
        print(f"{ended} conversation(s) /question inactive(s) terminée(s)")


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
async def ask_question(interaction: discord.Interaction, heures: app_commands.Choice[int], question:str):
    await interaction.response.defer(thinking=True)
    duree_heures = heures.value
    db = SessionLocal()
    time_limit = datetime.now(UTC) - timedelta(hours=duree_heures)
    # Pris AVANT la requête : un tweet enregistré pendant l'appel à Gemini sera repris dans la
    # première mise à jour de la conversation au lieu d'être perdu.
    last_sync = sync_point()

    try:
        # Fetch tweets
        tweets = db.query(Tweet).filter(Tweet.created_at >= time_limit).order_by(Tweet.created_at.desc()).all()

        if not tweets:
            await interaction.followup.send(f"Désolé, je n'ai aucun tweet en base pour les dernières {duree_heures}h.")
            return

        # prompt système + variables
        tweets_ia, kept, total = build_tweet_context(tweets)

        print(f"Analyse de {kept}/{total} tweets ({len(tweets)} en base) lancée pour répondre a la question de l'utilisateur...")
        print("Question : ", question)

        prompt = QUESTION_PROMPT.format(
            heures=duree_heures,
            question=question,
            limite_caracteres=MAX_CHARS_BY_HOURS[duree_heures]
        )

        prompt_final = f"{prompt}\n{tweets_header(kept, total)}\n{tweets_ia}"

        # Une conversation (chat) plutôt qu'un appel isolé : l'historique est gardé pour les questions de suivi
        chat = gemini_client.aio.chats.create(
            model=MODEL,
            config=make_config(MAX_OUTPUT_BY_HOURS[duree_heures], system_instruction=FOLLOWUP_RULES),
        )
        response = await chat.send_message(prompt_final)
        # Le system_instruction fait partie du prompt facturé : on l'inclut dans l'estimation
        log_token_usage(f"{FOLLOWUP_RULES}\n{prompt_final}", response)

        answer = parse_response(response)
        if not answer.ok:
            await interaction.followup.send(empty_answer_message(answer))
            return

        # envoyer sur Discord, dans un thread
        header = f"# **[Réponse à la question: {duree_heures}h]**\n"
        header_msg = await interaction.followup.send(header, wait=True)

        thread = None
        # Impossible de créer un thread dans un thread, un forum ou un MP : on répond alors comme avant
        if isinstance(interaction.channel, discord.TextChannel):
            try:
                # Pas header_msg.create_thread : le webhook de followup est "partiel", donc le message
                # renvoyé n'a jamais de .guild (ValueError). On passe par le salon, qui a son serveur.
                partial = interaction.channel.get_partial_message(header_msg.id)
                thread = await partial.create_thread(
                    name=f"❓ {' '.join(question.split())}"[:100],
                    auto_archive_duration=60,
                )
            except (discord.HTTPException, ValueError) as e:
                # HTTPException couvre Forbidden ; ValueError = message sans info de serveur
                print(f"Création du thread impossible (permission 'Create Public Threads' ?) : {e}")

        if thread is not None:
            try:
                await send_long(thread, answer.text)
            except discord.HTTPException as e:
                # Thread créé mais impossible d'y écrire : on ne perd pas la réponse
                print(f"Envoi dans le thread impossible (permission 'Send Messages in Threads' ?) : {e}")
                thread = None

        if thread is None:
            # Via le followup de l'interaction : marche même si le bot ne "voit" pas le salon
            for chunk in split_message(answer.text):
                await interaction.followup.send(chunk)
            return

        # Session enregistrée seulement une fois la réponse bien postée dans le thread
        usage = response.usage_metadata
        active_chats[thread.id] = ChatSession(
            chat=chat,
            owner_id=interaction.user.id,
            last_sync=last_sync,
            # Tweets déjà dans le premier prompt mais enregistrés dans la marge de sync_point() :
            # sans ça, la première mise à jour les renverrait comme "nouveaux".
            sent_ids={t.id for t in tweets
                      if t.inserted_at is not None and t.inserted_at.replace(tzinfo=UTC) > last_sync},
            prompt_tokens=usage.prompt_token_count if usage and usage.prompt_token_count else 0,
        )
        try:
            await thread.send(
                f"💬 Seul·e {interaction.user.mention} peut poser des questions de suivi ici. "
                f"Les nouveaux tweets sont intégrés à chaque message "
                f"(données initiales jusqu'à {datetime.now(UTC):%H:%M} UTC). "
                f"La conversation se termine après {int(CHAT_TTL.total_seconds() // 3600)}h d'inactivité."
            )
        except discord.HTTPException as e:
            # La réponse est déjà postée : pas de message d'erreur à l'utilisateur pour ce message d'info
            print(f"Message d'info du thread non envoyé : {e}")
    except Exception as e:
        await interaction.followup.send(gemini_error_message(e, "answering the question"))
        print(f"Erreur lors de la réponse à la question : {e}")
    finally:
        db.close()


@tree.command(name="summary", description="Generate a summary of recent events")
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
            if not group:
                await interaction.followup.send(f"Le groupe {groupe} n'existe pas.")
                return
            print("Groupe trouvé : ",group.name)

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
            await send_long(interaction.channel, rapport)

            return

        # si pas de cache, fetch les tweets depuis la table SQL
        tweets = db.query(Tweet).filter(Tweet.created_at >= time_limit).order_by(Tweet.created_at.desc()).all()

        if not tweets:
            await interaction.followup.send(f"Désolé, je n'ai aucun tweet en base pour les dernières {duree_heures}h.")
            return

        # prompt système + variables
        tweets_ia, kept, total = build_tweet_context(tweets)

        print(f"Analyse de {kept}/{total} tweets ({len(tweets)} en base) lancée...")
        contexte = f"Focus sur les mots-clés : {', '.join(keywords_list)}" if keywords_list else "Veille générale."
        print("Contexte : ",contexte)

        prompt = SYSTEM_PROMPT.format(
            heures=duree_heures,
            contexte_specifique=contexte,
            limite_caracteres=MAX_CHARS_BY_HOURS[duree_heures]
        )

        prompt_final = f"{prompt}\n{tweets_header(kept, total)}\n{tweets_ia}"

        # envoi a gemini
        response = await gemini_client.aio.models.generate_content(
            model=MODEL,
            contents=prompt_final,
            config=make_config(MAX_OUTPUT_BY_HOURS[duree_heures]),
        )
        log_token_usage(prompt_final, response)

        answer = parse_response(response)
        if not answer.ok:
            # réponse vide/bloquée : on n'écrit rien dans le cache
            await interaction.followup.send(empty_answer_message(answer))
            return

        # sauvegarder le résumé reçu en cache
        rapport = answer.text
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
        await send_long(interaction.channel, rapport)
    except Exception as e:
        await interaction.followup.send(gemini_error_message(e, "creating the summary"))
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


@bot.listen("on_message")  # listen(), pas @bot.event : event remplacerait le handler par défaut et casserait les commandes "!"
async def on_question_followup(message: discord.Message):
    """Questions de suivi posées dans un thread créé par /question."""
    if message.author.bot:
        return

    thread_id = message.channel.id
    session = active_chats.get(thread_id)

    if session is None:
        if thread_id in expired_threads:
            expired_threads.discard(thread_id)  # on ne prévient qu'une fois
            if not message.content.startswith(("!", "/")):
                await message.reply("Session expirée : relance /question pour une nouvelle analyse.")
        return

    # Seul l'auteur de /question peut continuer la conversation (les autres sont ignorés sans bruit)
    if message.author.id != session.owner_id:
        return

    question = message.content.strip()
    if not question or question.startswith(("!", "/")):
        return

    # Un seul appel Gemini à la fois par conversation : deux messages rapprochés se suivent
    async with session.lock:
        # La session a pu se terminer pendant l'attente du verrou
        if active_chats.get(thread_id) is not session:
            return

        # Activité de l'utilisateur, même si l'appel échoue ensuite (429, réponse vide...) :
        # la session ne doit pas expirer pendant qu'il essaie encore.
        session.last_used = datetime.now(UTC)

        try:
            async with message.channel.typing():
                update_block, n_new = fetch_update(session)
                payload = f"{update_block}\n### QUESTION DE SUIVI :\n{question}" if n_new else question

                # Vérifié AVANT l'envoi : chaque appel renvoie tout l'historique, donc un appel qui
                # dépasserait le budget doit être évité, pas seulement constaté après coup.
                if session.prompt_tokens + estimate_tokens(payload) > SESSION_TOKEN_BUDGET:
                    end_session(thread_id)
                    expired_threads.discard(thread_id)  # on prévient tout de suite, pas besoin de le refaire
                    await message.reply("📦 Contexte trop long : relance /question pour continuer.")
                    return

                previous_tokens = session.prompt_tokens
                response = await session.chat.send_message(
                    payload,
                    config=make_config(FOLLOWUP_MAX_OUTPUT_TOKENS, system_instruction=FOLLOWUP_RULES),
                )
            # Le prompt réel contient tout l'historique : le comparer à l'estimation du seul message
            # n'aurait aucun sens. On affiche plutôt ce que ce tour a ajouté.
            usage = response.usage_metadata
            if usage and usage.prompt_token_count:
                print(f"Tokens du suivi : +{usage.prompt_token_count - previous_tokens} "
                      f"(total {usage.prompt_token_count} / budget {SESSION_TOKEN_BUDGET})")

            answer = parse_response(response)
            if not answer.ok:
                # Réponse vide : le tour n'est pas gardé dans l'historique, donc la mise à jour
                # sera renvoyée au prochain message (last_sync n'avance pas).
                await message.reply(empty_answer_message(answer))
                return

            # Succès seulement : la mise à jour est maintenant dans l'historique de Gemini
            session.last_sync = session.pending_sync
            session.sent_ids = session.pending_ids
            session.last_used = datetime.now(UTC)
            if usage and usage.prompt_token_count:
                session.prompt_tokens = usage.prompt_token_count  # sinon on garde l'ancienne valeur, pas 0

            if n_new:
                await message.channel.send(f"🔄 *{n_new} nouveaux tweets intégrés à l'analyse.*")
            await send_long(message.channel, answer.text)

            # Filet de sécurité : l'estimation d'avant l'appel a pu être trop basse
            if session.prompt_tokens > SESSION_TOKEN_BUDGET:
                end_session(thread_id)
                expired_threads.discard(thread_id)  # on vient de prévenir, pas besoin de le refaire
                await message.channel.send("📦 Contexte trop long : relance /question pour continuer.")
        except Exception as e:
            print(f"Erreur lors d'une question de suivi : {e}")
            await message.reply(gemini_error_message(e, "answering the follow-up question"))


bot.run(TOKEN)
