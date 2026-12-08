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


line = "@badge-info=subscriber/1;badges=subscriber/0;client-nonce=a9362d32256549a98d6869e4ea05a87b;color=#FF69B4;display-name=sophieezahra;emotes=;first-msg=0;flags=;id=b7d507c5-3334-468a-be4a-354bb1190371;mod=0;returning-chatter=0;room-id=489361737;subscriber=1;tmi-sent-ts=1796665413221;turbo=0;user-id=1095946774;user-type= :sophieezahra!sophieezahra@sophieezahra.tmi.twitch.tv PRIVMSG #lexiemariex :calm tune being in top songs yo????"

result = pase_privmsg(line)
print(result)
print(pase_privmsg(line))                    # the full dict
print(pase_privmsg("PING :tmi.twitch.tv"))   # None