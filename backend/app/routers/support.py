"""Customer Support AI Agent & Ticket Management Router."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import SupportTicket, User
from ..schemas import SupportChatRequest
from ..security import require_roles
from ..services.ai.agent_orchestrator import dispatch_agent_event

router = APIRouter(prefix="/api/support", tags=["AI Customer Support"])


@router.post("/chat")
def support_chat(
    payload: SupportChatRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    res = dispatch_agent_event(
        db,
        "customer_support_message",
        {
            "customer_id": user.id,
            "order_id": payload.order_id,
            "message": payload.message,
            "create_ticket": payload.create_ticket,
            "request_refund": payload.request_refund,
            "subject": payload.subject,
        },
        actor_user_id=user.id,
    )
    db.commit()
    return {
        "reply": res.get("reply") or res.get("summary"),
        "execution_result": res.get("execution_result"),
        "ticket": res.get("ticket"),
        "approval_request_id": res.get("approval_request_id"),
    }


@router.get("/tickets")
def list_my_support_tickets(
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(SupportTicket)
        .where(SupportTicket.user_id == user.id)
        .order_by(SupportTicket.created_at.desc())
    ).all()
    return {
        "tickets": [
            {
                "id": t.id,
                "ticket_code": t.ticket_code,
                "order_id": t.order_id,
                "category": t.category,
                "subject": t.subject,
                "description": t.description,
                "ai_reply": t.ai_reply,
                "status": t.status,
                "escalated_approval_id": t.escalated_approval_id,
                "created_at": t.created_at.isoformat(),
            }
            for t in rows
        ]
    }
