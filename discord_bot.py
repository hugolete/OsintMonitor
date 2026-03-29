import discord
import os
from discord.ext import commands
from dotenv import load_dotenv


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


@tree.command(name="hello", description="Says hello!")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message("Hello, world!")


bot.run(TOKEN)
