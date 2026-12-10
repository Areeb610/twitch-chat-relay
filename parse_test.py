def pase_privmsg (line: str):
    if(not " PRIVMSG " in line):
        return None
    tags_part, rest = line.split(" :",1)
    tags = {}
    for tags_names in tags_part.split(";"):
        key, value = tags_names.split("=",1)
        tags[key]=value
    tags["text"] = rest.split(":",1)[1]
    return tags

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



print(split_message("hi Kappa lol", parse_emotes("25:3-7")))
print(split_message("Kappa hi Kappa PogChamp", parse_emotes("25:0-4,9-13/88:15-22")))


line = "@badge-info=subscriber/1;badges=subscriber/0;client-nonce=a9362d32256549a98d6869e4ea05a87b;color=#FF69B4;display-name=sophieezahra;emotes=;first-msg=0;flags=;id=b7d507c5-3334-468a-be4a-354bb1190371;mod=0;returning-chatter=0;room-id=489361737;subscriber=1;tmi-sent-ts=1796665413221;turbo=0;user-id=1095946774;user-type= :sophieezahra!sophieezahra@sophieezahra.tmi.twitch.tv PRIVMSG #lexiemariex :calm tune being in top songs yo????"

result = pase_privmsg(line)
print(result)
print(pase_privmsg(line))                    # the full dict
print(pase_privmsg("PING :tmi.twitch.tv"))   # None


print(parse_emotes("25:0-4,9-13/88:15-22"))
print(parse_emotes(""))
print(parse_emotes("emotesv2_abc123:0-4"))
print(parse_emotes("25:12-16/88:0-7,18-25"))


print(hex_to_rgb("#FF69B4"))   # (255, 105, 180)
print(hex_to_rgb("#000000"))   # (0, 0, 0)
print(hex_to_rgb("#0000FF"))   # (0, 0, 255)


print(brightness(0, 0, 0))          # 0       black
print(brightness(255, 255, 255))    # 255.0   white
print(brightness(0, 0, 255))        # ~29     pure blue: very dark!
print(brightness(*hex_to_rgb("#FF69B4")))   # ~158  pink: fine


print(make_readable("#0000FF"))   # was 29 → lighter blue, roughly (86, 86, 255)
print(make_readable("#000000"))   # black → grey
print(make_readable("#FF69B4"))   # (255, 105, 180) — unchanged, already bright