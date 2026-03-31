import discord
import os
from discord.ext import commands, tasks
from dotenv import load_dotenv
from db_funcs import addGroup, addKeyword, deleteGroup, deleteKeyword, updateKeyword, cleanup_old_tweets


load_dotenv()
TOKEN = os.getenv('DISCORD_BOT_TOKEN')

intents = discord.Intents.default()
intents.message_content = True # Required to read messages

bot = commands.Bot(command_prefix='!', intents=intents)
tree = bot.tree


@bot.event
async def on_ready():
    await tree.sync()
    print(f'{bot.user} has connected to Discord!')


@tasks.loop(minutes=60)
async def maintenance_loop(self):
    try:
        cleanup_old_tweets()
        print("Old tweets cleared")
    except Exception as e:
        print("Error while clearing old tweets",e)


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
async def edit_keyword(interaction: discord.Interaction, id:int):
    await interaction.response.defer(ephemeral=True)

    try:
        keyword_id = updateKeyword(id)
        await interaction.followup.send(f"Keyword with the id {keyword_id} updated !")
    except Exception as e:
        await interaction.followup.send(f"Error while editing this keyword : {e}")


bot.run(TOKEN)
