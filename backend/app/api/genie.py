from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import User
from app.schemas import GenieMessage
from app.genie import run_genie_turn
import asyncio
import json

from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api/genie", tags=["genie"])


@router.post("/chat")
async def chat(body: GenieMessage, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not settings.gemini_api_key:
        raise HTTPException(503, "Genie is not configured: set GEMINI_API_KEY")
    return await run_genie_turn(body.text, body.history, user, db)


@router.post("/chat/stream")
async def chat_stream(body: GenieMessage, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not settings.gemini_api_key:
        raise HTTPException(503, "Genie is not configured: set GEMINI_API_KEY")

    result = await run_genie_turn(body.text, body.history, user, db)

    async def event_stream():
        for call in result.get("tool_calls", []):
            yield f"event: tool\ndata: {json.dumps({'name': call['name'], 'arguments': call['arguments']})}\n\n"
            await asyncio.sleep(0)
        words = str(result.get("reply", "")).split()
        chunk = ""
        for index, word in enumerate(words):
            chunk += (" " if chunk else "") + word
            if (index + 1) % 8 == 0 or index == len(words) - 1:
                yield f"event: text\ndata: {json.dumps({'text': chunk})}\n\n"
                chunk = ""
                await asyncio.sleep(0.05)
        yield f"event: done\ndata: {json.dumps({'requires_confirmation': result.get('requires_confirmation', False)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
