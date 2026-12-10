import asyncio
import os
import re
import time

import httpx
import websockets
from dotenv import load_dotenv

load_dotenv()

TWITCH_URL = "wss://irc-ws.chat.twitch.tv:443"
CHANNEL = "smthlikeyou11"   # only used when you run `python listener.py` directly
MAX_CHANNELS = 10           # stops strangers from making the server join 1000s of channels
IDLE_SECONDS = 10 * 60      # leave a channel nobody has looked at for 10 minutes
CHANNEL_NAME = re.compile(r"^[a-z0-9_]{1,25}$")   # what a Twitch login is allowed to look like

# One entry per joined channel:
#   "lexiemariex" -> {"messages": [...], "badges": {...}, "last_seen": 1796736657.9}
channels = {}
global_badges = {}
token = None
current_ws = None   # the live Twitch connection, so join() can send JOIN on it
next_id = 0
boot_id = time.time()


def pase_privmsg(line: str):
    if " PRIVMSG " not in line:
        return None
    tags_part, rest = line.split(" :", 1)
    tags = {}
    for tags_names in tags_part.split(";"):
        key, value = tags_names.split("=", 1)
        tags[key] = value
    tags["text"] = rest.split(":", 1)[1]
    # rest = "user!user@user.tmi.twitch.tv PRIVMSG #chan :hi" -> piece [2] is "#chan"
    tags["channel"] = rest.split(" ", 3)[2][1:]
    return tags


# ---------- Twitch API (Helix) ----------

def helix_headers():
    return {
        "Authorization": "Bearer " + token,
        "Client-Id": os.environ["TWITCH_CLIENT_ID"],
    }


async def get_token():
    async with httpx.AsyncClient() as client:
        res = await client.post("https://id.twitch.tv/oauth2/token", params={
            "client_id": os.environ["TWITCH_CLIENT_ID"],
            "client_secret": os.environ["TWITCH_CLIENT_SECRET"],
            "grant_type": "client_credentials",
        })
        data = res.json()
        return data["access_token"]


async def get_badges(url):
    """Works for both the global and the channel badge URL - same reply shape."""
    badges = {}
    async with httpx.AsyncClient() as client:
        res = await client.get(url, headers=helix_headers())
        data = res.json()

    for badge_set in data["data"]:              # each badge set, e.g. "subscriber"
        for version in badge_set["versions"]:   # each version of THAT set, e.g. "3"
            key = badge_set["set_id"] + "/" + version["id"]   # "subscriber/3"
            badges[key] = version["image_url_1x"]

    return badges


async def get_user_id(login):
    """Channel name -> Twitch user ID, or None if that channel doesn't exist."""
    async with httpx.AsyncClient() as client:
        res = await client.get("https://api.twitch.tv/helix/users",
                               params={"login": login}, headers=helix_headers())
        data = res.json()
    if not data["data"]:   # empty list = no such user
        return None
    return data["data"][0]["id"]


async def setup():
    """Get a token and the global badges. Safe to call more than once."""
    global token, global_badges
    if token is not None:
        return
    try:
        token = await get_token()
        global_badges = await get_badges("https://api.twitch.tv/helix/chat/badges/global")
    except Exception as e:
        print("badges failed:", e)   # chat still works, just without icons


# ---------- joining / leaving channels ----------

async def join(channel):
    """Start listening to a channel. Raises ValueError / LookupError if we can't."""
    if channel in channels:
        channels[channel]["last_seen"] = time.time()
        return

    if not CHANNEL_NAME.match(channel):
        raise ValueError("invalid channel name")
    if len(channels) >= MAX_CHANNELS:
        raise ValueError("relay is busy, try again later")

    channels[channel] = {"messages": [], "badges": {}, "last_seen": time.time()}

    if token is not None:
        try:
            user_id = await get_user_id(channel)
            if user_id is None:
                channels.pop(channel, None)
                raise LookupError("channel not found")
            channels[channel]["badges"] = await get_badges(
                "https://api.twitch.tv/helix/chat/badges?broadcaster_id=" + user_id)
        except LookupError:
            raise
        except Exception as e:
            print("channel badges failed for", channel, ":", e)

    print("Joined", channel)
    if current_ws is not None:
        try:
            await current_ws.send(f"JOIN #{channel}")
        except Exception:
            pass   # connection is down; main() re-joins everything when it reconnects


