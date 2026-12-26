import os, json, time, random, datetime as dt
import discord
from discord import app_commands
from discord.ext import commands, tasks
from anthropic import AsyncAnthropic

ai = AsyncAnthropic()  # ANTHROPIC_API_KEY
SISTEM = """Sen ChatGPT tarzı, her konuda yardımcı olan bir Discord yapay zekâ asistanısın.
Genel bilgi, ders, kod, çeviri, yazı ve sohbet dahil her konuda yardım et.
Kullanıcının dilinde, açık ve samimi cevap ver. Bilmediğin şeyi uydurma.
Ticket kanallarında destek görevlisi gibi davran.
Sunucu bilgileri: (buraya yaz)"""


async def ai_cevap(mesajlar):
    c = await ai.messages.create(model="claude-haiku-5-5", max_tokens=1500,
                                 system=SISTEM, messages=mesajlar)
    return "".join(b.text for b in c.content if b.type == "text") or "Buna cevap veremiyorum."


def parcala(metin):
    return [metin[n:n + 2000] for n in range(0, len(metin), 2000)]

VERI = os.path.join(os.getenv("DATA_DIR", "."), "veri.json")
try:
    with open(VERI, encoding="utf-8") as f:
        db = json.load(f)
except FileNotFoundError:
    db = {"xp": {}, "cekilis": {}}


def kaydet():
    with open(VERI, "w", encoding="utf-8") as f:
        json.dump(db, f)


intents = discord.Intents.default()
intents.message_content = True
intents.members = True
son_xp, son_ai = {}, {}
sessiz = discord.AllowedMentions.none()


