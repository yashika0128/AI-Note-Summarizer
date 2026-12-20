# AI Study Note Summarizer & Automator

A lightweight full-stack web app that turns raw study notes or uploaded PDFs into structured summaries, key concepts, and action items using prompt engineering and the Gemini REST API.

## Tech Stack
- **Backend:** Python, Flask, `requests`, `python-dotenv`, `pypdf`
- **AI Integration:** Google Gemini REST API (structured prompt template + JSON parsing)
- **Frontend:** HTML, CSS, vanilla JavaScript (`fetch()` API & DOM manipulation)

## Features
- Summarize pasted study notes **or** extract and summarize text from PDF files (`pypdf`)
- Returns a structured 3-bullet summary, 3 key concepts/tags, and 1 suggested action item
- Safe API key management using environment variables (`.env`) with `.env.example` template
- API error handling with clear HTTP status codes
- One-click **Download as Markdown (`.md`)** export

## Run Locally
1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt