"""
Greetly Backend — FastAPI
Run: uvicorn main:app --reload --port 8000
"""
import os
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional

from models import ChatRequest, ChatResponse, BusinessConfig
from chat_engine import ChatEngine
from database import Database
from demo_configs import DEMO_CONFIGS

app = FastAPI(title="Greetly API", version="1.0.0", description="AI intake agent backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = Database()


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


# ── Businesses ────────────────────────────────────────────────────────────────

@app.get("/api/businesses")
def list_businesses():
    """Returns all available business IDs (demo + custom)."""
    return {"businesses": list(DEMO_CONFIGS.keys())}


# ── Config ────────────────────────────────────────────────────────────────────

@app.get("/api/config/{business_id}")
def get_config(business_id: str):
    if business_id in DEMO_CONFIGS:
        return DEMO_CONFIGS[business_id]
    config = db.get_config(business_id)
    if not config:
        raise HTTPException(status_code=404, detail=f"Business '{business_id}' not found.")
    return config


@app.post("/api/config/{business_id}")
def save_config(business_id: str, config: BusinessConfig):
    db.save_config(business_id, config.model_dump())
    embed_snippet = (
        f'<script src="https://greetly.io/widget.js" '
        f'data-business-id="{business_id}" async></script>'
    )
    return {
        "status": "saved",
        "business_id": business_id,
        "embed_snippet": embed_snippet,
    }


# ── Chat ──────────────────────────────────────────────────────────────────────

@app.post("/api/chat/{business_id}", response_model=ChatResponse)
async def chat(business_id: str, request: ChatRequest):
    """Main chat endpoint. Called by the widget on every message."""
    # Load config
    if business_id in DEMO_CONFIGS:
        config = DEMO_CONFIGS[business_id]
    else:
        config = db.get_config(business_id)
        if not config:
            raise HTTPException(status_code=404, detail=f"Business '{business_id}' not found.")

    # Run AI
    engine = ChatEngine(config)
    messages = [m.model_dump() for m in request.messages]
    response_text, lead = await engine.get_response(messages)

    # Persist lead
    lead_data = None
    if lead:
        lead_data = db.save_lead(business_id, lead)

    return ChatResponse(
        response=response_text,
        lead_captured=lead is not None,
        lead=lead_data,
    )


# ── Leads ─────────────────────────────────────────────────────────────────────

@app.get("/api/leads/{business_id}")
def get_leads(business_id: str):
    leads = db.get_leads(business_id)
    stats = db.get_stats(business_id)
    return {"leads": leads, "stats": stats}


@app.delete("/api/leads/{business_id}/{lead_id}")
def delete_lead(business_id: str, lead_id: int):
    db.delete_lead(lead_id)
    return {"status": "deleted", "lead_id": lead_id}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
