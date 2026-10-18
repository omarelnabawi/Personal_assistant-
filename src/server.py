import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# -------------------------------------

from core import ask, new_conversation, finish_conversation
from helper import logger

# -------------------------------------

WEB_DIR = Path(__file__).resolve().parent / "web"

# الـ state واحد ومشترك، فنمنع طلبين يعدّلوا عليه في نفس الوقت
# (مثلًا كتابة رسالة أثناء مكالمة صوتية)
agent_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    # عند إيقاف السيرفر: احفظ الذاكرة طويلة المدى
    logger.info("Server shutting down, saving conversation memory...")
    finish_conversation()


app = FastAPI(lifespan=lifespan)


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str


# def عادية مش async: ask() بتحجب (بتستنى الموديل)،
# وFastAPI بيشغّلها في thread pool فالسيرفر مش بيتعلّق
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    text = req.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Empty message")

    try:
        with agent_lock:
            reply = ask(text)
    except Exception as e:
        logger.error(f"[/chat] agent failed: {e}")
        raise HTTPException(status_code=500, detail="Agent error")

    return ChatResponse(reply=reply if isinstance(reply, str) else str(reply))


@app.post("/new_chat")
def new_chat():
    try:
        with agent_lock:
            new_conversation()
    except Exception as e:
        logger.error(f"[/new_chat] failed: {e}")
        raise HTTPException(status_code=500, detail="Could not start a new conversation")
    return {"status": "ok"}


# لازم يكون آخر سطر: الـ mount على "/" بياخد أي مسار مش متعرّف قبله
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