async def cleanup():
    """Every minute, leave channels nobody has polled for a while."""
    while True:
        await asyncio.sleep(60)
        now = time.time()
        for channel in list(channels):   
            room = channels.get(channel)
            if room is None or now - room["last_seen"] < IDLE_SECONDS:
                continue
            del channels[channel]
            print("Left", channel)
            if current_ws is not None:
                try:
                    await current_ws.send(f"PART #{channel}")
                except Exception:
                    pass

def parse_emotes(emotes_tag):
    emotes = []
    if not emotes_tag:
        return []
    for slash_emote in emotes_tag.split("/"):
        emote_id, positions = slash_emote.split(":")
        for emote in positions.split(","):
           start, end = emote.split("-")
           emotes.append({
            "id":emote_id, "start":int(start), "end": int(end)
           })
    return sorted(emotes, key=lambda e: e["start"])

def split_message(text, emotes):
    parts = []
    pos = 0
    for e in emotes:
        # 1. text from the bookmark up to where this emote starts
        before = text[pos:e["start"]]
        if before:
            parts.append({"type": "text", "text": before})

        # 2. the emote itself (+1 because Twitch's end includes the last letter)
        name = text[e["start"]:e["end"] + 1]
        parts.append({"type": "emote", "id": e["id"], "name": name})

        # 3. move the bookmark to just after this emote
        pos = e["end"] + 1

    # 4. whatever is left after the last emote
    rest = text[pos:]
    if rest:
        parts.append({"type": "text", "text": rest})

    return parts

def hex_to_rgb(color): # #FF69B4
    r = int(color[1:3], 16)
    g = int(color[3:5], 16)
    b = int(color[5:7], 16)
    return r,g,b

def brightness(r,g,b):
    return (0.299*r  +  0.587*g  +  0.114*b)

def make_readable(color):
    if not color:
        return ""
    r,g,b = hex_to_rgb(color)
    while brightness(r,g,b) < 100:
        r = r + (255 - r) * 0.1
        g = g + (255 - g) * 0.1
        b = b + (255 - b) * 0.1
    r = round(r)
    g = round(g)
    b = round(b)
    return "#" + f"{r:02x}"+f"{g:02x}"+f"{b:02x}"


# ---------- the Twitch chat connection ----------

async def main():
    global next_id, current_ws
    await setup()
    while True:
        try:
            async with websockets.connect(TWITCH_URL) as ws:
                print("Connected!")
                await ws.send("PASS SCHMOOPIIE")
                await ws.send("NICK justinfan123")
                await ws.send("CAP REQ :twitch.tv/tags")
                current_ws = ws
                for channel in list(channels):   # re-join everything after a reconnect
                    await ws.send(f"JOIN #{channel}")

                async for frame in ws:
                    for line in frame.split("\r\n"):
                        if not line:
                            continue  
                        if line.startswith("PING"):
                            await ws.send("PONG :tmi.twitch.tv")
                            continue

                        result = pase_privmsg(line)
                        if result is None:
                            continue
                        room = channels.get(result["channel"])
                        if room is None:
                            continue   # a channel we already left

                        next_id += 1
                        result["id"] = next_id

                        badge_urls = []
                        for badge in result["badges"].split(","):
                            if badge in room["badges"]:       # channel's own badges first (custom sub/bits)
                                badge_urls.append(room["badges"][badge])
                            elif badge in global_badges:      # then the global ones (mod, vip, prime...)
                                badge_urls.append(global_badges[badge])
                        result["badge_urls"] = badge_urls
                        try:
                            result["parts"] = split_message(result["text"], parse_emotes(result["emotes"]))
                        except Exception as e:
                            print("emote parse failed:", e)
                            result["parts"] = [{"type": "text", "text": result["text"]}]
                        try:   
                            result["color"] = make_readable(result["color"])
                        except Exception:
                            pass
                        room["messages"].append(result)
                        if len(room["messages"]) > 100:
                            room["messages"].pop(0)
                        print(result["id"], f"[{result['channel']}]",
                              result["display-name"], ":", result["text"])
        except Exception as e:
            print("Disconnected:", e)
        current_ws = None
        print("Reconnecting in 5 seconds...")
        await asyncio.sleep(5)


async def run_standalone():
    await setup()
    await join(CHANNEL)
    await main()


if __name__ == "__main__":
    asyncio.run(run_standalone())
