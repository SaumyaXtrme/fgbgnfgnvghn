import discord
from discord import app_commands
from discord.ext import commands
import aiohttp
import json
import os
from datetime import datetime

# ==========================================
# ROLE IDs
# ==========================================
GAMEMODE_ROLES = {
    "vanilla":    1515305095464485095,
    "nethpot":    1515305233083793458,
    "sword":      1515305390835761202,
    "uhc":        1515305492187189319,
    "smp":        1515305648508899469,
    "diapot":     1515305734940786760,
    "dia pot":    1515305734940786760,
    "mace":       1515305990982074438,
    "spear":      1515306094606684252,
    "spear mace": 1515306094606684252,
}

TESTER_ROLE_ID = 1515242627233091614   # Role ID you gave for testers

# Channel IDs for each gamemode queue — fill these in
QUEUE_CHANNELS = {
    "vanilla":  1515623967715623072,
    "nethpot":  1515624054135062568,
    "mace":     1515624256019628052,
    "spear":    1515624568558059580,
    "diapot":   1515624636220571688,
    "sword":    1515624908900667483,
    "smp":      1515624960767430766,
    "uhc":      1515625026710409327,
}

# ==========================================
# DATA STORAGE
# ==========================================
DATA_FILE    = "players.json"
QUEUE_FILE   = "queues.json"

def load_players():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {}

