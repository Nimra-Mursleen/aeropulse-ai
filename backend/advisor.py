"""
RAG-powered Advisory Agent for AeroPulse AI.

Uses Groq (llama-3.3-70b-versatile) when an API key is available, and falls back
gracefully to an intelligent evidence-grounded local RAG synthesis engine so the
application always works out of the box even offline or without an API key.
"""
import json
import os
import re
from typing import Dict, List, Optional

from groq import Groq

from .knowledge import KnowledgeRetriever

RELEVANT_KEYWORDS = [
    "flight", "delay", "airline", "airport", "weather", "risk",
    "alternative", "recommendation", "why", "what", "how", "when",
    "carrier", "late", "cancel", "book", "time", "route", "best",
    "compensation", "rebooking", "rebook", "advice", "should", "better",
    "refund", "voucher", "hotel", "morning", "evening", "tip", "safe",
    "connection", "bag", "tsa", "security", "snow", "storm", "hour",
    "compare", "cheaper", "train", "drive", "insurance", "arrive",
]


def is_question_relevant(question: str) -> bool:
    q = question.lower().strip()
    if len(q) < 2:
        return False
    return any(kw in q for kw in RELEVANT_KEYWORDS)


PREFERRED_GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3-32b",
    "llama-3.3-70b-versatile",
]

NON_CHAT_TOKENS = ("whisper", "guard", "tts", "orpheus", "playai", "embed", "safeguard", "compound")


