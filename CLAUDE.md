# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Tender AI System - A web application for extracting information from tender documents (PDFs), processing Bill of Quantities (BOQ), generating technical specifications, and sending vendor emails. Uses Google Gemini (LLM) for AI operations.

## Project Structure

```
C:\Akshat\latest\
├── frontend/           # React + Vite frontend (port 5173)
├── backend/            # Node.js Express server + Python bridge
│   ├── server.js      # Express API server
│   └── python/
│       └── bridge.py  # JSON stdin/stdout bridge to Python
├── LLMUtils/           # Python LLM utilities
│   ├── BOQProcessor.py
│   ├── EmailDescriptionBuilder.py
│   ├── EmailSender.py
│   └── PromptClass.py
├── TenderExtraction/   # Tender document extraction agent
│   └── extraction.py
├── TenderQA/           # Q&A system using langchain
│   └── QA.py
├── Technical specifications/  # Technical spec extraction (Streamlit app)
├── venv/               # Python virtual environment
├── requirements.txt    # Python dependencies
└── .env               # Environment variables (GOOGLE_API_KEY, SMTP credentials)
```

## Commands

### Frontend (React + Vite)
```bash
cd frontend
npm install    # First time only
npm run dev    # Starts on http://localhost:5173
npm run build  # Production build
npm run lint   # ESLint check
```

### Backend (Node.js + Express)
```bash
cd backend
npm install    # First time only
npm run dev    # or: node server.js - starts on http://localhost:5000
```

### Python Tests
```bash
python test_boq_parsing.py                    # Run BOQ parsing tests
python test_extraction_end_to_end.py          # End-to-end extraction tests
python test_techspec_fixes.py                 # Tech spec tests
```

### Python Streamlit App (Technical Specifications)
```bash
cd "Technical specifications"
pip install streamlit  # First time
streamlit run app.py
```

## Architecture

### Node.js ↔ Python Communication
The server (`backend/server.js`) spawns a Python child process running `bridge.py`. Communication happens via JSON over stdin/stdout:

1. Server sends: `{"command": "extract_boq", "file_paths": [...]}`
2. Bridge processes and returns: `{"success": true, "result": {...}}`
3. Timeout: 10 minutes (600000ms) per request

### API Routes

| Endpoint | Command | Description |
|----------|---------|-------------|
| `POST /api/upload` | - | Upload PDF/xlsx files |
| `POST /api/process` | `process_documents` | Load & vectorize files for Q&A |
| `POST /api/qa` | `qa` | Ask questions about processed docs |
| `POST /api/extract` | `extract` | Full tender summary |
| `POST /api/extract-boq` | `extract_boq` | BOQ extraction + grouping |
| `POST /api/generate-email` | `generate_email` | Generate vendor email |
| `POST /api/send-email` | `send_email` | Send email via SMTP |
| `POST /api/tech-spec/detect` | `techspec_detect` | Detect equipment types in PDF |
| `POST /api/tech-spec/extract` | `techspec_extract` | Extract tech spec for equipment |
| `POST /api/tech-spec/refine` | `techspec_refine` | Refine extracted spec |

### Python Modules

- **LLMUtils**: Contains `GeminiConfig` in `LLMConfigs.py`, BOQ parsing in `BOQProcessor.py`, email generation in `EmailDescriptionBuilder.py`, SMTP sending in `EmailSender.py`
- **TenderExtraction**: `TenderExtractionAgent` class for extracting tender data
- **TenderQA**: `QASystemGraphExecution` class using langgraph for document Q&A

## Environment Variables

Located in `.env`:
- `GOOGLE_API_KEY` - Google Gemini API key
- `SMTP_EMAIL` / `SMTP_PASSWORD` - Email credentials for sending emails

## Key Dependencies

### Python (requirements.txt)
- `google-generativeai`, `langchain-google-genai` - LLM
- `langchain`, `langgraph` - Agent framework
- `pdfplumber`, `PyPDF2` - PDF processing
- `pandas`, `openpyxl`, `xlrd` - Excel/CSV handling

### Node.js (backend/package.json)
- `express`, `cors` - Web server
- `multer` - File uploads
- `dotenv` - Environment config