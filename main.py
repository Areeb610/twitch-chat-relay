from fastapi import FastAPI, HTTPException
import listener
from contextlib import asynccontextmanager
import asyncio
from fastapi.responses import FileResponse


@asynccontextmanager
async def lifespan(app):
    # code here runs when the server STARTS
    chat_task = asyncio.create_task(listener.main())
    cleanup_task = asyncio.create_task(listener.cleanup())
    yield
    # code here runs when the server STOPS
    chat_task.cancel()
    cleanup_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/messages")
async def get_messages(channel: str, since: int = 0):
    channel = channel.strip().lower().lstrip("#")
    try:
        await listener.join(channel)   # no-op if we're already in it
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))

    new_messages = []
    room = listener.channels.get(channel)
    if room is not None:
        for msg in room["messages"]:
            if msg["id"] > since:
                new_messages.append(msg)
    return {"boot": listener.boot_id, "messages": new_messages}