# ---------- TICKET ----------
class TicketButonu(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎫 Ticket Aç", style=discord.ButtonStyle.primary, custom_id="ticket_ac")
    async def ac(self, i: discord.Interaction, _):
        await i.response.defer(ephemeral=True)
        ad = f"ticket-{i.user.id}"
        kanal = discord.utils.get(i.guild.text_channels, name=ad)
        if not kanal:
            gor = discord.PermissionOverwrite(view_channel=True, send_messages=True)
            kanal = await i.guild.create_text_channel(ad, overwrites={
                i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                i.user: gor, i.guild.me: gor})
            await kanal.send(f"Merhaba {i.user.mention}! 👋 Size nasıl yardımcı olabilirim?\n"
                             "(Kapatmak için /kapat)")
        await i.followup.send(f"Ticket kanalın: {kanal.mention}", ephemeral=True)


# ---------- ÇEKİLİŞ ----------
class CekilisButonu(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎉 Katıl", style=discord.ButtonStyle.success, custom_id="cekilis_katil")
    async def katil(self, i: discord.Interaction, _):
        c = db["cekilis"].get(str(i.message.id))
        if not c:
            return await i.response.send_message("Çekiliş bitmiş.", ephemeral=True)
        if i.user.id in c["katilan"]:
            return await i.response.send_message("Zaten katıldın.", ephemeral=True)
        c["katilan"].append(i.user.id)
        kaydet()
        await i.response.send_message("Katıldın, bol şans! 🍀", ephemeral=True)


class Bot(commands.Bot):
    async def setup_hook(self):
        self.add_view(TicketButonu())
        self.add_view(CekilisButonu())
        cekilis_kontrol.start()
        await self.tree.sync()


bot = Bot(command_prefix="!", intents=intents)
tree = bot.tree


@tasks.loop(seconds=10)
async def cekilis_kontrol():
    for mid, c in list(db["cekilis"].items()):
        if time.time() < c["bitis"]:
            continue
        kanal = bot.get_channel(c["kanal"])
        if kanal:
            secilen = random.sample(c["katilan"], min(c["kazanan"], len(c["katilan"])))
            sonuc = ", ".join(f"<@{u}>" for u in secilen) or "Katılan olmadı"
            try:
                await kanal.send(f"🎉 **{c['odul']}** çekilişi bitti! Kazanan: {sonuc}")
            except discord.HTTPException as e:
                print("Çekiliş hatası:", e)
        del db["cekilis"][mid]
        kaydet()


@cekilis_kontrol.before_loop
async def bekle():
    await bot.wait_until_ready()


@tree.command(description="Çekiliş başlat")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
async def cekilis(i: discord.Interaction, odul: str,
                  dakika: app_commands.Range[int, 1, 43200],
                  kazanan: app_commands.Range[int, 1, 20] = 1):
    bitis = int(time.time()) + dakika * 60
    await i.response.send_message(
        f"🎉 **ÇEKİLİŞ: {odul}**\nKazanan sayısı: {kazanan}\nBitiş: <t:{bitis}:R>",
        view=CekilisButonu(), allowed_mentions=sessiz)
    msg = await i.original_response()
    db["cekilis"][str(msg.id)] = {"kanal": i.channel_id, "odul": odul,
                                  "kazanan": kazanan, "bitis": bitis, "katilan": []}
    kaydet()


@tree.command(description="Ticket paneli kur")
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def ticketpanel(i: discord.Interaction):
    await i.channel.send("Destek için butona bas:", view=TicketButonu())
    await i.response.send_message("Panel kuruldu.", ephemeral=True)


@tree.command(description="Ticket'ı kapat")
@app_commands.guild_only()
async def kapat(i: discord.Interaction):
    ad = i.channel.name
    if ad.startswith("ticket-") and (ad == f"ticket-{i.user.id}" or i.user.guild_permissions.manage_channels):
        await i.response.send_message("Kapatılıyor...")
        await i.channel.delete()
    else:
        await i.response.send_message("Bunu burada yapamazsın.", ephemeral=True)


# ---------- MODERASYON ----------
def ustun_mu(i, uye):
    return i.user == i.guild.owner or i.user.top_role > uye.top_role


@tree.command(description="Üyeyi banla, at veya sustur")
@app_commands.guild_only()
@app_commands.default_permissions(ban_members=True)
@app_commands.choices(islem=[app_commands.Choice(name=n, value=n) for n in ("ban", "at", "sustur")])
async def ceza(i: discord.Interaction, uye: discord.Member, islem: str,
               sebep: str = "Belirtilmedi", dakika: app_commands.Range[int, 1, 40320] = 10):
    if not ustun_mu(i, uye):
        return await i.response.send_message("Bu üyeye işlem yapamazsın.", ephemeral=True)
    if islem == "ban":
        await uye.ban(reason=sebep)
    elif islem == "at":
        await uye.kick(reason=sebep)
    else:
        await uye.timeout(dt.timedelta(minutes=dakika), reason=sebep)
    await i.response.send_message(f"✅ {uye} → {islem} ({sebep})", allowed_mentions=sessiz)


@tree.command(description="Mesaj sil")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def sil(i: discord.Interaction, adet: app_commands.Range[int, 1, 100]):
    await i.response.defer(ephemeral=True)
    silinen = await i.channel.purge(limit=adet)
    await i.followup.send(f"{len(silinen)} mesaj silindi.", ephemeral=True)


# ---------- YAPAY ZEKÂ KOMUTU ----------
@tree.command(description="Yapay zekâya soru sor")
@app_commands.checks.cooldown(1, 5)
async def sor(i: discord.Interaction, soru: str):
    await i.response.defer()
    try:
        metin = await ai_cevap([{"role": "user", "content": soru}])
    except Exception as e:
        print("AI hatası:", e)
        metin = "Şu an cevap veremiyorum."
    for parca in parcala(metin):
        await i.followup.send(parca, allowed_mentions=sessiz)


# ---------- EĞLENCE VE BİLGİ ----------
@tree.command(description="Anket aç")
@app_commands.guild_only()
async def anket(i: discord.Interaction, soru: str, secenek1: str, secenek2: str):
    p = discord.Poll(question=soru, duration=dt.timedelta(hours=24))
    p.add_answer(text=secenek1)
    p.add_answer(text=secenek2)
    await i.response.send_message(poll=p)


@tree.command(description="Zar at")
async def zar(i: discord.Interaction):
    await i.response.send_message(f"🎲 {random.randint(1, 6)}")


@tree.command(description="Yazı tura")
async def yazitura(i: discord.Interaction):
    await i.response.send_message(random.choice(["🪙 Yazı", "🪙 Tura"]))


@tree.command(description="Seviyeni gör")
@app_commands.guild_only()
async def seviye(i: discord.Interaction):
    xp = db["xp"].get(f"{i.guild_id}-{i.user.id}", 0)
    await i.response.send_message(f"⭐ Seviye {xp // 100} ({xp} XP)")


@tree.command(description="Sunucu bilgisi")
@app_commands.guild_only()
async def sunucu(i: discord.Interaction):
    g = i.guild
    await i.response.send_message(f"**{g.name}**\nÜye: {g.member_count}\nKanal: {len(g.channels)}")


@tree.command(description="Komut listesi")
async def yardim(i: discord.Interaction):
    liste = "\n".join(f"/{c.name} - {c.description}" for c in tree.get_commands())
    await i.response.send_message(liste + "\nYapay zekâ için /sor yaz ya da beni etiketle.", ephemeral=True)


@tree.error
async def hata(i: discord.Interaction, e):
    print("Komut hatası:", e)
    gonder = i.followup.send if i.response.is_done() else i.response.send_message
    await gonder("İşlem yapılamadı. Biraz bekle ya da botun yetkilerini kontrol et.", ephemeral=True)


# ---------- HOŞ GELDİN, XP, YAPAY ZEKÂ ----------
@bot.event
async def on_member_join(uye):
    if uye.guild.system_channel:
        await uye.guild.system_channel.send(f"👋 Hoş geldin {uye.mention}!")


@bot.event
async def on_message(m):
    if m.author.bot or not m.guild:
        return
    anahtar = f"{m.guild.id}-{m.author.id}"
    simdi = time.time()
    if simdi - son_xp.get(anahtar, 0) > 60:
        son_xp[anahtar] = simdi
        db["xp"][anahtar] = db["xp"].get(anahtar, 0) + 10
        kaydet()

    ticket = getattr(m.channel, "name", "").startswith("ticket-")
    if not (ticket or bot.user in m.mentions) or simdi - son_ai.get(anahtar, 0) < 5:
        return
    son_ai[anahtar] = simdi  # spam ve fatura koruması

    gecmis = []
    async for x in m.channel.history(limit=12):
        if x.content:
            rol = "assistant" if x.author == bot.user else "user"
            gecmis.append({"role": rol, "content": x.clean_content})
    gecmis.reverse()
    while gecmis and gecmis[0]["role"] != "user":
        gecmis.pop(0)
    if not gecmis:
        return
    try:
        async with m.channel.typing():
            metin = await ai_cevap(gecmis)
        for parca in parcala(metin):
            await m.reply(parca, allowed_mentions=sessiz)
    except Exception as e:
        print("AI hatası:", e)
        await m.reply("Şu an cevap veremiyorum.")


bot.run(os.environ["DISCORD_TOKEN"])
