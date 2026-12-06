from sqlalchemy.orm import Session
from app.db.models import AuditEvent


def log_event(db: Session, request_id: int, event_type: str, message: str, actor: str = "system", details: dict | None = None):
    event = AuditEvent(purchase_request_id=request_id, actor=actor, event_type=event_type, message=message, details=details or {})
    db.add(event)
    db.flush()
    return event
