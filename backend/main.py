"""
AeroPulse AI — FastAPI Backend & Installable PWA Server.
"""
import os
from datetime import date
from typing import Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .paths import get_base_dir, get_user_data_dir

load_dotenv(os.path.join(get_user_data_dir(), ".env"))

from .advisor import AdvisorService
from .knowledge import KnowledgeRetriever
from .predictor import FlightPredictor

BASE_DIR = get_base_dir()
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

app = FastAPI(
    title="AeroPulse AI API",
    description="Flight delay prediction, historical analytics, and RAG-powered travel advisor.",
    version="4.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize services once at startup
predictor = FlightPredictor()
retriever = KnowledgeRetriever()
advisor = AdvisorService(retriever)


class PredictRequest(BaseModel):
    airline: str = Field(..., min_length=2, max_length=3, examples=["DL"])
    origin: str = Field(..., min_length=3, max_length=3, examples=["ATL"])
    dest: str = Field(..., min_length=3, max_length=3, examples=["LAX"])
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2026-12-24"])
    time: str = Field(..., pattern=r"^\d{2}:\d{2}$", examples=["18:30"])


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: List[ChatMessage] = Field(default_factory=list)
    context: Optional[Dict] = None


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": "4.0.0",
        "model_loaded": predictor.model_loaded,
        "model_type": predictor.model_type,
        "model_error": predictor.load_error,
        "stats_loaded": predictor.stats_loaded,
        "dataset_flights": predictor.stats.get("summary", {}).get("total_flights", 0),
        "rag_docs": len(retriever.docs),
        "retrieval_mode": retriever.mode,
        "groq_configured": advisor.has_key(),
    }


@app.get("/api/options")
def get_options():
    return {
        "airlines": predictor.get_airlines(),
        "origins": predictor.get_airports("origin"),
        "destinations": predictor.get_airports("dest"),
        "today": date.today().isoformat(),
    }


@app.get("/api/analytics")
def get_analytics():
    if not predictor.stats_loaded:
        raise HTTPException(status_code=503, detail="Historical stats not loaded. Run scripts/precompute_stats.py.")
    return predictor.get_analytics()


@app.post("/api/predict")
def predict_flight(
    req: PredictRequest,
    x_groq_api_key: Optional[str] = Header(default=None, alias="X-Groq-Api-Key"),
):
    try:
        result = predictor.predict(
            airline=req.airline,
            origin=req.origin,
            dest=req.dest,
            date_str=req.date,
            time_str=req.time,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))

    advice = advisor.generate_advice(result, api_key_override=x_groq_api_key)
    result["rag_advice"] = advice
    return result


@app.post("/api/chat")
def chat_endpoint(
    req: ChatRequest,
    x_groq_api_key: Optional[str] = Header(default=None, alias="X-Groq-Api-Key"),
):
    history_dicts = [m.model_dump() for m in req.history]
    return advisor.chat(
        message=req.message,
        history=history_dicts,
        context=req.context,
        api_key_override=x_groq_api_key,
    )


# Serve static frontend assets
@app.get("/sw.js")
def service_worker():
    return FileResponse(
        os.path.join(FRONTEND_DIR, "sw.js"),
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/manifest.json")
def manifest():
    return FileResponse(
        os.path.join(FRONTEND_DIR, "manifest.json"),
        media_type="application/manifest+json",
    )


if os.path.isdir(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
