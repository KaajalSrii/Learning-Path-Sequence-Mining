"""JSON API: floating chatbot. Works with Gemini live or built-in FAQ fallback."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from app import chatbot, research_view, security

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.post("/chat")
def chat():
    cfg = current_app.config
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()
    if not message:
        return jsonify(error="Type a question first."), 400
    if len(message) > cfg["MAX_CHAT_CHARS"]:
        return jsonify(error=f"Keep questions under {cfg['MAX_CHAT_CHARS']} characters."), 400
    who = f"user{g.user['id']}" if g.user else f"ip{request.remote_addr}"
    if security.rate_limited(f"chat:{who}", cfg["CHAT_MAX_PER_MINUTE"], 60):
        return jsonify(error="You are sending messages too quickly. Wait a moment."), 429
    role = g.user["role"] if g.user else None
    history = [{"role": "user" if m.get("role") == "user" else "model", "text": str(m.get("text", ""))[:cfg["MAX_CHAT_CHARS"]]}
               for m in (data.get("history") or [])[-6:] if isinstance(m, dict)]
    if cfg["GEMINI_API_KEY"]:
        try:
            facts = research_view.facts_for_chat(current_app.extensions["research"])
            return jsonify(reply=chatbot.ask_gemini(cfg, history, message, role, facts, timeout=cfg.get("GEMINI_TIMEOUT", 180)), mode="live")
        except Exception as e:
            current_app.logger.warning("Gemini call failed (%s): %s", type(e).__name__, e)
            return jsonify(reply=chatbot.faq_answer(message, role), mode="faq",
                           notice="The live assistant is unavailable right now, so this answer comes from the built-in help.")
    return jsonify(reply=chatbot.faq_answer(message, role), mode="faq")
