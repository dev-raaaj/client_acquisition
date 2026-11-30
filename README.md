# Acquisition OS — Personal AI Client Acquisition System

A local-first Windows web app for managing prospects, analyzing potential automation opportunities, and preparing personalized outreach drafts. It is an internal tool for your own client acquisition workflow, not a SaaS product.

## Current MVP (V0.1)

- Local SQLite prospect database
- Manual lead entry and CSV export
- Prospect workspace
- Starter analysis mode without an API key
- Optional LLM-powered business analysis and outreach drafting
- Editable email and Instagram DM drafts
- Human approval queue
- No automatic sending

## Requirements

- Windows 10/11
- Python 3.12
- Internet connection for installing dependencies and optional LLM requests

## Run

1. Extract the ZIP.
2. Double-click `run_windows.bat`.
3. The app opens in your browser, usually at `http://localhost:8501`.

Alternatively, from PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python -m streamlit run app.py
```

## Enable AI

Open `.env` and set:

```env
OPENAI_API_KEY=your_api_key
OPENAI_MODEL=gpt-4o-mini
```

Restart the app. Without a key, the app uses a transparent starter template mode. That mode does not browse the web or independently research a business.

## Suggested first test

1. Add a business you know.
2. Enter its public website/social URL and 2–3 concrete observations.
3. Run the analysis.
4. Inspect whether each opportunity is grounded in evidence or clearly labeled as a hypothesis.
5. Generate an email or DM draft.
6. Edit it and submit it to the approval queue.

## Important boundaries

- AI analysis is only as reliable as the context supplied. Verify claims before outreach.
- Do not scrape private data or automate actions that bypass platform restrictions.
- The approval queue records your decision; it does not send messages.
- Before adding sending integrations, use official provider APIs, explicit account authorization, opt-out handling, rate limits, and applicable privacy/marketing rules.
- Local database: `data/acquisition.db`. Keep backups of this file if you value the lead history.
