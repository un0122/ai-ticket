import asyncio
from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from storage import now

api = FastAPI(title="模拟飞书")
messages = []
mode = "ok"


class Mode(BaseModel):
    mode: Literal["ok","fail","timeout"]


class Content(BaseModel):
    text: str = Field(min_length=1)


class Message(BaseModel):
    msg_type: Literal["text"]
    content: Content


@api.post("/mode")
async def set_mode(value: Mode):
    global mode
    mode = value.mode
    return {"mode":mode}


@api.get("/messages")
async def received():
    return messages


@api.post("/webhook")
async def receive(message: Message):
    selected = mode
    if selected == "fail":
        raise HTTPException(500,"模拟接收端异常")
    messages.append({"received_at":now(),**message.model_dump()})
    if selected == "timeout":
        await asyncio.sleep(30)
    return {"code":0,"msg":"success"}