class AdvisorService:
    def __init__(self, retriever: KnowledgeRetriever):
        self.retriever = retriever
        self.default_api_key = os.getenv("GROQ_API_KEY") or None
        self.default_client = Groq(api_key=self.default_api_key) if self.default_api_key else None
        self.active_model: Optional[str] = os.getenv("GROQ_MODEL") or None

    def _get_client(self, override_key: Optional[str] = None) -> Optional[Groq]:
        key = (override_key or "").strip()
        if key:
            return Groq(api_key=key)
        return self.default_client

    def _candidate_models(self, client: Groq) -> List[str]:
        candidates: List[str] = []
        if self.active_model:
            candidates.append(self.active_model)
        for m in PREFERRED_GROQ_MODELS:
            if m not in candidates:
                candidates.append(m)
        try:
            live = [
                m.id for m in client.models.list().data
                if m.id and not any(tok in m.id.lower() for tok in NON_CHAT_TOKENS)
            ]
            # Prefer larger / newer active models first
            for pref in PREFERRED_GROQ_MODELS:
                if pref in live and pref not in candidates:
                    candidates.insert(0, pref)
            for mid in sorted(live):
                if mid not in candidates:
                    candidates.append(mid)
            # Only keep IDs that actually exist on this Groq account
            if live:
                candidates = [c for c in candidates if c in live]
        except Exception:
            pass
        return candidates or list(PREFERRED_GROQ_MODELS)

    def _call_groq(self, client: Groq, messages: List[Dict], temperature: float, max_tokens: int):
        last_err = None
        for model_id in self._candidate_models(client)[:5]:
            try:
                resp = client.chat.completions.create(
                    messages=messages,
                    model=model_id,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                self.active_model = model_id
                return resp, model_id
            except Exception as e:
                last_err = e
                if "NotFound" in type(e).__name__ or "model_not_found" in str(e) or "decommissioned" in str(e):
                    continue
                raise
        raise last_err if last_err else RuntimeError("No active Groq chat model available")

    def has_key(self) -> bool:
        return bool(self.default_api_key)

    def _extract_json(self, text: str) -> Optional[Dict]:
        text = text.strip()
        # Strip accidental markdown fences
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    return None
        return None

    def _build_local_advice(self, prediction: Dict, docs: List[Dict]) -> Dict:
        flight = prediction["flight"]
        prob = prediction["probability"]
        risk = prediction["prediction"]
        top_factors = prediction["delay_breakdown"][:3]
        best_time = prediction.get("best_time", {})
        best_airline = prediction["airline_comparison"][0] if prediction.get("airline_comparison") else None
        route_stats = prediction.get("route_stats")

        # Build concise grounded interpretation
        if risk == "HIGH RISK":
            tone = (
                f"This {flight['airline_name']} flight from {flight['origin']['code']} to {flight['dest']['code']} "
                f"carries an elevated {prob:.1f}% predicted delay probability."
            )
        elif risk == "MODERATE RISK":
            tone = (
                f"This {flight['airline_name']} flight from {flight['origin']['code']} to {flight['dest']['code']} "
                f"shows a moderate {prob:.1f}% delay probability, meaning noticeable schedule variance is possible."
            )
        else:
            tone = (
                f"This {flight['airline_name']} flight from {flight['origin']['code']} to {flight['dest']['code']} "
                f"has a favorable {prob:.1f}% delay probability and is expected to depart near schedule."
            )

        lead_factor = top_factors[0]["label"] if top_factors else "historical congestion"
        lead_min = top_factors[0]["avg_minutes"] if top_factors else 0
        route_note = ""
        if route_stats:
            route_note = (
                f" Historically, this route sees delays on {route_stats['delay_rate']:.1f}% of "
                f"{route_stats['flights']:,} recorded flights."
            )

        timing_note = ""
        if best_time and best_time["probability"] + 5 < prob:
            timing_note = (
                f" Switching to a {best_time['time']} departure lowers the model estimate to "
                f"{best_time['probability']:.1f}%."
            )

        interpretation = (
            f"{tone} The largest historical contributor when delayed is {lead_factor} "
            f"(~{lead_min:.1f} min avg).{route_note}{timing_note}"
        )

        key_factors = [
            f"{item['label']}: {item['avg_minutes']:.1f} min avg when delayed"
            for item in top_factors
        ]

        tips = []
        if best_time and best_time["probability"] + 3 < prob:
            tips.append(f"Consider flying around {best_time['time']} ({best_time['probability']:.1f}% risk).")
        if best_airline and best_airline["code"] != flight["airline"] and best_airline["probability"] + 3 < prob:
            tips.append(
                f"Compare {best_airline['name']} ({best_airline['code']}) on this route "
                f"({best_airline['probability']:.1f}% risk)."
            )
        if flight["distance_miles"] and flight["distance_miles"] < 300:
            tips.append("Under 480 km: rail or road travel may be a reliable backup if disruptions spike.")
        # Pull 1-2 grounded bullet tips from top retrieved doc
        for doc in docs[:2]:
            for line in doc["content"].splitlines():
                line = line.strip()
                if line.startswith("- ") and len(tips) < 4:
                    tips.append(line[2:].rstrip("."))

        return {
            "risk_interpretation": interpretation,
            "key_factors": key_factors,
            "tips": tips[:4],
            "provider": "local_rag",
            "provider_label": "Travel Advisor",
        }

    def generate_advice(self, prediction: Dict, api_key_override: Optional[str] = None) -> Dict:
        flight = prediction["flight"]
        historical_reasons = prediction["historical_reasons"]
        primary_delay_type = historical_reasons[0].split("(")[0].strip().lower() if historical_reasons else "flight delay"

        rag_query = (
            f"flight delay {primary_delay_type} advice prevention mitigation "
            f"{flight['origin']['code']} {flight['dest']['code']} time {flight['time']} airline travel tips"
        )
        docs = self.retriever.retrieve(rag_query, k=3)
        rag_context = "\n\n".join([f"[{d['title']}]\n{d['content']}" for d in docs])

        client = self._get_client(api_key_override)
        if client is not None:
            system_prompt = (
                "You are AeroPulse AI, an expert aviation travel advisor with access to "
                "ML delay predictions, historical airline performance data, and aviation domain knowledge. "
                "Give crisp, practical, evidence-grounded advice. Never invent statistics."
            )
            user_prompt = f"""Analyze this flight and return STRICT JSON only:

=== FLIGHT DETAILS ===
Airline: {flight['airline_name']} ({flight['airline']})
Route: {flight['origin']['code']} ({flight['origin']['city']}) -> {flight['dest']['code']} ({flight['dest']['city']})
Date: {flight['date']} at {flight['time']}
Distance: {round(flight['distance_miles'] * 1.60934)} km

=== ML PREDICTION ===
Delay Probability: {prediction['probability']:.1f}%
Risk Level: {prediction['prediction']}
Lowest-risk departure slot same day: {prediction['best_time']['time']} ({prediction['best_time']['probability']:.1f}%)

=== HISTORICAL DATA ===
Top Delay Contributors: {", ".join(historical_reasons)}

=== DOMAIN KNOWLEDGE ===
{rag_context}

Return STRICT JSON with NO markdown fences:
{{
  "risk_interpretation": "2-3 concise sentences explaining the risk level and practical impact.",
  "key_factors": ["short factor 1", "short factor 2", "short factor 3"],
  "tips": ["actionable tip 1", "actionable tip 2", "actionable tip 3"]
}}"""
            try:
                resp, used_model = self._call_groq(
                    client,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.3,
                    max_tokens=700,
                )
                raw = resp.choices[0].message.content or ""
                parsed = self._extract_json(raw)
                if parsed and "risk_interpretation" in parsed:
                    return {
                        "risk_interpretation": parsed.get("risk_interpretation", ""),
                        "key_factors": parsed.get("key_factors", []),
                        "tips": parsed.get("tips", []),
                        "provider": "groq",
                        "provider_label": "AI Advisor",
                        "model_used": used_model,
                        "sources": [{"id": d["id"], "title": d["title"]} for d in docs],
                        "retrieval_mode": self.retriever.mode,
                    }
            except Exception as e:
                fallback = self._build_local_advice(prediction, docs)
                fallback["note"] = "Using built-in travel advisor fallback."
                fallback["sources"] = [{"id": d["id"], "title": d["title"]} for d in docs]
                fallback["retrieval_mode"] = self.retriever.mode
                return fallback

        local = self._build_local_advice(prediction, docs)
        local["sources"] = [{"id": d["id"], "title": d["title"]} for d in docs]
        local["retrieval_mode"] = self.retriever.mode
        return local

    def _local_chat_answer(self, message: str, context: Optional[Dict], docs: List[Dict]) -> str:
        msg_l = message.lower()
        lines = []

        if context and "flight" in context:
            f = context["flight"]
            if isinstance(f, dict):
                route_desc = f"{f.get('airline_name', f.get('airline'))} {f['origin']['code']}→{f['dest']['code']}"
                prob = context.get("probability", context.get("confidence", ""))
                best_t = context.get("best_time")
                if any(w in msg_l for w in ["when", "time", "earlier", "morning", "evening", "hour", "slot"]):
                    if best_t:
                        lines.append(
                            f"For **{route_desc}**, your selected time has a **{prob}%** delay risk. "
                            f"The lowest-risk departure slot on that date is **{best_t['time']}** "
                            f"(**{best_t['probability']}%**)."
                        )
                elif any(w in msg_l for w in ["airline", "carrier", "alternative", "other", "better"]):
                    alts = context.get("airline_comparison", [])[:3]
                    if alts:
                        alt_str = ", ".join(
                            f"{a['name']} ({a['probability']}%)" for a in alts
                        )
                        lines.append(f"Lowest-risk carriers modeled on this route: **{alt_str}**.")
                elif any(w in msg_l for w in ["why", "reason", "cause", "factor", "risk"]):
                    reasons = context.get("historical_reasons", [])
                    if reasons:
                        lines.append(
                            f"For **{route_desc}** ({prob}% risk), top historical delay contributors are: "
                            + ", ".join(f"**{r}**" for r in reasons[:3]) + "."
                        )

        if docs:
            top = docs[0]
            # Keep excerpt compact and helpful
            excerpt_lines = [ln.strip() for ln in top["content"].splitlines() if ln.strip()][:5]
            lines.append(f"**{top['title']}**\n" + "\n".join(excerpt_lines))

        if not lines:
            return "Please analyze a flight first or ask about delay causes, best times to fly, airlines, or passenger rights."
        return "\n\n".join(lines)

    def chat(
        self,
        message: str,
        history: List[Dict],
        context: Optional[Dict],
        api_key_override: Optional[str] = None,
    ) -> Dict:
        if not is_question_relevant(message):
            return {
                "reply": (
                    "I specialize in flight delays, routes, timing, airlines, and passenger rights. "
                    "Try asking why this flight is risky, the best departure hour, or compensation rules."
                ),
                "provider": "filter",
                "provider_label": "AeroPulse Assistant",
                "sources": [],
            }

        docs = self.retriever.retrieve(message, k=3)
        sources = [{"id": d["id"], "title": d["title"]} for d in docs]
        rag_context = "\n\n".join([f"[{d['title']}]\n{d['content']}" for d in docs])

        client = self._get_client(api_key_override)
        if client is not None:
            compact_ctx = json.dumps(context, indent=2) if context else "No flight currently selected."
            system_msg = {
                "role": "system",
                "content": (
                    "You are AeroPulse AI, a concise, helpful aviation travel assistant.\n\n"
                    f"Active Flight Analysis:\n{compact_ctx}\n\n"
                    f"Domain Knowledge:\n{rag_context}\n\n"
                    "Answer clearly in 2-5 short sentences or concise bullets, grounded only in the context above."
                ),
            }
            safe_history = [
                {"role": m["role"], "content": m["content"]}
                for m in history[-8:]
                if m.get("role") in ("user", "assistant") and m.get("content")
            ]
            try:
                resp, used_model = self._call_groq(
                    client,
                    messages=[system_msg, *safe_history, {"role": "user", "content": message}],
                    temperature=0.4,
                    max_tokens=550,
                )
                return {
                    "reply": resp.choices[0].message.content,
                    "provider": "groq",
                    "provider_label": "AI Advisor",
                    "model_used": used_model,
                    "sources": sources,
                }
            except Exception as e:
                reply = self._local_chat_answer(message, context, docs)
                return {
                    "reply": reply,
                    "provider": "local_rag",
                    "provider_label": "Travel Advisor",
                    "sources": sources,
                }

        return {
            "reply": self._local_chat_answer(message, context, docs),
            "provider": "local_rag",
            "provider_label": "Local RAG Engine",
            "sources": sources,
        }
