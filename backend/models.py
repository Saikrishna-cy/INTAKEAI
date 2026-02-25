from pydantic import BaseModel
from typing import Optional, List, Dict, Any


class Message(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: List[Message] = []


class LeadData(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    intent: str = ""


class ChatResponse(BaseModel):
    response: str
    lead_captured: bool = False
    lead: Optional[Dict[str, Any]] = None


class BusinessConfig(BaseModel):
    business_name: str
    industry: str = "general"
    language: str = "English"
    greeting: str = ""
    services: List[str] = []
    faqs: Dict[str, str] = {}
    qualification_questions: List[str] = []
    calendar_url: str = ""
    notification_email: str = ""
    primary_color: str = "#2563eb"


class Lead(BaseModel):
    id: Optional[int] = None
    business_id: str
    name: str
    email: str
    phone: str = ""
    intent: str = ""
    conversation_count: int = 0
    created_at: Optional[str] = None
