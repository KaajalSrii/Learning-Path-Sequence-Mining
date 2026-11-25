"""
Floating-assistant backend powered by Google Gemini via google-genai SDK.
Live mode calls Gemini through the SERVER using GEMINI_API_KEY and configurable GEMINI_MODEL.
The key is stored only in the server environment (or local .env), never exposed to the client.
Maintains conversational context across multi-turn exchanges.
Without a key, or if the Gemini call fails, it gracefully falls back to a rule-based FAQ.
It never reads user records, so it cannot leak them.
"""
from __future__ import annotations

import logging
import re
import time

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

logger = logging.getLogger(__name__)

FAQ = [
    (("register", "sign up", "create account", "account"),
     "To register, choose Register in the top bar, pick your role (student, teacher or institution), enter your name, email and a password with at least 8 characters including a letter and a digit. Administrator accounts are created by the system owner, not through the form."),
    (("log in", "login", "sign in", "password", "logout", "log out"),
     "Use Log in with your email and password. After five failed attempts in ten minutes the login pauses for a while. Use Log out in the sidebar when you finish."),
    (("course", "module", "catalogue", "catalog", "enrol", "enroll"),
     "The catalogue contains the seven anonymised OULAD modules (AAA to GGG). Students open Courses, choose a module and select Enrol. Module names are anonymised in the dataset, so only the codes are shown."),
    (("recommend", "next course", "learning path", "pathway", "sequence", "discovery"),
     "Learning Path Discovery shows module sequences mined from historical OULAD learners. A next-module suggestion appears only when enough past learners completed your earlier module and went on to the next one. Otherwise the page says the evidence is insufficient and shows the popularity ranking, clearly labelled as not a sequence recommendation."),
    (("support",),
     "Support is how many historical learners followed a sequence, shown as a count and a share of the eligible learners. A small count means weak evidence."),
    (("confidence",),
     "Confidence is the share of learners who followed the sequence and then completed the final module (Pass or Distinction). Learners with unknown outcomes are left out."),
    (("lift",),
     "Lift compares a sequence's completion rate with the average completion rate in the same group. A lift above 1 means completion was more common than average after that sequence. It is an association in past data, not proof that the sequence causes completion."),
    (("withdraw", "dropout", "drop out"),
     "Withdrawal association is the share of learners who withdrew from the final module after the sequence, compared with the average withdrawal share. Failing is counted separately and is not treated as withdrawal."),
    (("popular",),
     "The popularity ranking orders modules by how many different learners enrolled. It is the baseline the sequence results are compared with. A popular module is not necessarily one that leads to completion."),
    (("certificate",),
     "A platform certificate is issued when you complete every lesson and submit every assignment of a module. It is issued by this platform and is not an Open University certificate. Find it under My learning."),
    (("badge", "achievement"),
     "Badges are awarded for platform milestones such as your first enrolment, first lesson, first submission, completing a module and completing three modules. See them under My learning."),
    (("assignment", "submit", "deadline", "grade", "feedback"),
     "Open a module you are enrolled in, choose an assignment and submit text and an optional file before the deadline. Your teacher grades it and leaves feedback on the same page."),
    (("progress",),
     "Progress counts completed lessons plus submitted assignments out of all lessons and assignments in the module."),
    (("upload", "video", "material"),
     "Teachers upload videos (mp4, webm) and materials (pdf, pptx, docx, zip, txt, csv, png, jpg) from Manage content. Files are checked for type and size."),
    (("oulad", "dataset", "anonymis", "anonymiz", "research"),
     "The research results come from the Open University Learning Analytics Dataset (OULAD), a public anonymised dataset. Platform activity never changes those results."),
    (("privacy", "data", "private"),
     "You can see only your own records. Teachers see learners in their modules, institutions see their own members, and research pages show aggregated historical results only."),
]
ROLE_TIPS = {
    "student": " Tip: open Learning Path Discovery from the sidebar to see mined sequences.",
    "teacher": " Tip: Sequence Analytics shows the research results alongside your module management.",
    "institution": " Tip: Learning Path Insights summarises the research for curriculum planning.",
    "admin": " Tip: Research Engine Analytics shows how the results were produced.",
}
DEFAULT = ("I can help with registering, logging in, courses, learning-path recommendations, support, confidence, lift, "
           "withdrawal association, certificates, badges, assignments and progress. Try asking about one of those.")


def faq_answer(message: str, role: str | None) -> str:
    text = message.lower()
    best, score = None, 0
    for keys, answer in FAQ:
        s = sum(1 for k in keys if re.search(r"\b" + re.escape(k), text))
        if s > score:
            best, score = answer, s
    return (best + ROLE_TIPS.get(role or "", "")) if best else DEFAULT


def system_prompt(role: str | None, facts: str) -> str:
    return (
        "You are the intelligent, polite, and helpful conversational AI assistant for the "
        "Learning Path Sequence Mining for Capacity Building platform.\n"
        "Your role and guidelines:\n"
        "1. Dynamic assistance: Answer user queries conversationally, accurately, and concisely, "
        "retaining context across dialogue turns.\n"
        "2. Platform scope: You help with registration, authentication, courses (the seven anonymised "
        "OULAD modules: AAA, BBB, CCC, DDD, EEE, FFF, GGG), learning-path recommendations, sequence mining "
        "metrics (support, confidence, lift, withdrawal association, popularity baseline), certificates, "
        "badges, assignments, student progress, teacher content uploads, and institutional analytics.\n"
        "3. Research grounding: All recommendations and sequence insights are based on historical associations "
        "from the Open University Learning Analytics Dataset (OULAD). Always present them as mined statistical "
        "associations in past data, never as causal guarantees or deterministic rules.\n"
        "4. Strict privacy & boundaries: You have NO access to any user's personal records, grades, passwords, "
        "or private information. Never claim to have or access private data. If requested for private personal data "
        "or to bypass platform permissions, politely refuse.\n"
        f"5. Visitor role: The current user's role on the platform is '{role or 'visitor'}'. Tailor advice appropriately.\n"
        f"6. Public research summary context: {facts}\n"
        "Keep your answers helpful, friendly, and directly relevant to the user's questions."
    )


def ask_gemini(cfg: dict, history: list[dict], message: str, role: str | None, facts: str, timeout: int | float | None = None) -> str:
    api_key = str(cfg.get("GEMINI_API_KEY", "")).strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured")

    model_name = str(cfg.get("GEMINI_MODEL") or "gemini-3.8-flash").strip()
    max_chars = int(cfg.get("MAX_CHAT_CHARS", 500))
    timeout_sec = float(timeout if timeout is not None else cfg.get("GEMINI_TIMEOUT", 180))
    # google.genai types.HttpOptions specifies timeout in milliseconds (e.g. 180s -> 180,000ms).
    timeout_ms = int(timeout_sec * 1000) if timeout_sec < 1000 else int(timeout_sec)

    # Standard Google Gemini API client (not Vertex AI)
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )

    # Format previous turns to preserve conversation context
    contents_history: list[types.Content] = []
    for m in history:
        r = "user" if m.get("role") == "user" else "model"
        t = str(m.get("text", "")).strip()
        if t:
            contents_history.append(
                types.Content(
                    role=r,
                    parts=[types.Part.from_text(text=t[:max_chars])],
                )
            )

    # Conversation history must start with a user message
    while contents_history and contents_history[0].role != "user":
        contents_history.pop(0)

    # Prior history before send_message should end with a model turn
    while contents_history and contents_history[-1].role == "user":
        contents_history.pop()

    config = types.GenerateContentConfig(
        system_instruction=system_prompt(role, facts),
        max_output_tokens=600,
        temperature=0.7,
    )

    try:
        return _gemini_call(client, model_name, config, contents_history, message)
    except genai_errors.ServerError as e:
        if getattr(e, "code", None) == 503:
            logger.warning("Gemini 503 on first attempt, retrying once after delay...")
            time.sleep(2)
            return _gemini_call(client, model_name, config, contents_history, message)
        raise


def _gemini_call(
    client: genai.Client,
    model_name: str,
    config: types.GenerateContentConfig,
    contents_history: list[types.Content],
    message: str,
) -> str:
    """Make a single Gemini chat request. Raises on any error."""
    chat = client.chats.create(
        model=model_name,
        config=config,
        history=contents_history if contents_history else None,
    )
    response = chat.send_message(message)
    reply_text = (response.text or "").strip()
    if not reply_text:
        raise ValueError("Empty response received from Gemini model")
    return reply_text