def save_players(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

def load_queues():
    if os.path.exists(QUEUE_FILE):
        with open(QUEUE_FILE, "r") as f:
            return json.load(f)
    return {}

def save_queues(data):
    with open(QUEUE_FILE, "w") as f:
        json.dump(data, f, indent=2)


# ==========================================
# BUILD QUEUE EMBED
# ==========================================
async def build_queue_embed(guild: discord.Guild, gamemode: str, is_open: bool):
    role_id    = GAMEMODE_ROLES.get(gamemode)
    role       = guild.get_role(role_id) if role_id else None
    tester_role = guild.get_role(TESTER_ROLE_ID)
    players    = load_players()

    # Members in queue (have the waitlist role)
    queue_members = role.members if role else []
    # Available testers
    testers = tester_role.members if tester_role else []

    color  = 0x2ecc71 if is_open else 0xe74c3c
    status = "🟢 Open" if is_open else "🔴 Closed"

    embed = discord.Embed(
        title=f"🎮 {gamemode.title()} Queue — {status}",
        color=color
    )

    # Queue list
    if queue_members:
        lines = []
        for i, m in enumerate(queue_members, 1):
            ign = players.get(str(m.id), {}).get("in_game_name", m.display_name)
            region = players.get(str(m.id), {}).get("region", "?")
            lines.append(f"`#{i}` **{ign}** ({m.mention}) — {region}")
        embed.add_field(
            name=f"📋 Queue ({len(queue_members)} players)",
            value="\n".join(lines[:20]),  # max 20 shown
            inline=False
        )
    else:
        embed.add_field(name="📋 Queue", value="*Nobody in queue yet.*", inline=False)

    # Testers list
    if testers:
        tester_lines = [f"✅ {t.mention}" for t in testers]
        embed.add_field(
            name=f"⚔️ Available Testers ({len(testers)})",
            value="\n".join(tester_lines),
            inline=False
        )
    else:
        embed.add_field(name="⚔️ Available Testers", value="*No testers online.*", inline=False)

    embed.set_footer(text=f"Last updated • {datetime.utcnow().strftime('%d %b %Y %H:%M')} UTC")
    return embed


# ==========================================
# QUEUE PANEL VIEW (Join / Leave — shown in channel)
# ==========================================
class QueueView(discord.ui.View):
    def __init__(self, gamemode: str):
        super().__init__(timeout=None)
        self.gamemode = gamemode

    @discord.ui.button(label="Join Queue", style=discord.ButtonStyle.success, emoji="✅", custom_id="queue_join")
    async def join_queue(self, interaction: discord.Interaction, button: discord.ui.Button):
        players = load_players()
        if str(interaction.user.id) not in players:
            await interaction.response.send_message(
                "❌ You must **Register Profile** in the main panel first!", ephemeral=True
            )
            return

        role_id = GAMEMODE_ROLES.get(self.gamemode)
        role    = interaction.guild.get_role(role_id)
        if not role:
            await interaction.response.send_message("❌ Queue role not found!", ephemeral=True)
            return

        if role in interaction.user.roles:
            await interaction.response.send_message(
                f"⚠️ You are already in the **{self.gamemode.title()}** queue!", ephemeral=True
            )
            return

        await interaction.user.add_roles(role, reason=f"Joined {self.gamemode} queue")

        # Refresh embed
        embed = await build_queue_embed(interaction.guild, self.gamemode, is_open=True)
        await interaction.message.edit(embed=embed, view=self)

        player_data = players[str(interaction.user.id)]
        await interaction.response.send_message(
            f"✅ You joined the **{self.gamemode.title()}** queue as **{player_data['in_game_name']}**!",
            ephemeral=True
        )

    @discord.ui.button(label="Leave Queue", style=discord.ButtonStyle.danger, emoji="🚪", custom_id="queue_leave")
    async def leave_queue(self, interaction: discord.Interaction, button: discord.ui.Button):
        role_id = GAMEMODE_ROLES.get(self.gamemode)
        role    = interaction.guild.get_role(role_id)

        if not role or role not in interaction.user.roles:
            await interaction.response.send_message(
                f"⚠️ You are not in the **{self.gamemode.title()}** queue!", ephemeral=True
            )
            return

        await interaction.user.remove_roles(role, reason=f"Left {self.gamemode} queue")

        embed = await build_queue_embed(interaction.guild, self.gamemode, is_open=True)
        await interaction.message.edit(embed=embed, view=self)

        await interaction.response.send_message(
            f"🚪 You left the **{self.gamemode.title()}** queue.", ephemeral=True
        )


# ==========================================
# ADMIN QUEUE CONTROL VIEW (Open / Close — shown only to admins via /queuepanel)
# ==========================================
class QueueControlView(discord.ui.View):
    def __init__(self, gamemode: str, channel_id: int):
        super().__init__(timeout=None)
        self.gamemode   = gamemode
        self.channel_id = channel_id

    @discord.ui.button(label="Open Queue", style=discord.ButtonStyle.success, emoji="🟢", custom_id="qc_open")
    async def open_queue(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("❌ You don't have permission to do this!", ephemeral=True)
            return

        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("❌ Queue channel not found! Set QUEUE_CHANNELS in bot.py", ephemeral=True)
            return

        # Post queue panel in the waitlist channel
        embed    = await build_queue_embed(interaction.guild, self.gamemode, is_open=True)
        view     = QueueView(self.gamemode)
        msg      = await channel.send(embed=embed, view=view)

        # Save message ID so we can delete it on close
        queues   = load_queues()
        queues[self.gamemode] = {"message_id": msg.id, "channel_id": channel.id, "is_open": True}
        save_queues(queues)

        await interaction.response.send_message(
            f"✅ **{self.gamemode.title()}** queue opened in {channel.mention}!", ephemeral=True
        )

    @discord.ui.button(label="Close Queue", style=discord.ButtonStyle.danger, emoji="🔴", custom_id="qc_close")
    async def close_queue(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("❌ You don't have permission to do this!", ephemeral=True)
            return

        queues = load_queues()
        qdata  = queues.get(self.gamemode)

        if not qdata:
            await interaction.response.send_message(
                f"⚠️ No open queue found for **{self.gamemode.title()}**.", ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(qdata["channel_id"])
        if channel:
            try:
                msg = await channel.fetch_message(qdata["message_id"])
                # Replace with closed embed, remove buttons
                closed_embed = await build_queue_embed(interaction.guild, self.gamemode, is_open=False)
                closed_embed.add_field(
                    name="🔒 Queue Closed",
                    value=f"Closed by {interaction.user.mention} at {datetime.utcnow().strftime('%H:%M UTC')}",
                    inline=False
                )
                await msg.edit(embed=closed_embed, view=None)
            except discord.NotFound:
                pass

        # Remove all waitlist roles
        role_id = GAMEMODE_ROLES.get(self.gamemode)
        role    = interaction.guild.get_role(role_id)
        if role:
            for member in role.members:
                try:
                    await member.remove_roles(role, reason="Queue closed")
                except:
                    pass

        # Clear queue data
        queues.pop(self.gamemode, None)
        save_queues(queues)

        await interaction.response.send_message(
            f"🔴 **{self.gamemode.title()}** queue closed and all roles removed.", ephemeral=True
        )


# ==========================================
# REGISTRATION MODAL
# ==========================================
class RegisterModal(discord.ui.Modal, title="🎮 Player Registration"):
    in_game_name = discord.ui.TextInput(
        label="In-Game Name",
        placeholder="Enter your in-game username...",
        required=True,
        max_length=32,
        style=discord.TextStyle.short
    )

    def __init__(self, region: str, account_type: str):
        super().__init__()
        self.region_value = region
        self.account_type_value = account_type

    async def on_submit(self, interaction: discord.Interaction):
        players = load_players()
        players[str(interaction.user.id)] = {
            "discord_name":  str(interaction.user),
            "in_game_name":  self.in_game_name.value,
            "region":        self.region_value,
            "account_type":  self.account_type_value,
            "registered_at": discord.utils.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        }
        save_players(players)

        embed = discord.Embed(title="✅ Successfully Registered!", color=0x2ecc71,
            description=f"Welcome, **{self.in_game_name.value}**! Your profile has been saved.")
        embed.add_field(name="🎮 In-Game Name", value=self.in_game_name.value, inline=True)
        embed.add_field(name="🌍 Region",       value=self.region_value,        inline=True)
        embed.add_field(name="💳 Account Type", value=self.account_type_value,  inline=True)
        embed.set_footer(text=f"Registered as {interaction.user}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


# ==========================================
# REGISTRATION VIEW
# ==========================================
class RegisterView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)
        self.region_value = None
        self.account_type_value = None

    @discord.ui.select(placeholder="🌍 Select your Region...", options=[
        discord.SelectOption(label="AS/AU", emoji="🌏", value="AS/AU"),
        discord.SelectOption(label="EU",    emoji="🌍", value="EU"),
        discord.SelectOption(label="US",    emoji="🌎", value="US"),
        discord.SelectOption(label="Other", emoji="🗺️",  value="Other"),
    ])
    async def region_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.region_value = select.values[0]
        await interaction.response.defer()

    @discord.ui.select(placeholder="💳 Select Account Type...", options=[
        discord.SelectOption(label="Premium", emoji="👑", value="Premium"),
        discord.SelectOption(label="Cracked", emoji="🔓", value="Cracked"),
    ])
    async def account_type_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.account_type_value = select.values[0]
        await interaction.response.defer()

    @discord.ui.button(label="Submit Registration", style=discord.ButtonStyle.success, emoji="✅", row=2)
    async def submit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.region_value:
            await interaction.response.send_message("❌ Please select your **Region** first!", ephemeral=True)
            return
        if not self.account_type_value:
            await interaction.response.send_message("❌ Please select your **Account Type** first!", ephemeral=True)
            return
        await interaction.response.send_modal(RegisterModal(self.region_value, self.account_type_value))


# ==========================================
# REGISTER BUTTON
# ==========================================
class RegisterButton(discord.ui.Button):
    def __init__(self, style=discord.ButtonStyle.secondary, emoji_obj=None, row=0):
        super().__init__(label="Register Profile", style=style,
            emoji=emoji_obj if emoji_obj else "📝",
            custom_id="persistent_register_button", row=row)

    async def callback(self, interaction: discord.Interaction):
        players = load_players()
        if str(interaction.user.id) in players:
            existing = players[str(interaction.user.id)]
            embed = discord.Embed(title="⚠️ Already Registered", color=0xf39c12,
                description=f"You are registered as **{existing['in_game_name']}**.\nWant to update?")
            view = discord.ui.View(timeout=60)
            btn  = discord.ui.Button(label="Update Profile", style=discord.ButtonStyle.primary, emoji="🔄")
            async def update_cb(inter):
                await inter.response.send_message(
                    embed=discord.Embed(title="📝 Update Profile", color=0x3498db),
                    view=RegisterView(), ephemeral=True)
            btn.callback = update_cb
            view.add_item(btn)
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
            return
        embed = discord.Embed(title="📝 Player Registration", color=0x3498db,
            description="Fill in your details below.\n\n> ⚠️ All fields are required.")
        await interaction.response.send_message(embed=embed, view=RegisterView(), ephemeral=True)


# ==========================================
# GAMEMODE BUTTON
# ==========================================
class GamemodeButton(discord.ui.Button):
    def __init__(self, label, style, emoji_obj, custom_id, row):
        super().__init__(label=label, style=style, emoji=emoji_obj, custom_id=custom_id, row=row)

    async def callback(self, interaction: discord.Interaction):
        players = load_players()
        if str(interaction.user.id) not in players:
            await interaction.response.send_message(
                "❌ You need to **Register Profile** first!", ephemeral=True)
            return

        key     = self.label.lower().strip()
        role_id = GAMEMODE_ROLES.get(key)
        if not role_id:
            await interaction.response.send_message(
                f"⚠️ No waitlist role configured for **{self.label}**.", ephemeral=True)
            return

        role   = interaction.guild.get_role(role_id)
        member = interaction.user

        if role in member.roles:
            await member.remove_roles(role, reason=f"Left {self.label} waitlist")
            embed = discord.Embed(title="🚪 Left Waitlist", color=0xe74c3c,
                description=f"You left the **{self.label}** waitlist.")
            embed.set_footer(text="Click again to re-join")
        else:
            await member.add_roles(role, reason=f"Joined {self.label} waitlist")
            p = players[str(interaction.user.id)]
            embed = discord.Embed(title=f"✅ Joined {self.label} Waitlist!", color=0x2ecc71,
                description=f"A staff member will test you shortly!")
            embed.add_field(name="🎮 IGN",     value=p["in_game_name"], inline=True)
            embed.add_field(name="🌍 Region",  value=p["region"],       inline=True)
            embed.add_field(name="💳 Account", value=p["account_type"], inline=True)
            embed.set_footer(text="Click again to leave the waitlist")

        # Refresh open queue panel if exists
        queues = load_queues()
        qdata  = queues.get(key)
        if qdata:
            try:
                ch  = interaction.guild.get_channel(qdata["channel_id"])
                msg = await ch.fetch_message(qdata["message_id"])
                refreshed = await build_queue_embed(interaction.guild, key, is_open=True)
                await msg.edit(embed=refreshed)
            except:
                pass

        await interaction.response.send_message(embed=embed, ephemeral=True)


# ==========================================
# DYNAMIC PANEL VIEW
# ==========================================
class DynamicPanelView(discord.ui.View):
    def __init__(self, buttons_data):
        super().__init__(timeout=None)
        style_map    = {"blue": discord.ButtonStyle.primary, "grey": discord.ButtonStyle.secondary,
                        "green": discord.ButtonStyle.success, "red": discord.ButtonStyle.danger}
        current_row  = 0
        button_count = 0

        for btn in buttons_data:
            if button_count >= 5:
                current_row += 1
                button_count = 0
                if current_row > 4:
                    break

            style     = style_map.get(btn.get("color", "grey").lower(), discord.ButtonStyle.secondary)
            name      = btn["name"]
            emoji_obj = btn.get("emoji_object")

            if name.lower() in ("register", "register profile"):
                button = RegisterButton(style=style, emoji_obj=emoji_obj, row=current_row)
            else:
                safe_id = f"gm_{name.lower().replace(' ','_')[:55]}_{current_row}_{button_count}"
                button  = GamemodeButton(label=name, style=style, emoji_obj=emoji_obj,
                                         custom_id=safe_id, row=current_row)
            self.add_item(button)
            button_count += 1


# ==========================================
# BOT SETUP
# ==========================================
class MyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        await self.tree.sync()
        print("✅ Slash commands synced!")

bot = MyBot()

@bot.event
async def on_ready():
    print(f"⚡ {bot.user.name} is ready!")


# ==========================================
# EMOJI HELPER
# ==========================================
async def resolve_emoji(session, guild, name, url):
    if not url or not url.startswith("http"):
        return None
    try:
        async with session.get(url) as resp:
            if resp.status == 200:
                data = await resp.read()
                ename = f"xb_{''.join(c for c in name if c.isalnum())[:28]}"
                return await guild.create_custom_emoji(name=ename, image=data)
    except Exception as e:
        print(f"[emoji] Failed '{name}': {e}")
    return None

DIAPOT_URL = "https://cdn.discordapp.com/attachments/1515237473037582396/1516664434083496087/Netherite_Sword_JE2_BE2.png?ex=6a337753&is=6a3225d3&hm=322fb9f828ce6b4f67154061811b4e5359424537731b46b394d685c3b7f01a22&"
SMP_URL    = "https://upload.wikimedia.org/wikipedia/commons/thumb/4/4e/Minecraft_grass.png/240px-Minecraft_grass.png"

async def parse_buttons(raw_str, guild, default_color):
    parsed = []
    async with aiohttp.ClientSession() as session:
        for item in raw_str.split(","):
            item = item.strip()
            if not item:
                continue
            if "|" in item:
                name, url = item.split("|", 1)
                name, url = name.strip(), url.strip()
            else:
                name, url = item.strip(), ""
            if not url:
                if name.lower() == "diapot":
                    url = DIAPOT_URL
                elif name.lower() == "smp":
                    url = SMP_URL
            emoji_obj = await resolve_emoji(session, guild, name, url) if url else None
            parsed.append({"name": name, "color": default_color, "emoji_object": emoji_obj})
    return parsed


# ==========================================
# /xbutton
# ==========================================
@bot.tree.command(name="xbutton", description="Create a custom panel with buttons.")
@app_commands.describe(title="Embed heading", description="Embed description",
    color="Button color", buttons_list="Name|URL, Name2|URL2 ...")
@app_commands.choices(color=[
    app_commands.Choice(name="Blue",  value="blue"),
    app_commands.Choice(name="Grey",  value="grey"),
    app_commands.Choice(name="Green", value="green"),
    app_commands.Choice(name="Red",   value="red"),
])
async def xbutton(interaction: discord.Interaction, title: str, description: str,
                  color: app_commands.Choice[str], buttons_list: str):
    await interaction.response.defer()
    parsed = await parse_buttons(buttons_list, interaction.guild, color.value)
    embed  = discord.Embed(title=title, description=description, color=0x2ecc71)
    await interaction.followup.send(embed=embed, view=DynamicPanelView(parsed))


# ==========================================
# /xpanel
# ==========================================
@bot.tree.command(name="xpanel", description="Build a full panel quickly.")
@app_commands.describe(title="Panel title", description="Panel description",
    embed_color="Embed border color", button_color="Buttons color",
    buttons="Name|URL, Name2 ...", thumbnail="Optional thumbnail URL")
@app_commands.choices(
    embed_color=[
        app_commands.Choice(name="Blue",   value="2D7DD2"),
        app_commands.Choice(name="Green",  value="2ecc71"),
        app_commands.Choice(name="Red",    value="e74c3c"),
        app_commands.Choice(name="Gold",   value="f1c40f"),
        app_commands.Choice(name="Purple", value="9b59b6"),
        app_commands.Choice(name="Dark",   value="2C2F33"),
    ],
    button_color=[
        app_commands.Choice(name="Blue",  value="blue"),
        app_commands.Choice(name="Grey",  value="grey"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Red",   value="red"),
    ]
)
async def xpanel(interaction: discord.Interaction, title: str, description: str,
                 embed_color: app_commands.Choice[str], button_color: app_commands.Choice[str],
                 buttons: str, thumbnail: str = None):
    await interaction.response.defer()
    parsed    = await parse_buttons(buttons, interaction.guild, button_color.value)
    color_int = int(embed_color.value, 16)
    embed     = discord.Embed(title=title, description=description, color=color_int)
    embed.set_footer(text=f"Panel created by {interaction.user.display_name}")
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    await interaction.followup.send(embed=embed, view=DynamicPanelView(parsed))


# ==========================================
# /queuepanel — Admin only: post Open/Close controls
# ==========================================
@bot.tree.command(name="queuepanel", description="Post the queue control panel (admin only).")
@app_commands.describe(gamemode="Which gamemode queue to control")
@app_commands.choices(gamemode=[
    app_commands.Choice(name="Vanilla", value="vanilla"),
    app_commands.Choice(name="NethPot", value="nethpot"),
    app_commands.Choice(name="DiaPot",  value="diapot"),
    app_commands.Choice(name="Sword",   value="sword"),
    app_commands.Choice(name="SMP",     value="smp"),
    app_commands.Choice(name="UHC",     value="uhc"),
    app_commands.Choice(name="Mace",    value="mace"),
    app_commands.Choice(name="Spear",   value="spear"),
])
async def queuepanel(interaction: discord.Interaction, gamemode: app_commands.Choice[str]):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("❌ You need **Manage Roles** permission!", ephemeral=True)
        return

    channel_id = QUEUE_CHANNELS.get(gamemode.value, 0)

    embed = discord.Embed(
        title=f"⚙️ {gamemode.name} Queue Control",
        description=(
            f"Use the buttons below to open or close the **{gamemode.name}** queue.\n\n"
            f"**Open Queue** → Posts a live queue panel in <#{channel_id}> with Join/Leave buttons.\n"
            f"**Close Queue** → Removes the panel, clears all roles, ends the session."
        ),
        color=0x9b59b6
    )
    embed.set_footer(text=f"Admin panel • {interaction.user.display_name}")

    view = QueueControlView(gamemode=gamemode.value, channel_id=channel_id)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


# ==========================================
# /player
# ==========================================
@bot.tree.command(name="player", description="Look up a registered player.")
@app_commands.describe(member="Discord user to look up")
async def player(interaction: discord.Interaction, member: discord.Member):
    players = load_players()
    if str(member.id) not in players:
        await interaction.response.send_message(embed=discord.Embed(
            title="❌ Player Not Found",
            description=f"{member.mention} has not registered yet.",
            color=0xe74c3c), ephemeral=True)
        return
    data  = players[str(member.id)]
    embed = discord.Embed(title=f"🎮 {data['in_game_name']}'s Profile", color=0x3498db)
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="👤 Discord",       value=member.mention,        inline=True)
    embed.add_field(name="🎮 In-Game Name",  value=data["in_game_name"],  inline=True)
    embed.add_field(name="🌍 Region",        value=data["region"],        inline=True)
    embed.add_field(name="💳 Account Type",  value=data["account_type"],  inline=True)
    embed.add_field(name="📅 Registered On", value=data["registered_at"], inline=True)
    embed.set_footer(text=f"Requested by {interaction.user.display_name}")
    await interaction.response.send_message(embed=embed)


# ==========================================
# /playerlist
# ==========================================
@bot.tree.command(name="playerlist", description="Show all registered players.")
async def playerlist(interaction: discord.Interaction):
    players = load_players()
    if not players:
        await interaction.response.send_message("❌ No players registered yet.", ephemeral=True)
        return
    embed = discord.Embed(title=f"📋 Registered Players ({len(players)} total)", color=0x9b59b6)
    chunk = ""
    for uid, data in players.items():
        line = f"**{data['in_game_name']}** — <@{uid}> | {data['region']} | {data['account_type']}\n"
        if len(chunk) + len(line) > 1000:
            embed.add_field(name="\u200b", value=chunk, inline=False)
            chunk = ""
        chunk += line
    if chunk:
        embed.add_field(name="\u200b", value=chunk, inline=False)
    await interaction.response.send_message(embed=embed)


# ==========================================
# /waitlist
# ==========================================
@bot.tree.command(name="waitlist", description="Show everyone in a gamemode waitlist.")
@app_commands.describe(gamemode="Which gamemode to check")
@app_commands.choices(gamemode=[
    app_commands.Choice(name="Vanilla", value="vanilla"),
    app_commands.Choice(name="NethPot", value="nethpot"),
    app_commands.Choice(name="DiaPot",  value="diapot"),
    app_commands.Choice(name="Sword",   value="sword"),
    app_commands.Choice(name="SMP",     value="smp"),
    app_commands.Choice(name="UHC",     value="uhc"),
    app_commands.Choice(name="Mace",    value="mace"),
    app_commands.Choice(name="Spear",   value="spear"),
])
async def waitlist(interaction: discord.Interaction, gamemode: app_commands.Choice[str]):
    role_id = GAMEMODE_ROLES.get(gamemode.value)
    role    = interaction.guild.get_role(role_id) if role_id else None
    if not role:
        await interaction.response.send_message("❌ Role not found!", ephemeral=True)
        return
    players = load_players()
    members = role.members
    embed   = discord.Embed(title=f"📋 {gamemode.name} Waitlist ({len(members)})", color=0x3498db)
    if not members:
        embed.description = "*Nobody in the waitlist right now.*"
    else:
        chunk = ""
        for i, m in enumerate(members, 1):
            ign    = players.get(str(m.id), {}).get("in_game_name", m.display_name)
            region = players.get(str(m.id), {}).get("region", "?")
            line   = f"`#{i}` **{ign}** ({m.mention}) — {region}\n"
            if len(chunk) + len(line) > 1000:
                embed.add_field(name="\u200b", value=chunk, inline=False)
                chunk = ""
            chunk += line
        if chunk:
            embed.add_field(name="\u200b", value=chunk, inline=False)
    await interaction.response.send_message(embed=embed)


bot.run("MTUwMDExMzg0ODg3MzUyMTI1Mw.Gugmri.wpz6zEmjTturomitxvtN_nZ60J3YgML6uwK2pM")
