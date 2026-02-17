import discord
from discord import app_commands, ui, ButtonStyle
from discord.ext import commands
import datetime
import io
import json
import os
import asyncio

# --- KONFIGURACJA ---
TOKEN = "token bota"
STAFF_ROLE_ID = "rola staffu"
LOG_CHANNEL_ID = "rola stafu"
CATEGORY_ID = "Kategoria ticketa"
DATA_FILE = "tickets_data.json"

# --- ZARZĄDZANIE DANYMI JSON ---
def load_data():
    if not os.path.exists(DATA_FILE): return {"tickets": {}}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try: return json.load(f)
        except: return {"tickets": {}}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

# --- MODEL: FORMULARZ OTWARCIA ---


class TicketModal(ui.Modal, title="Otwieranie zgłoszenia"):
    temat = ui.TextInput(label="Temat sprawy", placeholder="Krótki tytuł...", min_length=3)
    opis = ui.TextInput(label="Opisz swój problem", style=discord.TextStyle.paragraph, min_length=3, placeholder="Opisz tutaj swój problem..., jest to nie obowiązkowe ale zachęcamy do podania opisu", required=False)
    
    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        category = guild.get_channel(CATEGORY_ID)
        staff_role = guild.get_role(STAFF_ROLE_ID)
        
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            staff_role: discord.PermissionOverwrite(view_channel=True, send_messages=True)
        }

        channel = await guild.create_text_channel(name=f"ticket-{interaction.user.name}", category=category, overwrites=overwrites)
        
        data = load_data()
        data["tickets"][str(channel.id)] = {"owner_id": interaction.user.id, "handler_id": None}
        save_data(data)
        
        embed = discord.Embed(title="🎫 Nowy Ticket", color=discord.Color.blue(), timestamp=datetime.datetime.now())
        embed.add_field(name="Autor", value=interaction.user.mention, inline=True)
        embed.add_field(name="Temat", value=self.temat.value, inline=True)
        opis_text = (self.opis.value or "").strip() or "Brak"
        embed.add_field(name="Opis", value=opis_text, inline=False)
        embed.set_footer(text=f"ID Ticketa = TC-{int(discord.utils.time_snowflake(datetime.datetime.now(datetime.timezone.utc)))}")
        
        await channel.send(embed=embed, view=TicketControls())
        await interaction.followup.send(f"✅ Otwarto ticket: {channel.mention}", ephemeral=True)

# --- VIEW: KONTROLKI KANAŁU ---
class TicketControls(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Przejmij", style=ButtonStyle.blurple, custom_id="ticket:claim", emoji="✋")
    async def claim(self, interaction: discord.Interaction, button: ui.Button):
        staff_role = interaction.guild.get_role(STAFF_ROLE_ID)
        if staff_role not in interaction.user.roles:
            return await interaction.response.send_message("❌ Tylko administracja!", ephemeral=True)
        
        await interaction.channel.set_permissions(staff_role, view_channel=True, send_messages=False)

        await interaction.channel.set_permissions(interaction.user, view_channel=True, send_messages=True)

        for child in self.children:
            if child.custom_id == "ticket:claim": child.disabled = True
            if child.custom_id == "ticket:unclaim": child.disabled = False
        
        await interaction.message.edit(view=self)
        await interaction.response.send_message(f"✅ Ticket przejęty przez {interaction.user.mention}. Inni administratorzy nie mogą teraz tu pisać.")

    @ui.button(label="Odprzyjmij", style=ButtonStyle.gray, custom_id="ticket:unclaim", emoji="🔄", disabled=True)
    async def unclaim(self, interaction: discord.Interaction, button: ui.Button):
        staff_role = interaction.guild.get_role(STAFF_ROLE_ID)
        if staff_role not in interaction.user.roles:
            return await interaction.response.send_message("❌ Tylko administracja!", ephemeral=True)

    
        await interaction.channel.set_permissions(staff_role, view_channel=True, send_messages=True)
      
        await interaction.channel.set_permissions(interaction.user, overwrite=None)

       
        for child in self.children:
            if child.custom_id == "ticket:claim": child.disabled = False
            if child.custom_id == "ticket:unclaim": child.disabled = True
        
        await interaction.message.edit(view=self)
        await interaction.response.send_message("🔓 Ticket został odprzyjęty. Każdy administrator może teraz pisać.")

    @ui.button(label="Poproś o zamknięcie", style=ButtonStyle.secondary, custom_id="ticket:req_close", emoji="❓")
    async def request_close(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.guild.get_role(STAFF_ROLE_ID) not in interaction.user.roles:
            return await interaction.response.send_message("❌ Tylko Staff!", ephemeral=True)

        data = load_data()
        ticket_data = data["tickets"].get(str(interaction.channel.id))
        owner_id = ticket_data["owner_id"] if ticket_data else None

        embed = discord.Embed(title="🤔 Czy sprawa rozwiązana?", description="Administracja pyta, czy można zamknąć ten ticket.", color=discord.Color.gold())
        await interaction.response.send_message(content=f"<@{owner_id}>" if owner_id else "", embed=embed, view=UserConfirmCloseView(owner_id))

    @ui.button(label="Zamknij (Staff)", style=ButtonStyle.red, custom_id="ticket:staff_close", emoji="🔒")
    async def close_now(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.guild.get_role(STAFF_ROLE_ID) not in interaction.user.roles:
            return await interaction.response.send_message("❌ Tylko administracja!", ephemeral=True)
        await interaction.response.send_message("🔒 Potwierdź usunięcie kanału:", view=StaffConfirmView(), ephemeral=True)

# --- RESZTA WIDOKÓW (BEZ ZMIAN W LOGICE) ---

class UserConfirmCloseView(ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=300)
        self.owner_id = owner_id

    @ui.button(label="Tak, sprawa rozwiązana", style=ButtonStyle.success, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Tylko autor ticketu!", ephemeral=True)
        await interaction.response.edit_message(content="✅ Użytkownik potwierdził rozwiązanie.", embed=None, view=None)
        await interaction.channel.send(embed=discord.Embed(title="Gotowe do zamknięcia", color=discord.Color.green()), view=StaffConfirmView())

class StaffConfirmView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Usuń kanał", style=ButtonStyle.danger, emoji="🗑️", custom_id="staff:confirm_delete")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.guild.get_role(STAFF_ROLE_ID) not in interaction.user.roles:
            return await interaction.response.send_message("❌ Brak uprawnień!", ephemeral=True)
        
        log_ch = interaction.guild.get_channel(LOG_CHANNEL_ID)
        messages = [f"[{m.created_at.strftime('%H:%M')}] {m.author}: {m.content}" async for m in interaction.channel.history(limit=1000, oldest_first=True)]
        if log_ch:
            file = discord.File(io.BytesIO("\n".join(messages).encode()), filename=f"log-{interaction.channel.name}.txt")
            await log_ch.send(f"🗑️ Ticket zamknięty przez {interaction.user}", file=file)
        
        await asyncio.sleep(2)
        await interaction.channel.delete()

class TicketPersistentView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Otwórz Ticket", style=ButtonStyle.green, custom_id="persistent:main_open", emoji="📩")
    async def open(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(TicketModal())

class TicketBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=discord.Intents.all())

    async def setup_hook(self):
        self.add_view(TicketPersistentView())
        self.add_view(TicketControls())
        self.add_view(StaffConfirmView())
        await self.tree.sync()

bot = TicketBot()

@bot.tree.command(name="panel")
@app_commands.checks.has_permissions(administrator=True)
async def panel(interaction: discord.Interaction):
    await interaction.channel.send("📩 Kliknij, aby otworzyć ticket!", view=TicketPersistentView())
    await interaction.response.send_message("✅ Wysłano.", ephemeral=True)

bot.run(TOKEN)
