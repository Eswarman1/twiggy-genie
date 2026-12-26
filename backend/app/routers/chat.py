import asyncio
import json
from typing import Optional
from uuid import uuid4
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.security import decode_access_token, get_current_user
from app.db.database import SessionLocal, get_db
from app.models.entities import ChatMessage, User
from app.services import commerce_service
from app.agent.genie_agent import run_genie_turn, run_genie_turn_stream
router = APIRouter(prefix="/api", tags=["chat"])
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
@router.post("/chat")
async def chat_once(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = payload.session_id or str(uuid4())
    res = await run_genie_turn(db, current_user, sid, payload.message)
    res["session_id"] = sid
    return res
@router.post("/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = payload.session_id or str(uuid4())
    async def event_generator():
        yield f"data: {json.dumps({'type': 'session', 'session_id': sid})}\n\n"
        async for ev in run_genie_turn_stream(db, current_user, sid, payload.message):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
@router.get("/chat/history")
def chat_history(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == current_user.id, ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return {
        "session_id": session_id,
        "messages": [
            {
                "id": r.id,
                "role": r.role,
                "content": r.content,
                "tool_trace": r.tool_trace or [],
                "created_at": r.created_at.isoformat() + "Z",
            }
            for r in rows
        ],
    }
@router.get("/orders/stream/live")
async def stream_live_orders(token: str = Query(...)):
    """G3: Real-time SSE stream pushing live order status changes to UI/chat."""
    user_id = decode_access_token(token)
    async def order_events():
        last_snapshot = None
        for _ in range(180):  # up to ~10 minutes per connection
            db = SessionLocal()
            try:
                user = db.query(User).filter(User.id == user_id).first()
                if not user:
                    break
                orders = commerce_service.list_orders(db, user)
            finally:
                db.close()
            snapshot = json.dumps([(o["order_id"], o["status"]) for o in orders])
            if snapshot != last_snapshot:
                last_snapshot = snapshot
                yield f"data: {json.dumps({'type': 'orders', 'orders': orders})}\n\n"
            await asyncio.sleep(3)
    return StreamingResponse(
        order_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )