import os, io, re, ast, asyncio, inspect, json, time, random, operator, datetime as dt
from collections import defaultdict, deque
import discord
from discord import app_commands
from discord.ext import commands, tasks
from anthropic import AsyncAnthropic

ai = AsyncAnthropic()  # ANTHROPIC_API_KEY yoksa sadece yapay zekâ çalışmaz
SISTEM = """Sen her konuda yardımcı olan bir Discord asistanısın. Kullanıcının dilinde,
kısa ve samimi cevap ver. Bilmediğini uydurma. Sunucu bilgileri: (buraya yaz)"""
KUFURLER = ("amk aq mk sik siktir sikecem sikeyim sikik sikimsonik göt götveren götlek pezevenk piç oç "
            "oruspu yarrak yarak yarrağım hassiktir ebeni ebenin kahpe kaltak ibne puşt yavşak gavat orospu amcık "
            "şerefsiz haysiyetsiz namussuz").split()
KUFUR_CUMLE = ["a.q", "amına koy", "amına kod", "anasını sik", "sik kafalı", "bok kafalı", "bok ye"]


def sade(t):
    return t.replace("İ", "i").replace("I", "ı").lower()


BASLADI = time.time()
sessiz = discord.AllowedMentions.none()

VERI = os.path.join(os.getenv("DATA_DIR", "."), "veri.json")
try:
    with open(VERI, encoding="utf-8") as f:
        db = json.load(f)
except FileNotFoundError:
    db = {}
for k in ("xp", "cekilis", "ayar", "uyari", "afk", "hatirlat", "para", "gunluk", "gecici", "not", "kazanim"):
    db.setdefault(k, [] if k in ("hatirlat", "gecici") else {})


def kaydet():
    with open(VERI + ".tmp", "w", encoding="utf-8") as f:
        json.dump(db, f)
    os.replace(VERI + ".tmp", VERI)


def ayar(gid):
    return db["ayar"].setdefault(str(gid), {})


def kanal_al(guild, anahtar):
    return guild.get_channel(ayar(guild.id).get(anahtar, 0))


async def logla(guild, metin, dosya=None):
    k = kanal_al(guild, "log")
    if k:
        try:
            await k.send(metin[:2000], file=dosya, allowed_mentions=sessiz)
        except discord.HTTPException as e:
            print("Log hatası:", e)


MAVI, YESIL, KIRMIZI, ALTIN, MOR = 0x3498DB, 0x2ECC71, 0xE74C3C, 0xF1C40F, 0x9B59B6


def kart(metin="", baslik=None, renk=MAVI, resim=None):
    e = discord.Embed(title=baslik, description=metin[:4096], color=renk,
                      timestamp=discord.utils.utcnow())
    e.set_footer(text="✨ VAVILLANW ✨")
    if resim:
        e.set_thumbnail(url=resim)
    return e


async def cevapla(i, metin, gizli=True, baslik=None, renk=MAVI, resim=None):
    await i.response.send_message(embed=kart(metin, baslik, renk, resim), ephemeral=gizli,
                                  allowed_mentions=sessiz)


def ustun_mu(i, uye):
    return uye != i.guild.owner and (i.user == i.guild.owner or i.user.top_role > uye.top_role)


def guvenli_rol(rol):
    p = rol.permissions
    tehlikeli = (p.administrator or p.manage_guild or p.manage_roles or p.manage_channels
                 or p.ban_members or p.kick_members or p.manage_messages or p.moderate_members
                 or p.manage_webhooks or p.mention_everyone)
    return not tehlikeli and rol.is_assignable()


# ================= TICKET =================
def ticket_mi(kanal):
    return getattr(kanal, "name", "").startswith("ticket-")


async def ticket_kapat(i):
    kanal = i.channel
    yetkili = i.user.guild_permissions.manage_channels
    if not ticket_mi(kanal) or not (yetkili or kanal.name == f"ticket-{i.user.id}"):
        return await cevapla(i, "Bunu burada yapamazsın.")
    await i.response.send_message("Kapatılıyor...")
    satirlar = [f"[{m.created_at:%d.%m %H:%M}] {m.author}: {m.clean_content}"
                async for m in kanal.history(limit=500, oldest_first=True)]
    dosya = discord.File(io.BytesIO("\n".join(satirlar).encode()), f"{kanal.name}.txt")
    await logla(i.guild, f"🎫 {kanal.name} kapatıldı ({i.user})", dosya)
    await kanal.delete()


class TicketIci(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Devral", emoji="👤", custom_id="ticket_devral")
    async def devral(self, i: discord.Interaction, _):
        if not i.user.guild_permissions.manage_channels:
            return await cevapla(i, "Sadece yetkililer devralabilir.")
        await i.response.send_message(f"👤 Ticket {i.user.mention} tarafından devralındı.")
        await i.channel.edit(topic="devralindi")

    @discord.ui.button(label="Kapat", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="ticket_kapat")
    async def kapat_btn(self, i: discord.Interaction, _):
        await ticket_kapat(i)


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
            izin = {i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    i.user: gor, i.guild.me: gor}
            yetkili = i.guild.get_role(ayar(i.guild.id).get("yetkili", 0))
            if yetkili:
                izin[yetkili] = gor
            kanal = await i.guild.create_text_channel(ad, overwrites=izin, category=i.channel.category)
            await kanal.send(i.user.mention, view=TicketIci(), embed=kart(
                "Merhaba! 👋 Size nasıl yardımcı olabilirim?", "🎫 Destek Talebi", MOR,
                i.user.display_avatar.url))
            await logla(i.guild, f"🎫 {i.user} ticket açtı")
        await i.followup.send(f"Ticket kanalın: {kanal.mention}", ephemeral=True)


# ================= BUTONLA ROL =================
class RolButonu(discord.ui.DynamicItem[discord.ui.Button], template=r"rol:(?P<id>\d+)"):
    def __init__(self, rid, etiket="Rol"):
        super().__init__(discord.ui.Button(label=etiket, custom_id=f"rol:{rid}",
                                           style=discord.ButtonStyle.secondary))
        self.rid = rid

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]), item.label)

    async def callback(self, i: discord.Interaction):
        rol = i.guild.get_role(self.rid)
        if not rol or not guvenli_rol(rol):
            return await cevapla(i, "Bu rol verilemiyor.")
        if rol in i.user.roles:
            await i.user.remove_roles(rol)
            return await cevapla(i, f"{rol.name} rolü kaldırıldı.")
        await i.user.add_roles(rol)
        await cevapla(i, f"{rol.name} rolü verildi.")


# ================= ÇEKİLİŞ =================
def cekilis_karti(c):
    e = kart(f"## 🎁 {c['odul']}\nKatılmak için **🎉 Katıl** butonuna bas!", "🎊 ÇEKİLİŞ 🎊", ALTIN)
    e.add_field(name="⏰ Bitiş", value=f"<t:{c['bitis']}:R>")
    e.add_field(name="🏆 Kazanan", value=str(c["kazanan"]))
    e.add_field(name="👥 Katılımcı", value=str(len(c["katilan"])))
    if c.get("rol"):
        e.add_field(name="🔒 Şart", value=f"<@&{c['rol']}>")
    return e


