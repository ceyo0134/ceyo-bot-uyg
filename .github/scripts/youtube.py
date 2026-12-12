"""YouTube kanalındaki yeni video/shorts/yayın/duyuruları Discord'daki #youtube kanalına atar."""
import json, os, re, sys, urllib.request
import xml.etree.ElementTree as ET

YT = "https://www.youtube.com/@ceyo0134_yt"
DC_KANAL = "youtube"
DURUM = "youtube-durum.json"


def al(url):
    r = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0", "Accept-Language": "tr", "Cookie": "SOCS=CAI"})
    return urllib.request.urlopen(r, timeout=30).read().decode("utf-8", "replace")


def kanal_id():
    html = al(YT)
    m = (re.search(r'"externalId":"(UC[\w-]{22})"', html)
         or re.search(r'channel_id=(UC[\w-]{22})', html))
    if not m:
        raise RuntimeError("YouTube kanal ID bulunamadi")
    return m.group(1)


def videolar():
    """Video, shorts ve canlı yayınlar (RSS), eskiden yeniye."""
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    kok = ET.fromstring(al("https://www.youtube.com/feeds/videos.xml?channel_id=" + kanal_id()))
    liste = [(e.find("yt:videoId", ns).text, e.find("a:link", ns).get("href"))
             for e in kok.findall("a:entry", ns)]
    return liste[::-1]


def duyurular():
    """Topluluk gönderileri. RSS'te olmadıkları için gönderi sayfasından okunur."""
    html = al(YT + "/posts")
    if "ytInitialData" not in html:
        raise RuntimeError("gonderi sayfasi okunamadi")
    idler = dict.fromkeys(re.findall(r'"backstagePostRenderer":\{"postId":"([\w-]+)"', html))
    return [(i, "https://www.youtube.com/post/" + i) for i in idler][::-1]


def dc(yol, veri=None):
    r = urllib.request.Request(
        "https://discord.com/api/v10" + yol, data=veri and json.dumps(veri).encode(),
        headers={"Authorization": "Bot " + os.environ["DISCORD_TOKEN"], "Content-Type": "application/json",
                 "User-Agent": "DiscordBot (https://github.com/ceyo0134/ceyo-bot-uyg, 1.0)"})
    return json.load(urllib.request.urlopen(r, timeout=30))


def dc_kanallari():
    """Adı 'youtube' olan yazı/duyuru kanalları (emoji ve süsler yok sayılır)."""
    bulunan = []
    for g in dc("/users/@me/guilds"):
        for k in dc(f"/guilds/{g['id']}/channels"):
            if k["type"] in (0, 5) and re.sub(r"[^a-z]", "", k["name"].lower()) == DC_KANAL:
                bulunan.append(k["id"])
    return bulunan


def atilmis(kanal, link):
    """Link kanalın son mesajlarında varsa tekrar atma (geçmiş okunamazsa atlanmaz)."""
    try:
        return any(link in m.get("content", "") for m in dc(f"/channels/{kanal}/messages?limit=50"))
    except Exception:
        return False


def main():
    kanallar = dc_kanallari()
    if not kanallar:
        sys.exit("::error::Discord'da 'youtube' adli kanal bulunamadi (bot kanali gorebiliyor mu?)")
    print("Discord kanali bulundu:", len(kanallar))
    try:
        with open(DURUM) as f:
            durum = json.load(f)
    except (OSError, ValueError):
        durum = {}
    okunan, hata = 0, False
    for tur, getir in (("video", videolar), ("duyuru", duyurular)):
        try:
            liste = getir()
        except Exception as e:
            print(f"::warning::{tur} okunamadi: {type(e).__name__} {e}")
            continue
        okunan += 1
        print(f"{tur}: {len(liste)} tane okundu")
        if tur not in durum:  # ilk çalışma: eskileri atma, sadece kaydet
            durum[tur] = [i for i, _ in liste]
            continue
        for i, link in liste:
            if i in durum[tur]:
                continue
            try:
                for k in kanallar:
                    if atilmis(k, link):
                        continue
                    dc(f"/channels/{k}/messages", {"content": "@everyone " + link, "allowed_mentions": {"parse": ["everyone"]}})
            except Exception as e:  # kaydetme, sonraki çalışmada tekrar denensin
                print(f"::error::Discord'a gonderilemedi: {type(e).__name__} {e}")
                hata = True
                break
            durum[tur] = (durum[tur] + [i])[-500:]
            print("gonderildi:", link)
    with open(DURUM, "w") as f:
        json.dump(durum, f, sort_keys=True)
    if hata or not okunan:
        sys.exit(1)


if __name__ == "__main__":
    main()
