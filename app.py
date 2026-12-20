import json
import os
import re

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from pypdf import PdfReader
from werkzeug.datastructures import FileStorage


load_dotenv()

app = Flask(__name__, static_folder=".", static_url_path="")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# Fast, cheap model that supports JSON output mode.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)
# Notes longer than this are truncated so requests stay small and fast.
MAX_NOTES_CHARS = 20_000
# Upload limits: keeps requests fast and blocks memory-hogging files.
MAX_PDF_MB = 15
MAX_PDF_BYTES = MAX_PDF_MB * 1024 * 1024
ALLOWED_PDF_MIME = "application/pdf"


# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------
def build_prompt(notes: str) -> str:
    """The structured prompt: role, task, exact JSON shape, and the notes.

    Keeping the output format in the prompt (plus response_mime_type below)
    is what makes the response reliably machine-parseable.
    """
    return f"""You are a study-notes assistant. Summarize the user's notes.

Return ONLY valid JSON (no markdown fences, no extra text) with exactly this shape:
{{
  "summary": ["bullet 1", "bullet 2", "bullet 3"],
  "tags": ["tag1", "tag2", "tag3"],
  "action_item": "one concrete suggested next action"
}}

Rules:
- "summary": exactly 3 short bullets covering the main points.
- "tags": exactly 3 key concepts, lowercase, 1-3 words each.
- "action_item": one sentence, actionable.

NOTES:
{notes}"""


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------
def extract_json(text: str) -> dict:
    """Gemini can occasionally wrap JSON in ```json fences despite the
    response MIME type, so strip them and grab the outermost JSON object."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in model response")
    return json.loads(cleaned[start : end + 1])


def normalize(result: dict) -> dict:
    """Coerce whatever the model returned into the exact shape the UI expects,
    so a slightly-off model answer never crashes the frontend."""
    summary = result.get("summary") or []
    if isinstance(summary, str):  # model sometimes returns a single string
        summary = [summary]
    tags = result.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    return {
        "summary": [str(s).strip() for s in summary[:3]],
        "tags": [str(t).strip().lower() for t in tags[:3]],
        "action_item": str(result.get("action_item", "")).strip(),
    }


# ---------------------------------------------------------------------------
# PDF upload handling
# ---------------------------------------------------------------------------
def extract_pdf_text(file: FileStorage) -> str:
    """Extract text from an uploaded PDF, page by page, with pypdf.

    Raises ValueError with a user-friendly message if the file is not a
    readable PDF. Scanned/image-only PDFs contain no extractable text, which
    is reported to the user rather than silently returning empty output.
    """
    try:
        reader = PdfReader(file)
    except Exception:
        raise ValueError("That file could not be read as a PDF. Is it a valid PDF?")

    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")  # skip a broken page instead of failing the upload
    text = "\n\n".join(pages).strip()

    if not text:
        raise ValueError(
            "No text could be read from this PDF. It may be a scan or image-only PDF, "
            "which this tool cannot read."
        )
    return text


def validate_pdf(file: FileStorage) -> None:
    """Reject anything that is not a real PDF before we try to read it."""
    if not file or not file.filename:
        raise ValueError("Please choose a PDF file to upload.")
    # Check both the declared type and the actual filename extension.
    if file.mimetype != ALLOWED_PDF_MIME or not file.filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are accepted.")
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size == 0:
        raise ValueError("That PDF file is empty.")
    if size > MAX_PDF_BYTES:
        raise ValueError(f"PDF is too large. Maximum size is {MAX_PDF_MB} MB.")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/summarize", methods=["POST"])
def summarize():
    # --- Input validation -------------------------------------------------
    if not GEMINI_API_KEY:
        return (
            jsonify({"error": "Server is missing GEMINI_API_KEY. Add it to your .env file."}),
            500,
        )

    notes = ""

    # A multipart/form-data upload means the user picked a PDF.
    if request.content_type and request.content_type.startswith("multipart/"):
        try:
            validate_pdf(request.files.get("pdf"))
            notes = extract_pdf_text(request.files["pdf"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        # Otherwise it is the regular pasted-text JSON flow.
        data = request.get_json(silent=True) or {}
        notes = (data.get("notes") or "").strip()
        if not notes:
            return jsonify({"error": "Please paste some notes or upload a PDF."}), 400

    if len(notes) > MAX_NOTES_CHARS:
        notes = notes[:MAX_NOTES_CHARS]

    # --- API request ------------------------------------------------------
    # `response_mime_type: application/json` is Gemini's JSON mode: it makes
    # the model answer with raw JSON instead of prose.
    payload = {
        "contents": [{"parts": [{"text": build_prompt(notes)}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
        },
    }
    try:
        response = requests.post(
            f"{GEMINI_URL}?key={GEMINI_API_KEY}",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=60,
        )
    except requests.RequestException:
        # Network problem, DNS failure, timeout, etc.
        return jsonify({"error": "Could not reach the AI service. Check your connection and try again."}), 502

    # --- Error handling by HTTP status code -------------------------------
    if response.status_code == 401 or response.status_code == 403:
        return jsonify({"error": "The API key was rejected. Double-check GEMINI_API_KEY in your .env file."}), 401
    if response.status_code == 429:
        return jsonify({"error": "Rate limit hit. Wait a moment and try again."}), 429
    if response.status_code != 200:
        return jsonify({"error": f"The AI service returned an error (HTTP {response.status_code})."}), 502

    # --- Parse the successful response ------------------------------------
    try:
        # candidates[0].content.parts[0].text is where Gemini puts its answer.
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        result = normalize(extract_json(text))
    except (KeyError, IndexError, ValueError, json.JSONDecodeError):
        return jsonify({"error": "The AI response was malformed. Please try again."}), 502

    return jsonify({"result": result})


# Flask's default 16 MB body limit backs up the 15 MB PDF check above.
app.config["MAX_CONTENT_LENGTH"] = MAX_PDF_BYTES + 1024 * 1024

if __name__ == "__main__":
    # `debug=True` gives auto-reload while developing; disable in production.
    app.run(host="127.0.0.1", port=5000, debug=True)
