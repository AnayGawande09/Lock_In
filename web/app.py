"""
LockIn Web: browser demo of LockIn for Google Cloud Run.

Serves the landing page + browser focus mode, and a small stateless JSON API
for the Gemini study assistant and context-aware quizzes. Document text lives
in the browser; each request sends only the excerpt it needs.
"""

import io
import json
import os
import random
import re
import time
from collections import defaultdict, deque

from flask import Flask, jsonify, request, send_from_directory

DEFAULT_MODEL = "gemini-3.8-flash"
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_DOC_CHARS = 60_000
RATE_LIMIT = 30          # Gemini calls per client
RATE_WINDOW = 60 * 10    # ...per 10 minutes

CHAT_SYSTEM_PROMPT = (
    "You are LockIn AI, an intelligent, helpful study companion embedded in the LockIn focus suite. "
    "Help the user study, summarize notes, solve problems, and remain focused. "
    "Keep responses clear, concise, structured, and friendly."
)

QUIZ_TYPES = ["RECALL", "CONCEPTUAL", "APPLICATION"]
QUIZ_TYPE_GUIDANCE = {
    "RECALL": "Create a RECALL question testing key facts, definitions, named algorithms, or components directly stated in the excerpt.",
    "CONCEPTUAL": (
        "Create a CONCEPTUAL UNDERSTANDING question testing WHY or HOW a concept works, its main purpose, "
        "cause-and-effect, or what would happen if a component were removed, grounded in the excerpt's explanation."
    ),
    "APPLICATION": (
        "Create an APPLICATION / REASONING question presenting a simple scenario, a 'what if X changes' prediction, "
        "or selecting the appropriate approach/behavior based strictly on the excerpt."
    ),
}

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

_calls = defaultdict(deque)


def _client_id() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or request.remote_addr or "unknown"


def _rate_limited() -> bool:
    now = time.time()
    q = _calls[_client_id()]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    return False


_client = None


def _gemini():
    # Keep one client alive: a temporary one is closed when garbage-collected mid-request.
    global _client
    if _client is None:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise ValueError("The server has no GEMINI_API_KEY configured.")
        from google import genai
        _client = genai.Client(api_key=key)
    return _client


def _model() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def _generate(contents: str, config):
    """generate_content with retries on Gemini's transient 503 'high demand' errors."""
    for attempt in range(3):
        try:
            return _gemini().models.generate_content(model=_model(), contents=contents, config=config)
        except Exception as e:
            if attempt == 2 or not ("503" in str(e) or "UNAVAILABLE" in str(e)):
                raise
            time.sleep(1.5 * (attempt + 1))


def _friendly_error(e: Exception) -> str:
    msg = str(e)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return "Gemini rate limit reached. Try again in a minute."
    if "API_KEY_INVALID" in msg or "403" in msg or "401" in msg:
        return "The server's Gemini API key is invalid."
    if isinstance(e, ValueError):
        return msg
    app.logger.exception("Gemini request failed")
    return "Gemini request failed. Please try again."


def _excerpt(text: str, limit: int, offset_hint: int = 0) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    start = (offset_hint * limit) % max(1, len(text) - limit)
    return text[start:start + limit]


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/healthz")
def healthz():
    return "ok"


@app.post("/api/extract")
def extract():
    """Turns an uploaded PDF / text file into plain text for the browser to hold."""
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="No file uploaded."), 400
    name = f.filename
    data = f.read()
    ext = os.path.splitext(name)[1].lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = [(p.extract_text() or "") for p in reader.pages[:200]]
            text = "\n\n".join(f"[Page {i + 1}]\n{t}" for i, t in enumerate(pages) if t.strip())
        elif ext in {".txt", ".md", ".py", ".json", ".csv"}:
            text = data.decode("utf-8", errors="ignore")
        else:
            return jsonify(error="Web demo supports PDF and text files. The Windows app also opens Office files and images."), 415
    except Exception:
        return jsonify(error="Could not read that file."), 422
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return jsonify(error="No readable text found (scanned PDFs aren't supported)."), 422
    return jsonify(name=name, text=text[:MAX_DOC_CHARS], truncated=len(text) > MAX_DOC_CHARS)


@app.post("/api/chat")
def chat():
    if _rate_limited():
        return jsonify(error="Too many requests. Take a breath and try again in a few minutes."), 429
    body = request.get_json(silent=True) or {}
    prompt = (body.get("prompt") or "").strip()[:4000]
    if not prompt:
        return jsonify(error="Empty message."), 400
    history = body.get("history") or []
    doc = _excerpt(body.get("doc") or "", 6000)

    parts = []
    for turn in history[-8:]:
        role = "User" if turn.get("role") == "user" else "Assistant"
        parts.append(f"{role}: {str(turn.get('text', ''))[:2000]}")
    content = ("\n".join(parts) + "\n\n" if parts else "") + f"User: {prompt}"
    if doc:
        content += f"\n\n[Active Document Excerpt]:\n{doc}"

    try:
        from google.genai import types
        resp = _generate(content, types.GenerateContentConfig(system_instruction=CHAT_SYSTEM_PROMPT))
        return jsonify(reply=resp.text or "")
    except Exception as e:
        return jsonify(error=_friendly_error(e)), 502


@app.post("/api/quiz")
def quiz():
    if _rate_limited():
        return jsonify(error="Too many requests."), 429
    body = request.get_json(silent=True) or {}
    doc = body.get("doc") or ""
    if len(doc.strip()) < 200:
        return jsonify(error="Add a study document with more text to get quizzes."), 400
    previous = [str(q)[:300] for q in (body.get("previous") or [])][-12:]
    q_type = body.get("type") if body.get("type") in QUIZ_TYPES else random.choice(QUIZ_TYPES)
    excerpt = _excerpt(doc, 5000, int(body.get("round") or 0))

    system_prompt = (
        "You are LockIn Quiz, a smart study comprehension assistant. "
        "Generate ONE 4-option multiple-choice question grounded EXCLUSIVELY in the provided study excerpt.\n"
        f"Target Question Type: {q_type}\n{QUIZ_TYPE_GUIDANCE[q_type]}\n"
        "Rules:\n"
        "1. NEVER ask meta-questions like document title, file name, author, or page number.\n"
        "2. NEVER use outside knowledge or unsupported assumptions.\n"
        "3. NEVER reveal the answer in the question wording.\n"
        "4. Make the 3 distractors realistic misunderstandings in the same domain.\n"
        "5. Do NOT repeat or paraphrase previous questions.\n"
        "6. The explanation must briefly explain WHY the answer is correct based on the document.\n"
        "7. If the excerpt lacks sufficient content, return {\"skip\": true}.\n"
        "Return valid JSON ONLY with keys: "
        "{\"skip\": false, \"question_type\": str, \"question\": str, "
        "\"options\": [str, str, str, str], \"correct_index\": int, \"explanation\": str}."
    )
    user_prompt = (
        "Previously asked questions:\n"
        + ("\n".join(f"- {q}" for q in previous) or "None yet.")
        + f"\n\nStudy excerpt:\n{excerpt}"
    )

    try:
        from google.genai import types
        resp = _generate(
            user_prompt,
            types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.7,
            ),
        )
        data = json.loads(resp.text or "{}")
    except json.JSONDecodeError:
        return jsonify(error="Gemini returned an unreadable quiz. Try again."), 502
    except Exception as e:
        return jsonify(error=_friendly_error(e)), 502

    options = data.get("options")
    idx = data.get("correct_index")
    if data.get("skip") or not isinstance(options, list) or len(options) != 4 or idx not in range(4):
        return jsonify(skip=True)
    return jsonify(
        question=str(data.get("question", "")),
        options=[str(o) for o in options],
        correct_index=idx,
        explanation=str(data.get("explanation", "")),
        question_type=str(data.get("question_type", q_type)),
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=True)