class CekilisButonu(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎉 Katıl", style=discord.ButtonStyle.success, custom_id="cekilis_katil")
    async def katil(self, i: discord.Interaction, _):
        c = db["cekilis"].get(str(i.message.id))
        if not c or c.get("bitti"):
            return await cevapla(i, "Çekiliş bitmiş.")
        if c.get("rol") and not i.user.get_role(c["rol"]):
            return await cevapla(i, f"Katılmak için <@&{c['rol']}> rolü gerekli.")
        if i.user.id in c["katilan"]:
            return await cevapla(i, "Zaten katıldın.")
        c["katilan"].append(i.user.id)
        kaydet()
        await i.response.edit_message(embed=cekilis_karti(c))
        await i.followup.send("Katıldın, bol şans! 🍀", ephemeral=True)


async def cekilis_bitir(c):
    c["bitti"] = True
    kaydet()
    try:
        kanal = bot.get_channel(c["kanal"]) or await bot.fetch_channel(c["kanal"])
        secilen = random.sample(c["katilan"], min(c["kazanan"], len(c["katilan"])))
        sonuc = ", ".join(f"<@{u}>" for u in secilen) or "Katılan olmadı 😢"
        for u in secilen:
            a = f"{c.get('guild')}-{u}"
            db["kazanim"][a] = db["kazanim"].get(a, 0) + 1
        kaydet()
        metin = (f"## 🎁 {c['odul']}\n🏆 **Kazanan:** {sonuc}\n👥 Katılımcı: {len(c['katilan'])}")
        yazi = f"🎊 Tebrikler {sonuc}! **{c['odul']}** kazandın!" if secilen else None
        await kanal.send(yazi, embed=kart(metin, "🎉 ÇEKİLİŞ SONUÇLANDI 🎉", YESIL))
        if c.get("mesaj"):
            await kanal.get_partial_message(c["mesaj"]).edit(
                embed=kart(metin, "🔒 ÇEKİLİŞ BİTTİ", KIRMIZI), view=None)
    except Exception as e:
        print("Çekiliş hatası:", repr(e))


@tasks.loop(seconds=2)
async def zamanlayici():
    for g in list(db["gecici"]):
        if time.time() < g["zaman"]:
            continue
        db["gecici"].remove(g)
        kaydet()
        try:
            sunucu_ = bot.get_guild(g["guild"])
            u, rol = sunucu_.get_member(g["kisi"]), sunucu_.get_role(g["rol"])
            if u and rol:
                await u.remove_roles(rol)
        except Exception as e:
            print("Geçici rol hatası:", repr(e))
    for c in list(db["cekilis"].values()):
        if not c.get("bitti") and time.time() >= c["bitis"]:
            await cekilis_bitir(c)
    for h in list(db["hatirlat"]):
        if time.time() < h["zaman"]:
            continue
        db["hatirlat"].remove(h)
        kaydet()
        kanal = bot.get_channel(h["kanal"])
        if kanal:
            try:
                await kanal.send(f"⏰ <@{h['kisi']}> hatırlatma: {h['not']}",
                                 allowed_mentions=discord.AllowedMentions(everyone=False, roles=False))
            except discord.HTTPException as e:
                print("Hatırlatma hatası:", e)


# ================= BOT =================
class Bot(commands.Bot):
    async def setup_hook(self):
        for v in (TicketButonu(), TicketIci(), CekilisButonu()):
            self.add_view(v)
        self.add_dynamic_items(RolButonu)
        zamanlayici.before_loop(self.wait_until_ready)
        zamanlayici.start()
        await self.tree.sync()


intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = Bot(command_prefix="!", intents=intents)
tree = bot.tree


def komut(ad, aciklama, izin=None, grup=None):
    def sar(f):
        if izin:
            f = app_commands.default_permissions(**{izin: True})(f)
            f = app_commands.checks.has_permissions(**{izin: True})(f)
        tr = {"uye": "üye", "odul": "ödül", "dakika": "dakika", "kazanan": "kazanan_sayısı", "sure": "süre",
              "rol_sarti": "şart_rolü", "mesaj_id": "mesaj_id", "secenek1": "seçenek1",
              "secenek2": "seçenek2", "secenek3": "seçenek3", "baslik": "başlık",
              "kullanici_id": "kullanıcı_id", "yazi": "yazı", "not_": "not", "islem_": "işlem"}
        adlar = {p: tr[p] for p in inspect.signature(f).parameters if p in tr}
        if adlar:
            f = app_commands.rename(**adlar)(f)
        f = app_commands.guild_only()(f)
        return (grup or tree).command(name=ad, description=aciklama)(f)
    return sar


# ---------- AYARLAR ----------
ayarlar = app_commands.Group(name="ayar", description="Sunucu ayarları", guild_only=True,
                             default_permissions=discord.Permissions(administrator=True))
tree.add_command(ayarlar)


async def yonetici(i):
    if i.user.guild_permissions.administrator:
        return True
    await cevapla(i, "Bunun için yönetici olmalısın.")
    return False


async def ayarla(i, anahtar, deger):
    if not await yonetici(i):
        return
    ayar(i.guild_id)[anahtar] = deger
    kaydet()
    await cevapla(i, "✅ Ayar kaydedildi.")


@ayarlar.command(name="log", description="Log kanalı")
async def ayar_log(i: discord.Interaction, kanal: discord.TextChannel):
    await ayarla(i, "log", kanal.id)


@ayarlar.command(name="hoşgeldin", description="Hoş geldin / ayrılma kanalı")
async def ayar_hg(i: discord.Interaction, kanal: discord.TextChannel):
    await ayarla(i, "hosgeldin", kanal.id)


@ayarlar.command(name="otorol", description="Yeni gelene verilecek rol")
async def ayar_rol(i: discord.Interaction, rol: discord.Role):
    if not guvenli_rol(rol):
        return await cevapla(i, "Bu rol yetkili ya da botun rolünden yüksek.")
    await ayarla(i, "otorol", rol.id)


@ayarlar.command(name="yetkili", description="Ticket yetkili rolü")
async def ayar_yetkili(i: discord.Interaction, rol: discord.Role):
    await ayarla(i, "yetkili", rol.id)


@ayarlar.command(name="automod", description="Link, küfür, spam korumasını aç/kapat")
async def ayar_automod(i: discord.Interaction, acik: bool):
    await ayarla(i, "automod", acik)


@ayarlar.command(name="özelses", description="Girince kişiye özel ses odası açan kanal")
async def ayar_ses(i: discord.Interaction, kanal: discord.VoiceChannel):
    await ayarla(i, "ozelses", kanal.id)


@ayarlar.command(name="küfür-ekle", description="Filtreye kelime ekle")
async def kufur_ekle(i: discord.Interaction, kelime: str):
    if not await yonetici(i):
        return
    liste = ayar(i.guild_id).setdefault("kufur", [])
    if sade(kelime) not in liste:
        liste.append(sade(kelime.strip()))
        kaydet()
    await cevapla(i, "✅ Kelime eklendi.")


@ayarlar.command(name="küfür-sil", description="Eklediğin kelimeyi filtreden çıkar")
async def kufur_sil(i: discord.Interaction, kelime: str):
    if not await yonetici(i):
        return
    liste = ayar(i.guild_id).get("kufur", [])
    if sade(kelime) in liste:
        liste.remove(sade(kelime))
        kaydet()
        return await cevapla(i, "✅ Kelime çıkarıldı.")
    await cevapla(i, "Bu kelime eklediklerin arasında yok.")


# ---------- MODERASYON ----------
async def islem(i, uye, is_, yazi, sebep):
    if not ustun_mu(i, uye):
        return await cevapla(i, "Bu üyeye işlem yapamazsın.")
    await is_()
    await cevapla(i, f"**{uye}** {yazi}\n📝 Sebep: {sebep}", False, "🛡️ Moderasyon", KIRMIZI,
                  uye.display_avatar.url)
    await logla(i.guild, f"🛡️ {i.user} → {uye} {yazi}: {sebep}")


@komut("ban", "Üyeyi banla", "ban_members")
async def ban(i: discord.Interaction, uye: discord.Member, sebep: str = "Belirtilmedi"):
    await islem(i, uye, lambda: uye.ban(reason=sebep), "banlandı", sebep)


@komut("unban", "Banı kaldır (kullanıcı ID)", "ban_members")
async def unban(i: discord.Interaction, kullanici_id: str):
    if not kullanici_id.isdigit():
        return await cevapla(i, "Geçerli bir ID yaz.")
    await i.guild.unban(discord.Object(int(kullanici_id)))
    await cevapla(i, "✅ Ban kaldırıldı.")


@komut("kick", "Üyeyi at", "kick_members")
async def kick(i: discord.Interaction, uye: discord.Member, sebep: str = "Belirtilmedi"):
    await islem(i, uye, lambda: uye.kick(reason=sebep), "atıldı", sebep)


@komut("mute", "Üyeyi sustur", "moderate_members")
async def sustur(i: discord.Interaction, uye: discord.Member,
                 dakika: app_commands.Range[int, 1, 40320], sebep: str = "Belirtilmedi"):
    sure = dt.timedelta(minutes=dakika)
    await islem(i, uye, lambda: uye.timeout(sure, reason=sebep), f"{dakika} dk susturuldu", sebep)


@komut("unmute", "Susturmayı kaldır", "moderate_members")
async def susturmaac(i: discord.Interaction, uye: discord.Member):
    await islem(i, uye, lambda: uye.timeout(None), "susturması açıldı", "-")


@komut("warn", "Üyeyi uyar", "moderate_members")
async def uyar(i: discord.Interaction, uye: discord.Member, sebep: str):
    async def ekle():
        db["uyari"].setdefault(f"{i.guild_id}-{uye.id}", []).append(sebep)
        kaydet()
    await islem(i, uye, ekle, "uyarıldı", sebep)


@komut("warnings", "Üyenin uyarıları", "moderate_members")
async def uyarilar(i: discord.Interaction, uye: discord.Member):
    liste = db["uyari"].get(f"{i.guild_id}-{uye.id}", [])
    await cevapla(i, "\n".join(f"{n}. {s}" for n, s in enumerate(liste, 1)) or "Uyarısı yok.")


@komut("temizle", "Mesaj sil (istersen filtreyle)", "manage_messages")
@app_commands.choices(filtre=[app_commands.Choice(name=n, value=n) for n in
                              ("link", "davet", "etiket", "bot", "resim")])
async def sil(i: discord.Interaction, adet: app_commands.Range[int, 1, 100],
              filtre: app_commands.Choice[str] = None, icinde: str = None):
    def uyar_mi(m):
        t = m.content.lower()
        if icinde and icinde.lower() not in t:
            return False
        if not filtre:
            return True
        return {"link": "http" in t, "davet": "discord.gg" in t or "/invite/" in t,
                "etiket": bool(m.mentions), "bot": m.author.bot, "resim": bool(m.attachments)}[filtre.value]
    await i.response.defer(ephemeral=True)
    silinen = await i.channel.purge(limit=adet, check=uyar_mi)
    await i.followup.send(embed=kart(f"**{len(silinen)}** mesaj silindi.", "🧹 TEMİZLİK", YESIL), ephemeral=True)


async def yazma_ayari(i, deger, yazi):
    izin = i.channel.overwrites_for(i.guild.default_role)
    izin.send_messages = deger
    await i.channel.set_permissions(i.guild.default_role, overwrite=izin)
    await cevapla(i, yazi, gizli=False)


@komut("kilitle", "Kanalı kilitle", "manage_channels")
async def kilitle(i: discord.Interaction):
    await yazma_ayari(i, False, "🔒 Kanal kilitlendi.")


@komut("kilitaç", "Kanalın kilidini aç", "manage_channels")
async def kilitac(i: discord.Interaction):
    await yazma_ayari(i, None, "🔓 Kilit açıldı.")


@komut("yavaşmod", "Yavaş mod (0 = kapalı)", "manage_channels")
async def yavasmod(i: discord.Interaction, saniye: app_commands.Range[int, 0, 21600]):
    await i.channel.edit(slowmode_delay=saniye)
    await cevapla(i, f"🐢 Yavaş mod: {saniye} sn")


# ---------- TICKET VE ROL KOMUTLARI ----------
@komut("ticketpanel", "Ticket paneli kur", "administrator")
async def ticketpanel(i: discord.Interaction):
    await i.channel.send(embed=kart("Yardıma mı ihtiyacın var?\nAşağıdaki butona bas, özel kanalın açılsın.",
                                    "🎫 DESTEK MERKEZİ", MOR), view=TicketButonu())
    await cevapla(i, "Panel kuruldu.")


@komut("kapat", "Ticket'ı kapat")
async def kapat(i: discord.Interaction):
    await ticket_kapat(i)


@komut("ekle", "Ticket'a kişi ekle", "manage_channels")
async def ekle(i: discord.Interaction, uye: discord.Member):
    if not ticket_mi(i.channel):
        return await cevapla(i, "Burası ticket değil.")
    await i.channel.set_permissions(uye, view_channel=True, send_messages=True)
    await cevapla(i, f"{uye.mention} eklendi.", gizli=False)


@komut("çıkar", "Ticket'tan kişi çıkar", "manage_channels")
async def cikar(i: discord.Interaction, uye: discord.Member):
    if not ticket_mi(i.channel):
        return await cevapla(i, "Burası ticket değil.")
    await i.channel.set_permissions(uye, overwrite=None)
    await cevapla(i, f"{uye} çıkarıldı.", gizli=False)


@komut("rolpanel", "Butonla rol paneli kur", "administrator")
async def rolpanel(i: discord.Interaction, rol: discord.Role, yazi: str = "Rol almak için butona bas:"):
    if not guvenli_rol(rol):
        return await cevapla(i, "Bu rol yetkili ya da botun rolünden yüksek.")
    v = discord.ui.View(timeout=None)
    v.add_item(RolButonu(rol.id, rol.name[:80]))
    await i.channel.send(yazi[:2000], view=v, allowed_mentions=sessiz)
    await cevapla(i, "Panel kuruldu.")


# ---------- ÇEKİLİŞ KOMUTLARI ----------
cek = app_commands.Group(name="çekiliş", description="Çekiliş", guild_only=True,
                         default_permissions=discord.Permissions(manage_guild=True))
tree.add_command(cek)


@komut("başlat", "Çekiliş başlat", "manage_guild", cek)
@app_commands.choices(birim=[app_commands.Choice(name=n, value=v) for n, v in
                             (("saniye", 1), ("dakika", 60), ("saat", 3600), ("gün", 86400))])
async def c_baslat(i: discord.Interaction, odul: str, sure: app_commands.Range[int, 1, 1000],
                   birim: app_commands.Choice[int],
                   kazanan: app_commands.Range[int, 1, 20] = 1, rol_sarti: discord.Role = None):
    saniye = sure * birim.value
    if saniye > 60 * 86400:
        return await cevapla(i, "En fazla 60 gün olabilir.")
    c = {"kanal": i.channel_id, "odul": odul[:200], "kazanan": kazanan,
         "bitis": int(time.time()) + saniye, "katilan": [], "guild": i.guild_id,
         "rol": rol_sarti.id if rol_sarti else None}
    await i.response.send_message(embed=cekilis_karti(c), view=CekilisButonu(), allowed_mentions=sessiz)
    msg = await i.original_response()
    c["mesaj"] = msg.id
    db["cekilis"][str(msg.id)] = c
    kaydet()


async def c_bul(i, mesaj_id):
    c = db["cekilis"].get(mesaj_id)
    if c and c.get("guild", i.guild_id) == i.guild_id:
        return c
    await cevapla(i, "Çekiliş bulunamadı. Çekiliş mesajının ID'sini yaz.")


@komut("bitir", "Çekilişi hemen bitir / yeniden çek", "manage_guild", cek)
async def c_bitir(i: discord.Interaction, mesaj_id: str):
    c = await c_bul(i, mesaj_id)
    if c:
        await cevapla(i, "Kazanan seçiliyor.")
        await cekilis_bitir(c)


@komut("iptal", "Çekilişi iptal et", "manage_guild", cek)
async def c_iptal(i: discord.Interaction, mesaj_id: str):
    if await c_bul(i, mesaj_id):
        del db["cekilis"][mesaj_id]
        kaydet()
        await cevapla(i, "Çekiliş iptal edildi.")


@komut("liste", "Devam eden çekilişler", "manage_guild", cek)
async def c_liste(i: discord.Interaction):
    satir = [f"🎁 {c['odul']} — <t:{c['bitis']}:R> — ID: `{mid}`"
             for mid, c in db["cekilis"].items() if c.get("guild") == i.guild_id and not c.get("bitti")]
    await cevapla(i, "\n".join(satir) or "Devam eden çekiliş yok.", baslik="🎉 ÇEKİLİŞLER", renk=ALTIN)


# ---------- ÖZEL KOMUT, DAVET, TOPLU ROL ----------
ozel = app_commands.Group(name="özelkomut", description="Kendi komutların", guild_only=True,
                          default_permissions=discord.Permissions(administrator=True))
tree.add_command(ozel)


@komut("ekle", "Bir yazıya otomatik cevap ekle", "administrator", ozel)
async def ozel_ekle(i: discord.Interaction, tetik: app_commands.Range[str, 1, 50],
                    cevap: app_commands.Range[str, 1, 1500]):
    ayar(i.guild_id).setdefault("ozel", {})[sade(tetik.strip())] = cevap
    kaydet()
    await cevapla(i, f"✅ Biri **{tetik}** yazınca cevap vereceğim.")


@komut("sil", "Özel komutu sil", "administrator", ozel)
async def ozel_sil(i: discord.Interaction, tetik: str):
    silindi = ayar(i.guild_id).get("ozel", {}).pop(sade(tetik.strip()), None)
    kaydet()
    await cevapla(i, "✅ Silindi." if silindi else "Böyle bir komut yok.")


@komut("liste", "Özel komutları gör", "administrator", ozel)
async def ozel_liste(i: discord.Interaction):
    await cevapla(i, "\n".join(ayar(i.guild_id).get("ozel", {})) or "Henüz özel komut yok.",
                  baslik="🧩 ÖZEL KOMUTLAR", renk=MOR)


@komut("davetler", "Kaç kişi davet ettiğini gör", "manage_guild")
async def davetler(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    toplam = sum(d.uses or 0 for d in await i.guild.invites() if d.inviter and d.inviter.id == u.id)
    await cevapla(i, f"{u.mention} davetleriyle **{toplam}** katılım oldu.", False, "📨 DAVETLER", YESIL)


@komut("herkese-rol", "Tüm üyelere rol ver", "administrator")
async def herkese_rol(i: discord.Interaction, rol: discord.Role):
    if not guvenli_rol(rol):
        return await cevapla(i, "Bu rol yetkili ya da botun rolünden yüksek.")
    await cevapla(i, "Rol dağıtılıyor, biraz sürebilir.")
    sayi = 0
    for u in list(i.guild.members):
        if not u.bot and rol not in u.roles:
            try:
                await u.add_roles(rol)
                sayi += 1
            except discord.HTTPException as e:
                print("Rol hatası:", e)
    await i.channel.send(embed=kart(f"**{sayi}** kişiye {rol.mention} verildi.", "🎭 TOPLU ROL", YESIL))


# ---------- EK MODERASYON ----------
@komut("nick", "Üyenin takma adını değiştir", "manage_nicknames")
async def nick(i: discord.Interaction, uye: discord.Member, ad: app_commands.Range[str, 1, 32] = None):
    await islem(i, uye, lambda: uye.edit(nick=ad), "takma adı değişti", ad or "sıfırlandı")


@komut("uyarı-sil", "Üyenin uyarılarını sil", "moderate_members")
async def uyari_sil(i: discord.Interaction, uye: discord.Member):
    db["uyari"].pop(f"{i.guild_id}-{uye.id}", None)
    kaydet()
    await cevapla(i, f"{uye.mention} tertemiz! ✨", False, "🧽 UYARILAR SİLİNDİ", YESIL)


@komut("uyarı-liste", "En çok uyarı alanlar", "moderate_members")
async def uyari_liste(i: discord.Interaction):
    on = f"{i.guild_id}-"
    liste = sorted(((len(v), k[len(on):]) for k, v in db["uyari"].items() if k.startswith(on)), reverse=True)[:10]
    await cevapla(i, "\n".join(f"**{n}.** <@{u}> — {x} uyarı" for n, (x, u) in enumerate(liste, 1))
                  or "Uyarı yok.", False, "⚠️ UYARI LİSTESİ", KIRMIZI)


@komut("klonla", "Bu kanalı kopyala", "manage_channels")
async def klonla(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    yeni = await i.channel.clone()
    await i.followup.send(f"Kopyalandı: {yeni.mention}", ephemeral=True)


kilit = app_commands.Group(name="sunucukilidi", description="Tüm kanalları kilitle", guild_only=True,
                           default_permissions=discord.Permissions(administrator=True))
tree.add_command(kilit)


async def toplu_kilit(i, kapali):
    await i.response.defer()
    d = ayar(i.guild_id)
    kanallar = i.guild.text_channels if kapali else [c for c in i.guild.text_channels
                                                     if c.id in d.get("kilitli", [])]
    degisen = []
    for c in kanallar:
        izin = c.overwrites_for(i.guild.default_role)
        if kapali and izin.send_messages is False:
            continue
        izin.send_messages = False if kapali else None
        try:
            await c.set_permissions(i.guild.default_role, overwrite=izin)
            degisen.append(c.id)
        except discord.HTTPException as e:
            print("Kilit hatası:", e)
    d["kilitli"] = d.get("kilitli", []) + degisen if kapali else []
    kaydet()
    await i.followup.send(embed=kart(f"**{len(degisen)}** kanal güncellendi.",
                                     "🚨 SUNUCU KİLİTLENDİ" if kapali else "🔓 KİLİT AÇILDI",
                                     KIRMIZI if kapali else YESIL))


@komut("başlat", "Sunucuyu kilitle", "administrator", kilit)
async def kilit_baslat(i: discord.Interaction):
    await toplu_kilit(i, True)


@komut("bitir", "Sunucu kilidini aç", "administrator", kilit)
async def kilit_bitir(i: discord.Interaction):
    await toplu_kilit(i, False)


@komut("geçici-rol", "Süreli rol ver", "administrator")
async def gecici_rol(i: discord.Interaction, uye: discord.Member, rol: discord.Role,
                     dakika: app_commands.Range[int, 1, 43200]):
    if not guvenli_rol(rol):
        return await cevapla(i, "Bu rol yetkili ya da botun rolünden yüksek.")
    await uye.add_roles(rol)
    db["gecici"].append({"guild": i.guild_id, "kisi": uye.id, "rol": rol.id,
                         "zaman": time.time() + dakika * 60})
    kaydet()
    await cevapla(i, f"{uye.mention} ➜ {rol.mention} ({dakika} dk)", False, "⏳ GEÇİCİ ROL", MOR)


# ---------- EK KOMUTLAR ----------
async def animasyon(i, baslik, kareler, sonuc, renk=ALTIN, resim=None):
    await i.response.send_message(embed=kart(f"## {kareler[0]}", baslik, MOR))
    for k in kareler[1:]:
        await asyncio.sleep(1)
        await i.edit_original_response(embed=kart(f"## {k}", baslik, MOR))
    await asyncio.sleep(1)
    e = kart(sonuc, baslik, renk)
    if resim:
        e.set_image(url=resim)
    await i.edit_original_response(embed=e)


@komut("hackle", "Şaka: birini hackle (gerçek değil)")
async def hackle(i: discord.Interaction, uye: discord.Member):
    await animasyon(i, "💻 SAHTE HACK", ["🔍 Hedef aranıyor...", "🔓 Şifre kırılıyor... ▰▰▱▱▱",
                                        "📂 Meme klasörü indiriliyor... ▰▰▰▰▱"],
                    f"{uye.mention} hacklendi! 😂\nBulunan: 4729 kedi fotoğrafı\n*(Sadece şaka)*", YESIL)


@komut("aranıyor", "Aranıyor posteri")
async def araniyor(i: discord.Interaction, uye: discord.Member):
    await animasyon(i, "🤠 ARANIYOR", ["📜 Poster basılıyor..."],
                    f"## {uye.mention}\n💰 Ödül: **{random.randint(100, 9999)}** 🪙", ALTIN,
                    uye.display_avatar.url)


@komut("minecraft", "Minecraft skinini gör")
async def minecraft(i: discord.Interaction, isim: app_commands.Range[str, 3, 16]):
    if not re.fullmatch(r"\w+", isim, re.ASCII):
        return await cevapla(i, "Geçersiz oyuncu adı.")
    e = kart(f"Oyuncu: **{discord.utils.escape_markdown(isim)}**", "⛏️ MINECRAFT", YESIL)
    e.set_image(url=f"https://mc-heads.net/body/{isim}")
    await i.response.send_message(embed=e)


@komut("rastgele-sayı", "Rastgele sayı")
async def rastgele_sayi(i: discord.Interaction, en_az: int = 1, en_cok: int = 100):
    a, b = sorted((en_az, en_cok))
    await animasyon(i, "🔢 RASTGELE SAYI", ["🎰 Dönüyor..."], f"# {random.randint(a, b)}")


@komut("rastgele-üye", "Rastgele üye seç")
async def rastgele_uye(i: discord.Interaction):
    u = random.choice([m for m in i.guild.members if not m.bot])
    await animasyon(i, "🎯 ŞANSLI ÜYE", ["🎰 Seçiliyor..."], f"## {u.mention}", YESIL)


@komut("renk", "Renk kodunu göster (örn. #3498db)")
async def renk_goster(i: discord.Interaction, kod: str):
    kod = kod.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", kod):
        return await cevapla(i, "6 haneli renk kodu yaz, örn. #3498db")
    n = int(kod, 16)
    await cevapla(i, f"HEX: **#{kod}**\nRGB: **{n >> 16}, {n >> 8 & 255}, {n & 255}**", False, "🎨 RENK", n)


@komut("emojiler", "Sunucu emojileri")
async def emojiler(i: discord.Interaction):
    metin = " ".join(str(e) for e in i.guild.emojis[:50]) or "Emoji yok."
    await cevapla(i, metin, False, "😀 EMOJİLER", ALTIN)


@komut("üyesayısı", "Sunucu üye sayısı")
async def uye_sayisi(i: discord.Interaction):
    botlar = sum(m.bot for m in i.guild.members)
    await cevapla(i, f"👤 İnsan: **{i.guild.member_count - botlar}**\n🤖 Bot: **{botlar}**", False,
                  f"👥 Toplam {i.guild.member_count}", MAVI)


@komut("kazanımlar", "Kaç çekiliş kazandığını gör")
async def kazanimlar(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    n = db["kazanim"].get(f"{i.guild_id}-{u.id}", 0)
    await cevapla(i, f"{u.mention} **{n}** çekiliş kazandı.", False, "🏆 KAZANIMLAR", ALTIN)


@komut("notal", "Kendine not kaydet")
async def not_al(i: discord.Interaction, metin: app_commands.Range[str, 1, 300]):
    liste = db["not"].setdefault(str(i.user.id), [])
    if len(liste) >= 10:
        return await cevapla(i, "En fazla 10 not. /notlar ile silebilirsin.")
    liste.append(metin)
    kaydet()
    await cevapla(i, "📝 Not kaydedildi.")


@komut("notlar", "Notlarını gör ya da sil")
async def notlar(i: discord.Interaction, hepsini_sil: bool = False):
    if hepsini_sil:
        db["not"].pop(str(i.user.id), None)
        kaydet()
    liste = db["not"].get(str(i.user.id), [])
    await cevapla(i, "\n".join(f"**{n}.** {x}" for n, x in enumerate(liste, 1)) or "Notun yok.",
                  baslik="🗒️ NOTLARIN")


# ---------- GENEL ----------
@komut("sor", "Yapay zekâya sor")
@app_commands.checks.cooldown(1, 5)
async def sor(i: discord.Interaction, soru: str):
    await i.response.defer()
    metin = await ai_cevap([{"role": "user", "content": soru}])
    for n in range(0, len(metin), 2000):
        await i.followup.send(metin[n:n + 2000], allowed_mentions=sessiz)


async def ai_cevap(mesajlar):
    try:
        c = await ai.messages.create(model="claude-haiku-5-5", max_tokens=1500,
                                     system=SISTEM, messages=mesajlar)
        return "".join(b.text for b in c.content if b.type == "text") or "Buna cevap veremiyorum."
    except Exception as e:
        print("AI hatası:", e)
        return "Yapay zekâ şu an kapalı."


@komut("avatar", "Profil fotoğrafı")
async def avatar(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    e = kart(baslik=f"🖼️ {u.display_name}")
    e.set_image(url=u.display_avatar.url)
    await i.response.send_message(embed=e)


@komut("kullanıcı", "Kullanıcı bilgisi")
async def kullanici(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    await cevapla(i, f"**{u}**\nID: {u.id}\nHesap: <t:{int(u.created_at.timestamp())}:D>\n"
                     f"Katılım: <t:{int(u.joined_at.timestamp())}:D>\nEn yüksek rol: {u.top_role.name}", gizli=False)


@komut("sunucu", "Sunucu bilgisi")
async def sunucu(i: discord.Interaction):
    g = i.guild
    await cevapla(i, f"👥 Üye: **{g.member_count}**\n💬 Kanal: **{len(g.channels)}**\n🎭 Rol: **{len(g.roles)}**",
                  False, f"🏰 {g.name}", MOR, g.icon.url if g.icon else None)


@komut("ping", "Gecikme ve çalışma süresi")
async def ping(i: discord.Interaction):
    sure = dt.timedelta(seconds=int(time.time() - BASLADI))
    await cevapla(i, f"🏓 {round(bot.latency * 1000)} ms | Açık: {sure}")


ISLEMLER = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
            ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def hesap(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float):
        s = n.value
    elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
        s = -hesap(n.operand)
    elif isinstance(n, ast.BinOp) and type(n.op) in ISLEMLER:
        a, b = hesap(n.left), hesap(n.right)
        if isinstance(n.op, ast.Pow) and (abs(a) > 1e6 or abs(b) > 10):
            raise ValueError
        s = ISLEMLER[type(n.op)](a, b)
    else:
        raise ValueError
    if isinstance(s, complex) or abs(s) > 1e15:
        raise ValueError
    return s


@komut("hesapla", "Hesap makinesi")
async def hesapla(i: discord.Interaction, islem_: app_commands.Range[str, 1, 100]):
    try:
        await cevapla(i, f"{islem_} = {hesap(ast.parse(islem_, mode='eval').body)}", gizli=False)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
        await cevapla(i, "Hesaplayamadım. Örnek: (5+3)*2")


@komut("hatırlat", "Hatırlatıcı kur")
async def hatirlat(i: discord.Interaction, dakika: app_commands.Range[int, 1, 43200], not_: str):
    if sum(h["kisi"] == i.user.id for h in db["hatirlat"]) >= 5:
        return await cevapla(i, "En fazla 5 hatırlatman olabilir.")
    db["hatirlat"].append({"zaman": time.time() + dakika * 60, "kisi": i.user.id,
                           "kanal": i.channel_id, "not": not_[:500]})
    kaydet()
    await cevapla(i, f"⏰ {dakika} dakika sonra hatırlatacağım.")


@komut("anket", "Anket aç")
async def anket(i: discord.Interaction, soru: str, secenek1: str, secenek2: str, secenek3: str = None):
    p = discord.Poll(question=soru[:300], duration=dt.timedelta(hours=24))
    for s in (secenek1, secenek2, secenek3):
        if s:
            p.add_answer(text=s[:55])
    await i.response.send_message(poll=p)


@komut("öneri", "Öneri gönder")
async def oneri(i: discord.Interaction, metin: str):
    await i.response.send_message(f"💡 **Öneri** ({i.user.mention}):\n{metin[:1800]}", allowed_mentions=sessiz)
    msg = await i.original_response()
    await msg.add_reaction("✅")
    await msg.add_reaction("❌")


@komut("duyuru", "Gösterişli duyuru gönder", "manage_guild")
async def duyuru(i: discord.Interaction, baslik: str, metin: str,
                 resim: discord.Attachment = None, herkesi_etiketle: bool = False):
    e = kart(f"## {metin[:3900]}", f"📢✨ {baslik[:240]} ✨📢", ALTIN,
             i.guild.icon.url if i.guild.icon else None)
    e.set_author(name=f"{i.user.display_name} duyurdu", icon_url=i.user.display_avatar.url)
    if resim:
        e.set_image(url=resim.url)
    etiket = herkesi_etiketle and i.user.guild_permissions.mention_everyone
    await i.channel.send("@everyone" if etiket else None, embed=e,
                         allowed_mentions=discord.AllowedMentions(everyone=etiket))
    await cevapla(i, "Gönderildi.")


# ---------- EKONOMİ ----------
def para(gid, uid):
    return db["para"].get(f"{gid}-{uid}", 0)


def para_ekle(gid, uid, miktar):
    db["para"][f"{gid}-{uid}"] = para(gid, uid) + miktar
    kaydet()


async def odul_al(i, tur, bekleme, miktar):
    anahtar = f"{tur}-{i.guild_id}-{i.user.id}"
    hazir = db["gunluk"].get(anahtar, 0) + bekleme
    if time.time() < hazir:
        return await cevapla(i, f"Tekrar alabileceğin zaman: <t:{int(hazir)}:R>")
    db["gunluk"][anahtar] = time.time()
    para_ekle(i.guild_id, i.user.id, miktar)
    await cevapla(i, f"**{miktar}** 🪙 kazandın!", False, "💰 KAZANÇ", ALTIN)


@komut("günlük", "Günlük paranı al")
async def gunluk(i: discord.Interaction):
    await odul_al(i, "gunluk", 86400, 500)


@komut("çalış", "Çalışıp para kazan")
async def calis(i: discord.Interaction):
    await odul_al(i, "calis", 3600, random.randint(50, 200))


@komut("bakiye", "Paranı gör")
async def bakiye(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    await cevapla(i, f"{u.mention}: **{para(i.guild_id, u.id)}** 🪙", False, "👛 CÜZDAN", ALTIN)


@komut("gönder", "Birine para gönder")
async def gonder_para(i: discord.Interaction, uye: discord.Member, miktar: app_commands.Range[int, 1]):
    if uye.bot or uye == i.user or para(i.guild_id, i.user.id) < miktar:
        return await cevapla(i, "Gönderilemiyor: bakiyeni ve kişiyi kontrol et.")
    para_ekle(i.guild_id, i.user.id, -miktar)
    para_ekle(i.guild_id, uye.id, miktar)
    await cevapla(i, f"{i.user.mention} ➜ {uye.mention}: **{miktar}** 🪙", False, "💸 TRANSFER", YESIL)


# ---------- YENİ EĞLENCE ----------
@komut("8top", "Sihirli topa sor")
async def sekiz(i: discord.Interaction, soru: str):
    c = random.choice(["Kesinlikle evet", "Evet", "Belki", "Sonra tekrar sor", "Hayır", "Asla"])
    await cevapla(i, f"❓ {soru[:500]}\n🎱 **{c}**", False, "🎱 SİHİRLİ TOP", MOR)


@komut("tkm", "Taş kağıt makas")
@app_commands.choices(secim=[app_commands.Choice(name=n, value=v) for v, n in enumerate(("taş", "kağıt", "makas"))])
async def tkm(i: discord.Interaction, secim: app_commands.Choice[int]):
    b = random.randrange(3)
    sonuc = ["🤝 Berabere", "🏆 Kazandın", "💀 Kaybettin"][(secim.value - b) % 3]
    await cevapla(i, f"Sen: **{secim.name}**\nBot: **{('taş', 'kağıt', 'makas')[b]}**\n## {sonuc}", False,
                  "✂️ TAŞ KAĞIT MAKAS")


@komut("aşkölçer", "İki kişinin uyumunu ölç")
async def ask(i: discord.Interaction, uye: discord.Member):
    y = random.randint(0, 100)
    await cevapla(i, f"{i.user.mention} 💞 {uye.mention}\n## %{y}\n{'❤️' * (y // 10)}{'🖤' * (10 - y // 10)}",
                  False, "💘 AŞK ÖLÇER", KIRMIZI)


@komut("afk", "AFK ol")
async def afk(i: discord.Interaction, sebep: str = "AFK"):
    db["afk"][f"{i.guild_id}-{i.user.id}"] = sebep[:200]
    kaydet()
    await cevapla(i, f"{i.user.mention} artık **AFK**!\n📝 Sebep: {sebep[:200]}", False,
                  "😴 BİR OYUNCU AFK OLDU", MOR, i.user.display_avatar.url)


@komut("seviye", "Seviyeni gör")
async def seviye(i: discord.Interaction, uye: discord.Member = None):
    u = uye or i.user
    xp = db["xp"].get(f"{i.guild_id}-{u.id}", 0)
    await cevapla(i, f"⭐ {u.display_name}: Seviye {xp // 100} ({xp} XP)", gizli=False)


@komut("liderlik", "En yüksek XP")
async def liderlik(i: discord.Interaction):
    on = f"{i.guild_id}-"
    liste = sorted(((v, k[len(on):]) for k, v in db["xp"].items() if k.startswith(on)), reverse=True)[:10]
    await cevapla(i, "\n".join(f"{n}. <@{u}> — {x} XP" for n, (x, u) in enumerate(liste, 1)) or "Henüz XP yok.", gizli=False)


@komut("zar", "Zar at")
async def zar(i: discord.Interaction):
    await animasyon(i, "🎲 ZAR", ["🎲 Zar dönüyor..."], f"# 🎲 {random.randint(1, 6)}")


@komut("yazıtura", "Yazı tura")
async def yazitura(i: discord.Interaction):
    await animasyon(i, "🪙 YAZI TURA", ["🪙 Para havada..."], "# " + random.choice(["🪙 Yazı", "🪙 Tura"]))


@tree.command(name="yardım", description="Komut listesi")
async def yardim(i: discord.Interaction):
    e = kart("Yapay zekâ için /sor yaz ya da beni etiketle.", "✨ KOMUT MENÜSÜ ✨", MOR,
             bot.user.display_avatar.url)
    e.add_field(name="🛡️ Moderasyon", inline=False,
                value="/ban /unban /kick /mute /unmute /warn /warnings /temizle /kilitle /kilitaç /yavaşmod")
    e.add_field(name="🎫 Ticket ve Rol", inline=False, value="/ticketpanel /kapat /ekle /çıkar /rolpanel")
    e.add_field(name="🎉 Çekiliş", inline=False, value="/çekiliş başlat • bitir (yeniden çeker) • iptal • liste")
    e.add_field(name="🎲 Eğlence", inline=False, value="/zar /yazıtura /anket /seviye /liderlik")
    e.add_field(name="🔧 Araçlar", inline=False,
                value="/sor /avatar /kullanıcı /sunucu /ping /hesapla /hatırlat /öneri /duyuru /afk")
    e.add_field(name="💰 Ekonomi", inline=False, value="/günlük /çalış /bakiye /gönder")
    e.add_field(name="💞 Yeni Eğlence", inline=False, value="/8top /tkm /aşkölçer")
    e.add_field(name="🧩 Sunucu Araçları", inline=False,
                value="/özelkomut ekle • sil • liste, /davetler /herkese-rol")
    e.add_field(name="🆕 Ek Moderasyon", inline=False,
                value="/nick /uyarı-sil /uyarı-liste /klonla /sunucukilidi /geçici-rol")
    e.add_field(name="🌟 Ekstra", inline=False,
                value="/hackle /aranıyor /minecraft /rastgele-sayı /rastgele-üye /renk /emojiler "
                      "/üyesayısı /kazanımlar /notal /notlar")
    e.add_field(name="⚙️ Ayarlar", inline=False,
                value="/ayar log • hoşgeldin • otorol • yetkili • automod • özelses • küfür-ekle • küfür-sil")
    await i.response.send_message(embed=e, ephemeral=True)


@tree.error
async def hata(i: discord.Interaction, e):
    print("Komut hatası:", e)
    metin = "İşlem yapılamadı. Yetkini ve botun yetkilerini kontrol et."
    if isinstance(e, app_commands.CommandOnCooldown):
        metin = "Biraz bekle."
    gonder = i.followup.send if i.response.is_done() else i.response.send_message
    await gonder(embed=kart(metin, "❌ Hata", KIRMIZI), ephemeral=True)


# ================= OLAYLAR =================
spam = defaultdict(lambda: deque(maxlen=6))
girisler = defaultdict(lambda: deque(maxlen=8))
son_xp, son_ai, ozel_odalar = {}, {}, set()


def kural_ihlali(m):
    t = m.content.lower()
    if re.search(r"discord(\.gg|(app)?\.com/invite)/", t):
        return "davet linki"
    if re.search(r"https?://", t):
        return "link"
    duz = sade(m.content)
    yasak = set(KUFURLER) | set(ayar(m.guild.id).get("kufur", []))
    if set(re.findall(r"\w+", duz)) & yasak or any(c in duz for c in KUFUR_CUMLE):
        return "küfür"
    harf = [c for c in m.content if c.isalpha()]
    if len(harf) > 12 and sum(c.isupper() for c in harf) / len(harf) > 0.7:
        return "çok büyük harf"
    if len(m.mentions) > 5:
        return "toplu etiket"
    q = spam[(m.guild.id, m.author.id)]
    q.append(time.time())
    if len(q) == 6 and q[-1] - q[0] < 6:
        return "spam"


async def denetle(m):
    if not ayar(m.guild.id).get("automod") or m.author.guild_permissions.manage_messages:
        return False
    neden = kural_ihlali(m)
    if not neden:
        return False
    try:
        await m.delete()
        await m.channel.send(f"{m.author.mention}, {neden} yasak.", delete_after=5)
    except discord.HTTPException as e:
        print("Automod hatası:", e)
    await logla(m.guild, f"🚫 {m.author} ({neden}): {m.content[:500]}")
    return True


@bot.event
async def on_message(m):
    if m.author.bot or not m.guild or not isinstance(m.author, discord.Member):
        return
    if await denetle(m):
        return
    anahtar, simdi = f"{m.guild.id}-{m.author.id}", time.time()
    if db["afk"].pop(anahtar, None):
        kaydet()
        await m.channel.send(embed=kart(f"{m.author.mention} geri döndü! 🎮", "👋 AFK BİTTİ", YESIL,
                                        m.author.display_avatar.url))
    for u in m.mentions[:3]:
        sebep = db["afk"].get(f"{m.guild.id}-{u.id}")
        if sebep:
            await m.channel.send(embed=kart(f"{u.mention} şu an AFK\n📝 {sebep}", "😴 AFK", MOR,
                                            u.display_avatar.url))
    ozel_cevap = ayar(m.guild.id).get("ozel", {}).get(sade(m.content.strip()))
    if ozel_cevap:
        await m.channel.send(ozel_cevap, allowed_mentions=sessiz)
    if simdi - son_xp.get(anahtar, 0) > 60:
        son_xp[anahtar] = simdi
        xp = db["xp"][anahtar] = db["xp"].get(anahtar, 0) + 10
        kaydet()
        if xp % 100 == 0:
            await m.channel.send(f"🎉 {m.author.mention} seviye {xp // 100} oldu!")

    otomatik = ticket_mi(m.channel) and m.channel.topic != "devralindi" and os.getenv("ANTHROPIC_API_KEY")
    if not (otomatik or bot.user in m.mentions) or simdi - son_ai.get(anahtar, 0) < 5:
        return
    son_ai[anahtar] = simdi
    gecmis = [{"role": "assistant" if x.author == bot.user else "user", "content": x.clean_content}
              async for x in m.channel.history(limit=12) if x.content]
    gecmis.reverse()
    while gecmis and gecmis[0]["role"] != "user":
        gecmis.pop(0)
    if gecmis:
        async with m.channel.typing():
            metin = await ai_cevap(gecmis)
        await m.reply(metin[:2000], allowed_mentions=sessiz)


@bot.event
async def on_member_join(u):
    await logla(u.guild, f"📥 {u} katıldı")
    rol = u.guild.get_role(ayar(u.guild.id).get("otorol", 0))
    if rol and guvenli_rol(rol):
        await u.add_roles(rol)
    k = kanal_al(u.guild, "hosgeldin") or u.guild.system_channel
    if k:
        e = kart(f"## Hoş geldin {u.mention}! 🎊\n🏰 **{u.guild.name}** ailesine katıldın\n"
                 f"👥 Seninle **{u.guild.member_count}** kişi olduk", "✨ HOŞ GELDİNİZ ✨", MAVI,
                 u.display_avatar.url)
        try:
            if os.path.exists("logo.png"):
                e.set_image(url="attachment://logo.png")
                await k.send(u.mention, embed=e, file=discord.File("logo.png"))
            else:
                await k.send(u.mention, embed=e)
        except discord.HTTPException as h:
            print("Hoş geldin hatası:", h)
    q = girisler[u.guild.id]
    q.append(time.time())
    if len(q) == 8 and q[-1] - q[0] < 20:
        q.clear()
        await logla(u.guild, "🚨 Raid şüphesi: 20 saniyede 8 kişi katıldı!")


@bot.event
async def on_member_remove(u):
    await logla(u.guild, f"📤 {u} ayrıldı")
    k = kanal_al(u.guild, "hosgeldin")
    if k:
        await k.send(f"👋 {u.display_name} aramızdan ayrıldı.", allowed_mentions=sessiz)


@bot.event
async def on_message_delete(m):
    if m.guild and not m.author.bot:
        await logla(m.guild, f"🗑️ {m.author} mesajı silindi ({m.channel.name}): {m.content[:1500]}")


@bot.event
async def on_message_edit(a, b):
    if a.guild and not a.author.bot and a.content != b.content:
        if isinstance(b.author, discord.Member) and await denetle(b):
            return
        await logla(a.guild, f"✏️ {a.author}: {a.content[:800]} → {b.content[:800]}")


@bot.event
async def on_member_ban(g, u):
    await logla(g, f"🔨 {u} banlandı")


@bot.event
async def on_member_unban(g, u):
    await logla(g, f"🔓 {u} banı kaldırıldı")


@bot.event
async def on_voice_state_update(u, once, sonra):
    if once.channel == sonra.channel:
        return
    await logla(u.guild, f"🔊 {u}: {once.channel or 'yok'} → {sonra.channel or 'yok'}")
    if sonra.channel and sonra.channel.id == ayar(u.guild.id).get("ozelses"):
        oda = await u.guild.create_voice_channel(f"🔊 {u.display_name}", category=sonra.channel.category,
                                                 overwrites={u: discord.PermissionOverwrite(manage_channels=True)})
        ozel_odalar.add(oda.id)
        await u.move_to(oda)
    if once.channel and once.channel.id in ozel_odalar and not once.channel.members:
        ozel_odalar.discard(once.channel.id)
        await once.channel.delete()


bot.run(os.environ["DISCORD_TOKEN"])
