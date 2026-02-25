# Greetly — AI Intake Agent for Business Websites

> **One-line summary:** Greetly is a SaaS product that deploys a 24/7 AI receptionist to any business website in 10 minutes. The AI widget greets visitors, answers FAQs, qualifies leads, and captures contact information — automatically. It works across any industry (dental, legal, real estate, recruitment, beauty) and costs businesses €99–449/month with a one-time €149 setup fee. Total upfront cost to build and launch: €0.

---

## Table of Contents

**Technical**
1. [Prerequisites](#1-prerequisites)
2. [Project Structure](#2-project-structure)
3. [Backend Setup](#3-backend-setup)
4. [Frontend Setup](#4-frontend-setup)
5. [Environment Variables](#5-environment-variables)
6. [Running Locally](#6-running-locally)
7. [Trying the Demo](#7-trying-the-demo)
8. [API Reference](#8-api-reference)
9. [Deploying to Production](#9-deploying-to-production)
10. [Embedding on a Client Website](#10-embedding-on-a-client-website)
11. [Adding a New Business](#11-adding-a-new-business)
12. [Troubleshooting](#12-troubleshooting)

**Business**
13. [Executive Summary](#13-executive-summary)
14. [The Problem](#14-the-problem)
15. [The Solution](#15-the-solution)
16. [Market Opportunity](#16-market-opportunity)
17. [Target Industries](#17-target-industries)
18. [Product Features (Built)](#18-product-features-built)
19. [Business Model & Pricing](#19-business-model--pricing)
20. [Unit Economics](#20-unit-economics)
21. [Phase Plan](#21-phase-plan)
22. [Competitive Analysis](#22-competitive-analysis)
23. [Go-to-Market Strategy](#23-go-to-market-strategy)
24. [Tech Stack & Architecture](#24-tech-stack--architecture)
25. [Team & Division of Labour](#25-team--division-of-labour)
26. [Cost Structure](#26-cost-structure)
27. [Milestones & KPIs](#27-milestones--kpis)
28. [Future Roadmap](#28-future-roadmap)

---

## 1. Prerequisites

| Tool | Version | Check | Install if missing |
|------|---------|-------|--------------------|
| Python | 3.10+ | `python --version` | python.org/downloads |
| Node.js | 18+ | `node --version` | nodejs.org |
| npm | 9+ | `npm --version` | Comes with Node.js |
| Git | Any | `git --version` | git-scm.com |
| OpenAI API key | — | — | platform.openai.com → API Keys |

> **OpenAI API key required.** You need a key with billing enabled. The project uses GPT-4o-mini which costs approximately €0.001 per conversation. A €5 credit will last thousands of test conversations. Get your key at: platform.openai.com → API Keys → Create new secret key.

---

## 2. Project Structure

```
intakeai/
├── backend/
│   ├── main.py              ← FastAPI app, all API routes
│   ├── chat_engine.py       ← OpenAI conversation logic + lead extraction
│   ├── models.py            ← Pydantic request/response models
│   ├── demo_configs.py      ← 3 pre-loaded demo businesses
│   ├── database.py          ← SQLite: store leads + business configs
│   ├── requirements.txt     ← Python dependencies
│   └── .env.example         ← Copy this to .env and add your key
│
├── frontend/
│   ├── app/
│   │   ├── page.tsx              ← Landing page + live chatbot demo
│   │   ├── dashboard/            ← Lead management dashboard
│   │   └── configure/            ← 3-step AI configuration wizard
│   ├── components/
│   │   ├── ChatWidget.tsx        ← Reusable chat UI (inline or floating)
│   │   └── Navbar.tsx            ← Top navigation
│   └── package.json
│
├── embed/
│   ├── widget.js            ← One-line embed for any website
│   └── demo.html            ← Example site with floating widget
│
└── README.md
```

---

## 3. Backend Setup

**Step 1 — Navigate to the backend folder**

```bash
cd backend
```

**Step 2 — Create your environment file**

```bash
cp .env.example .env
# Open .env and set:
# OPENAI_API_KEY=sk-your-actual-key-here
```

**Step 3 — Install Python dependencies**

```bash
pip install -r requirements.txt
# Installs: fastapi, uvicorn, openai, python-dotenv, pydantic, aiofiles
```

**Step 4 — Start the backend server**

```bash
uvicorn main:app --reload --port 8000
# You should see:
# INFO:     Started server process
# INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

**Step 5 — Verify it works**

```bash
curl http://localhost:8000/api/health
# Expected: { "status": "ok", "version": "1.0.0" }
```

> **Auto database creation:** The backend creates a `greetly.db` SQLite file automatically on first run. This file stores all business configs and captured leads. No database setup required.

---

## 4. Frontend Setup

**Step 1 — Open a second terminal (keep backend running) and navigate to frontend**

```bash
cd frontend
```

**Step 2 — (Optional) Create environment file**

```bash
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
# If you skip this, it defaults to http://localhost:8000 automatically
```

**Step 3 — Install Node.js dependencies**

```bash
npm install
# Installs: next, react, react-dom, lucide-react, tailwindcss, typescript
```

**Step 4 — Start the frontend development server**

```bash
npm run dev
# You should see:
# ready - started server on 0.0.0.0:3000, url: http://localhost:3000
```

**Step 5 — Open the app in your browser**

Navigate to `http://localhost:3000` — you should see the Greetly landing page with a live chatbot demo.

---

## 5. Environment Variables

| Variable | File | Required | Default | Description |
|----------|------|----------|---------|-------------|
| `OPENAI_API_KEY` | `backend/.env` | **YES** | — | Your OpenAI secret key from platform.openai.com |
| `PORT` | `backend/.env` | No | `8000` | Port the backend runs on |
| `DB_PATH` | `backend/.env` | No | `greetly.db` | Path to SQLite database file |
| `NEXT_PUBLIC_API_URL` | `frontend/.env.local` | No | `http://localhost:8000` | Backend URL the frontend calls |

```bash
# backend/.env (copy from .env.example)
OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxx
PORT=8000

# frontend/.env.local (optional — only needed if backend is not on port 8000)
NEXT_PUBLIC_API_URL=http://localhost:8000
```

---

## 6. Running Locally

> **Important:** You need TWO terminals open simultaneously — one for the backend, one for the frontend.

```bash
# ── Terminal 1: Backend ──────────────────────────────────────────
cd backend
cp .env.example .env    # then edit .env and add OPENAI_API_KEY
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# ── Terminal 2: Frontend ─────────────────────────────────────────
cd frontend
npm install
npm run dev

# ── Then open in browser ─────────────────────────────────────────
# http://localhost:3000           ← Landing page + demo
# http://localhost:3000/dashboard ← Lead dashboard
# http://localhost:3000/configure ← Setup wizard
# http://localhost:8000/docs      ← API Swagger docs
```

---

## 7. Trying the Demo

| Page | URL | What to do |
|------|-----|------------|
| Landing + Live Demo | `http://localhost:3000` | Switch between Dental / Real Estate / Recruitment tabs. Type a message to each chatbot — they respond as different AI assistants with different knowledge. |
| Lead Dashboard | `http://localhost:3000/dashboard` | After sending messages and giving your name + email in the chat, refresh this page. Your captured leads appear here. |
| Configuration Wizard | `http://localhost:3000/configure` | Fill in business name, add FAQs, add qualification questions. Save to get your embed code. The right panel shows a live preview. |
| Floating Widget Demo | Open `embed/demo.html` in browser | See the floating chat bubble in the bottom-right corner — this is what appears on a real website after embedding. |
| API Swagger Docs | `http://localhost:8000/docs` | Interactive API documentation. Test any endpoint directly from the browser. |

> **Full lead capture test:** Open the demo chat → type something → give your name when asked → give your email when asked → check the dashboard at `/dashboard` — your lead should appear instantly.

---

## 8. API Reference

| Method | Endpoint | Body | Description |
|--------|----------|------|-------------|
| GET | `/api/health` | — | Health check. Returns `{status: ok}` |
| GET | `/api/businesses` | — | List all available business IDs (demo + custom) |
| GET | `/api/config/{id}` | — | Get business config by ID |
| POST | `/api/config/{id}` | BusinessConfig JSON | Save/update a business config |
| POST | `/api/chat/{id}` | `{messages: [...]}` | Send a chat message, get AI response |
| GET | `/api/leads/{id}` | — | Get all leads for a business + stats |
| DELETE | `/api/leads/{id}/{lid}` | — | Delete a specific lead |

**Example: Send a chat message**

```http
POST http://localhost:8000/api/chat/demo_dental
Content-Type: application/json

{
  "messages": [
    { "role": "user", "content": "I need an appointment" }
  ]
}
```

Response:

```json
{
  "response": "Of course! May I ask if you are a new or existing patient?",
  "lead_captured": false,
  "lead": null
}
```

**Example: Save a business config**

```http
POST http://localhost:8000/api/config/my_clinic
Content-Type: application/json

{
  "business_name": "My Dental Clinic",
  "industry": "dental",
  "language": "Dutch",
  "services": ["Check-up", "Whitening", "Braces"],
  "faqs": {
    "opening hours": "Monday–Friday 8–18, Saturday 9–14"
  },
  "qualification_questions": ["Nieuwe of bestaande patiënt?"],
  "primary_color": "#0ea5e9"
}
```

**Pre-loaded demo businesses (no setup needed)**

| Demo business ID | Pre-loaded with | Industry |
|-----------------|-----------------|----------|
| `demo_dental` | SmilePlus Dental Clinic — opening hours, insurance, services | Dental |
| `demo_realestate` | Maas & Partners — valuation, fees, areas, timeline | Real estate |
| `demo_recruitment` | TalentBridge — process, fees, candidates, guarantees | Recruitment |

---

## 9. Deploying to Production

> **Free hosting:** Total hosting cost: €0/month. Both services run on free tiers until you have significant traffic. No credit card required for either Render or Vercel free tier.

### 9.1 — Backend on Render (free)

1. Push `intakeai/` to GitHub
2. Go to render.com → Sign up free → New → Web Service
3. Connect your GitHub repo → Select `backend/` as Root Directory
4. Set: Runtime = Python 3, Build Command = `pip install -r requirements.txt`, Start Command = `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add environment variable: `OPENAI_API_KEY` = your key
6. Click Deploy — Render gives you a URL like `https://greetly-backend.onrender.com`

### 9.2 — Frontend on Vercel (free)

1. Go to vercel.com → Sign up free → Add New Project
2. Import your GitHub repository
3. Set Root Directory to: `frontend`
4. Add environment variable: `NEXT_PUBLIC_API_URL` = `https://your-render-url.onrender.com`
5. Click Deploy — Vercel gives you a URL like `https://greetly.vercel.app`
6. Optional: connect a custom domain (greetly.io) in Vercel settings — free SSL included

**Production embed code (after deploying):**

```html
<script
  src="https://greetly.io/widget.js"
  data-business-id="demo_dental"
  data-api-url="https://greetly-backend.onrender.com"
  async>
</script>
```

---

## 10. Embedding on a Client Website

After a client signs up and you configure their business in `/configure`, give them this one line to paste before the closing `</body>` tag on their website:

```html
<!-- Paste before </body> on any webpage -->
<script
  src="https://greetly.io/widget.js"
  data-business-id="their_business_id"
  data-api-url="https://your-backend.onrender.com"
  async>
</script>
```

**Platform-specific instructions:**

| Platform | How to add the embed code |
|----------|--------------------------|
| WordPress | Appearance → Theme Editor → footer.php, paste before `</body>`. Or use the "Insert Headers and Footers" plugin. |
| Squarespace | Settings → Advanced → Code Injection → Footer, paste the script tag. |
| Wix | Settings → Custom Code → Body - end, paste the script tag. |
| Webflow | Project Settings → Custom Code → Footer Code, paste the script tag. |
| Shopify | Online Store → Themes → Edit code → theme.liquid, paste before `</body>`. |
| Custom HTML | Any `.html` file — paste before the closing `</body>` tag. |

---

## 11. Adding a New Business

### Method A — Web UI (Recommended)

1. Open `http://localhost:3000/configure`
2. Fill in business name, industry, language, brand colour
3. Add services, FAQs (question + answer pairs), qualification questions
4. Click **Save & get embed code**
5. Copy the embed snippet and paste it on the client's website
6. The business ID is auto-generated from the business name (e.g. "Smith Law Firm" → `smith_law_firm`)

### Method B — Direct API call

```bash
curl -X POST http://localhost:8000/api/config/smith_law_firm \
  -H 'Content-Type: application/json' \
  -d '{
    "business_name": "Smith Law Firm",
    "industry": "legal",
    "language": "English",
    "services": ["Contract review", "Employment law", "Business formation"],
    "faqs": {
      "free consultation": "Yes, we offer a 30-minute free initial consultation.",
      "fees": "We charge €150/hour for standard matters, fixed fees for routine work."
    },
    "qualification_questions": [
      "What type of legal matter do you need help with?",
      "Is this urgent or can it wait a few days?"
    ],
    "primary_color": "#1e40af"
  }'
```

> **Adding a permanent demo business:** To add a demo business permanently (not just for one session), add it to `backend/demo_configs.py` using the same dict structure as the existing entries. This is useful for pre-built industry templates you show in demos.

---

## 12. Troubleshooting

**Backend won't start — `ModuleNotFoundError`**
Run: `pip install -r requirements.txt`. If still failing: `pip install fastapi uvicorn openai python-dotenv pydantic`

**Frontend won't start — `Cannot find module`**
Run: `npm install` (make sure you are in the `frontend/` folder, not the root)

**Chat says `AuthenticationError` or similar**
Your `OPENAI_API_KEY` in `backend/.env` is missing or wrong. Check it starts with `sk-` and has no spaces. Make sure billing is enabled on OpenAI.

**Chat widget loads but shows connection error**
The frontend can't reach the backend. Check: (1) backend is running on port 8000, (2) `NEXT_PUBLIC_API_URL` in `frontend/.env.local` matches the backend URL, (3) no firewall blocking localhost:8000.

**Lead not appearing in dashboard after chat**
The AI only outputs `LEAD_CAPTURED` when it has collected both name AND email. Make sure you gave a full name and valid email address in the chat conversation.

**`Business not found` error**
The `business_id` in the URL doesn't match any config. Use one of: `demo_dental`, `demo_realestate`, `demo_recruitment` — or create one via `/configure` first.

**`uvicorn: command not found`**
Python scripts folder is not in PATH. Run instead: `python -m uvicorn main:app --reload --port 8000`

**CORS error in browser console**
The backend already has CORS enabled for all origins — this should not happen locally. Check that you're not running a browser extension blocking requests.

> **Debug tip:** Swagger UI at `http://localhost:8000/docs` lets you test every API endpoint interactively without writing any code. If the frontend has issues, test the backend directly here first to isolate whether the problem is in the backend or frontend.

---

---

# Business Plan

---

## 13. Executive Summary

| Metric | Value |
|--------|-------|
| Product type | B2B SaaS — embeddable AI chat widget |
| Target customer | SMBs with a website and no chatbot (dental, legal, RE, HR...) |
| Revenue model | Monthly SaaS + one-time setup fee |
| Pricing | €99–€449/month + €149 setup |
| Gross margin | ~99% (API cost ~€0.001/conversation) |
| Build cost | €0 (existing tech + free hosting tiers) |
| Time to first client | 3–6 weeks |
| Year 1 target | €50,000+ ARR (50+ clients) |

---

## 14. The Problem

Every local business — dental clinic, law firm, real estate agency, recruiter, accountant — has the same problem: they miss leads and waste staff time answering the same questions repeatedly. A typical dental clinic misses 30–40% of new patient enquiries outside office hours. A law firm spends 2–3 hours/day on screening calls that mostly go nowhere. Real estate agents lose buyers who visited the website at midnight and never came back.

| Pain Point | Who Feels It | Cost of Inaction |
|------------|-------------|-----------------|
| Missed enquiries outside office hours | All SMBs with a website | Lost revenue, competitor wins the client |
| Staff time answering repeat FAQs | Receptionists, admins | €25K–35K/year human receptionist cost |
| No lead qualification filter | Sales/intake teams | Time wasted on unqualified leads |
| No 24/7 availability | All service businesses | Clients who can't call during work hours go elsewhere |
| Existing chatbots too complex/expensive | SMBs | Intercom starts at €74/month, takes days to set up |

---

## 15. The Solution

Greetly is a simple, AI-native chat widget that any business owner can configure in 10 minutes using plain text — no technical skills required. They describe their business, paste their FAQs, and get a single line of code to embed on their website. The AI automatically greets visitors, answers questions, qualifies leads, captures contact info, and stores it in a dashboard.

| Feature | What it does | Value delivered |
|---------|-------------|-----------------|
| AI chat widget | Greets and qualifies every website visitor | 24/7 lead capture, zero staff cost |
| FAQ answering | Answers questions from plain-text knowledge base | Reduces support emails by 60–80% |
| Lead capture | Collects name, email, phone, intent | Clean leads ready to follow up |
| Lead dashboard | Shows all leads with timestamps | One place to manage all enquiries |
| One-line embed | `<script>` tag on any website | No developer needed |
| 10-min setup wizard | Plain text config, no decision trees | Accessible to non-technical owners |
| Multilingual | English, Dutch, German, French, Spanish | Works for EU SMB market |

---

## 16. Market Opportunity

| Market Level | Definition | Size |
|-------------|------------|------|
| Total Addressable (TAM) | All SMBs worldwide with a website (~200M businesses) | €180B+ |
| Serviceable Addressable (SAM) | EU SMBs in target industries with no chatbot | €4.2B |
| Serviceable Obtainable (SOM) | Dutch/NL SMBs — Year 1 beachhead | €42M |

The Netherlands alone has 2.1 million registered businesses. Only 11% of SMBs currently use any form of AI-powered chat. The market is in early adoption — the window to establish brand recognition before the large players (Intercom, Drift) focus on SMBs is open now. Local trust is a competitive advantage: Dutch SMBs prefer buying from local founders.

**Dutch beachhead market:** Dental clinics: 6,800 in NL · Law firms: 18,000+ in NL · Real estate agencies: 5,400 in NL · Recruitment agencies: 14,000+ in NL · Beauty/wellness: 35,000+ in NL. These 5 industries alone represent 79,000+ potential clients in the Netherlands.

---

## 17. Target Industries

| Industry | Why it converts fast | Avg lead value | Ease of close |
|----------|---------------------|----------------|---------------|
| Dental clinics | Miss 35%+ of new patient requests; high patient LTV | €800–1,500 | Easy |
| Physiotherapy | Repeat bookings, high FAQ volume | €600–1,200 | Easy |
| Real estate agencies | Buyer/seller qualification is time-consuming | €3,000–8,000 | Easy |
| Law firms | Case screening saves 3h/day of paralegal time | €2,000–15,000 | Medium |
| Recruitment agencies | Candidate screening is 100% repetitive | €5,000–20,000 | Medium |
| Beauty & wellness | Appointment booking + FAQ | €200–600 | Very easy |
| Accounting firms | New client intake questions | €1,500–5,000 | Medium |
| Automotive services | Booking + service FAQ | €300–800 | Easy |

> **Recommended entry sequence:** Start with dental and beauty/wellness — lowest friction, fastest close (same-day decisions), high density in every city. Then expand to real estate and recruitment once you have 10+ case studies.

---

## 18. Product Features (Built)

All features below are built and working in the current prototype.

| Module | File | What it does |
|--------|------|-------------|
| Chat Engine | `backend/chat_engine.py` | OpenAI GPT-4o-mini powered conversations. Dynamic system prompt built from business config. Lead extraction from AI responses. |
| Business Config | `backend/demo_configs.py` + `database.py` | Store per-business FAQs, services, qualification questions, branding, calendar URL. |
| Lead Storage | `backend/database.py` | SQLite (zero-setup). Stores every captured lead with timestamp, intent, contact info. |
| REST API | `backend/main.py` | FastAPI with CORS. `/api/chat`, `/api/config`, `/api/leads`, `/api/businesses` endpoints. |
| Landing Page | `frontend/app/page.tsx` | Marketing site with live working demo — 3 switchable demo businesses. |
| Lead Dashboard | `frontend/app/dashboard/page.tsx` | View all leads, stats (today/week/total), delete leads, email links. |
| Config Wizard | `frontend/app/configure/page.tsx` | 3-step setup: business info → FAQs → embed code. Live preview of the chatbot. |
| Chat Widget | `frontend/components/ChatWidget.tsx` | Reusable React component. Inline or floating mode. Typing animation. Lead capture banner. |
| Embed Script | `embed/widget.js` | Vanilla JS. One `<script>` tag. No dependencies. Loads iframe widget on any website. |

---

## 19. Business Model & Pricing

| Plan | Monthly Price | Setup Fee | Conversations | Key Features |
|------|--------------|-----------|---------------|--------------|
| Starter | €99/month | €149 one-time | 200/month | 1 widget, lead dashboard, email notifications |
| Growth | €249/month | €149 one-time | 1,000/month | 3 widgets, Slack notifications, custom branding, priority support |
| Scale | €449/month | Free | Unlimited | Unlimited widgets, white-label, dedicated onboarding, SLA |

**Revenue streams:**
1. Monthly SaaS subscription — predictable, recurring
2. One-time setup fee — covers onboarding time, cash-flow positive from day 1
3. Future: agency white-label reseller programme — web design agencies resell Greetly to their clients at a markup (€50–100/month revenue share per client)

---

## 20. Unit Economics

| Cost Item | Amount | Notes |
|-----------|--------|-------|
| OpenAI API (GPT-4o-mini) | ~€0.001/conversation | 500 token avg. Starter plan: €0.20 total API cost |
| Backend hosting | €0 (Render free tier) | Up to 750 hrs/month free |
| Frontend hosting | €0 (Vercel free tier) | Unlimited Next.js deployments |
| Domain | €10/year | greetly.io or similar |
| Email service | €0 (free tier) | SendGrid 100 emails/day free |
| **Total fixed cost (10 clients)** | **~€20/month** | Mostly OpenAI API usage |

| Clients | MRR | Annual Revenue | Monthly Costs | Net Margin |
|---------|-----|----------------|---------------|------------|
| 1 | €99–449 | €1,188–5,388 | €2 | ~99% |
| 10 | €990–4,490 | €11,880–53,880 | €20 | ~99% |
| 50 | €4,950–22,450 | €59,400–269,400 | €80 | ~99% |
| 100 | €9,900–44,900 | €118,800–538,800 | €150 | ~99% |

> **Target scenario — Month 6:** At 50 clients averaging €199/month (mix of Starter and Growth): MRR = €9,950 · ARR = €119,400 · Monthly API cost ≈ €80 · Net margin ≈ 99.2%.

---

## 21. Phase Plan

### Phase 0 — Build MVP (Weeks 1–3)
- Prototype already built — all files complete
- Add `OPENAI_API_KEY` to `backend/.env`
- Deploy backend to Render (free), frontend to Vercel (free)
- Register domain: greetly.io or greetly.nl
- Test with 3 demo businesses: dental, real estate, recruitment
- Cost: €10 (domain only)

### Phase 1 — First Client (Weeks 3–6)
- List 20 dental clinics / physiotherapists near Leiden or Rotterdam
- Check which ones have NO chatbot on their website (most won't)
- Send personalised email: 3 sentences, offer free 2-week trial
- Pre-configure Greetly with their business name before the demo
- Show live demo on laptop — close at €149 setup + €99/month
- Target: 1–2 paying clients · Revenue: €150–300/month

### Phase 2 — Product-Market Fit (Months 2–4)
- Identify which industry converts fastest (likely dental)
- Build one industry-specific template with pre-loaded FAQs
- Ask each client for 1 referral — offer 1 month free for referrals
- Add voice mode (plug in Convo LiveKit backend)
- Target: 10 paying clients · MRR: €990–2,490

### Phase 3 — Scale (Months 4–12)
- Partner with web design agencies — they resell Greetly to their clients
- Revenue share: €50/month per agency client
- Build integrations: Google Calendar, HubSpot, WhatsApp notifications
- Partner builds lead scoring ML model
- Launch on ProductHunt, LinkedIn, Dutch startup communities
- Target: 50+ clients · MRR: €5,000+ · ARR: €60,000+

---

## 22. Competitive Analysis

| Competitor | Price | Setup time | SMB-friendly | AI-native | Greetly advantage |
|------------|-------|-----------|--------------|-----------|-------------------|
| Intercom | €74–399/month | Days | Partial | Partial | 10x cheaper, 10x faster setup |
| Drift | €400+/month | Days–weeks | No | Partial | Unaffordable for SMBs |
| Tidio | €19–49/month | Hours | Yes | Partial | Greetly is fully AI — no decision trees |
| Chatbase | €19–99/month | Hours | Partial | Yes | Greetly built specifically for intake/lead capture |
| Typeform | €25–83/month | Hours | Yes | No | AI conversation vs static form — better completion rates |
| Human receptionist | €2,000–3,000/month | Weeks | — | — | 99% cheaper, 24/7 availability |

**Strategic position:** The gap Greetly fills: AI-native (no decision trees), SMB-focused pricing (€99/month), 10-minute setup, and built specifically for intake/lead capture. Tidio is the closest competitor but is not truly AI — it relies on rule-based flows. Greetly's advantage compounds over time as we build industry-specific templates that competitors don't have.

---

## 23. Go-to-Market Strategy

### First Client Playbook

**Step 1 — Build your target list**
Search Google Maps for "tandarts [your city]", "fysiotherapie [your city]", etc. Open the first 20 results. Check each website — do they have a chatbot? (They won't.) Note down: business name, owner name if visible, phone, email.

**Step 2 — Pre-configure Greetly for them**
Before sending the email, open `/configure` and set up Greetly with their business name, services from their website, and 3 FAQs. Now you have a personalised live demo.

**Step 3 — Send a 3-sentence cold email**
> "Hi [Name], I noticed [Business] doesn't have a chat widget on your website. I'm a student at Leiden building an AI receptionist — it captures leads 24/7 and takes 10 minutes to set up. Could I show you a 5-minute demo this week?"

**Step 4 — Run the demo (5 minutes)**
Show the chatbot pre-configured for their business on your laptop. Let them type a message. Watch their face when the AI responds perfectly. Close.

**Step 5 — Close the deal**
Offer: "Free for 2 weeks. If you get 3+ leads from it, you pay €149 setup + €99/month." Install it on their website in front of them (paste 1 line of code). Done.

### Scale Channels

| Channel | Effort | Expected conversion | Timeline |
|---------|--------|--------------------|----|
| Cold email to local SMBs | Low | 5–10% | Week 3–6 |
| LinkedIn outreach (business owners) | Medium | 8–15% | Month 2+ |
| Web agency partner programme | High | 30%+ (warm referrals) | Month 4+ |
| ProductHunt launch | Medium | Inbound traffic spike | Month 3 |
| Content: "AI receptionist" SEO | Low | Long-tail organic | Month 6+ |
| Free tool: "Does your website lose leads?" audit | Low | Lead generation | Month 3+ |

---

## 24. Tech Stack & Architecture

| Layer | Technology | Why chosen | Cost |
|-------|-----------|-----------|------|
| AI / LLM | OpenAI GPT-4o-mini | Fast, cheap (~€0.001/conv), strong instruction following | Pay-as-you-go |
| Backend | Python FastAPI | Async, typed, auto-generates OpenAPI docs | Free |
| Database | SQLite (local) → Supabase (prod) | Zero setup for MVP; upgrade path to Postgres | Free tier |
| Frontend | Next.js 14 + Tailwind | Modern, fast, easy to deploy on Vercel | Free |
| Frontend hosting | Vercel | Auto-deploy from GitHub, free SSL | Free |
| Backend hosting | Render | Free tier, Docker support, auto-deploy | Free |
| Embed widget | Vanilla JavaScript | No dependencies, works on any website | Free |
| Voice upgrade | Convo LiveKit backend | Already built — plug in for voice mode | Existing |

> **Infrastructure cost note:** The entire infrastructure runs at €0/month until ~100 active businesses. Upgrade path: Render Starter (€7/month) → Render Standard (€25/month) → Docker on Fly.io. Voice mode upgrade requires adding LiveKit from the Convo backend — estimated 2 weeks of work.

---

## 25. Team & Division of Labour

| Role | Owner | Responsibilities |
|------|-------|-----------------|
| AI / NLP / Backend | You (MSc AI, Leiden) | `chat_engine.py`, prompt engineering, multilingual support, RAG-based FAQ retrieval, voice mode integration (LiveKit/Convo) |
| ML / Data / Analytics | Partner (Praneeth, MSc AI, Leiden) | Lead scoring model, conversation quality analytics, A/B testing framework, dashboard charts |
| Frontend / Product | Shared | Next.js pages, ChatWidget component, config wizard, embed script |
| Sales / Outreach | Shared — start together | Cold email, demo calls, first client onboarding |
| DevOps / Deploy | Shared | Render + Vercel deployment, GitHub Actions CI/CD |

**Parallel work strategy:** Backend AI work and ML analytics work are independent and can run in parallel. Weekly sync to align on API contracts. First month: both focus on sales — split the target list of 20 businesses each.

---

## 26. Cost Structure

| Item | Month 0 | Month 1–3 | Month 4–12 | Notes |
|------|---------|----------|-----------|-------|
| Domain name | €10 | €0 | €0 | greetly.io ~€10/year |
| Backend hosting (Render) | €0 | €0 | €0–7 | Free tier until ~100 req/min |
| Frontend hosting (Vercel) | €0 | €0 | €0 | Free forever for Next.js |
| OpenAI API | €0 | €1–5 | €5–50 | ~€0.001/conversation |
| Email notifications | €0 | €0 | €0 | SendGrid 100/day free |
| **Total monthly cost** | **€10** | **€1–5** | **€5–57** | Scales only with revenue |

> **Zero upfront summary:** Your first client (€99/month) covers ALL running costs for the first year. There is no inventory, no physical product, no minimum order. Every euro of revenue after the first client is nearly pure profit.

---

## 27. Milestones & KPIs

| Milestone | Target date | KPI | Success criteria |
|-----------|------------|-----|-----------------|
| Prototype live | Week 0 (Done) | Files created | All files complete, backend starts |
| Backend deployed on Render | Week 1 | URL live | API returns 200 on `/api/health` |
| Frontend deployed on Vercel | Week 1 | URL live | Demo chatbot works in browser |
| First demo call | Week 2 | 1 demo scheduled | Business owner sees live demo |
| First paying client | Week 4–6 | 1 client signed | €149 setup + €99/month paid |
| 5 paying clients | Month 3 | €495–2,245 MRR | Product-market fit signal |
| 10 paying clients | Month 4 | €990–4,490 MRR | Unit economics confirmed |
| First agency partner | Month 5 | 1 reseller | 2nd revenue channel active |
| 50 paying clients | Month 9 | €4,950–22,450 MRR | Scale phase begins |
| €50K ARR | Month 12 | ARR milestone | Year 1 goal achieved |

---

## 28. Future Roadmap

| Feature | Quarter | Effort | Revenue impact |
|---------|---------|--------|---------------|
| Voice mode (LiveKit/Convo integration) | Q2 | 2 weeks | Unlocks phone-heavy industries (legal, medical) |
| WhatsApp / SMS notifications | Q2 | 3 days | Higher lead follow-up rate for clients |
| Google Calendar auto-booking | Q2 | 1 week | Removes manual appointment step |
| Lead scoring ML model (partner) | Q3 | 3 weeks | Upsell Growth/Scale plans |
| CRM integrations (HubSpot, Pipedrive) | Q3 | 2 weeks | Enterprise clients require this |
| Multi-widget dashboard | Q3 | 1 week | Enables agency reseller model |
| White-label / custom domain | Q4 | 1 week | Agency partner revenue stream |
| Analytics: conversation quality scores | Q4 | 2 weeks | Reduce churn with value proof |
| Mobile app (iOS/Android) | Q4+ | 6 weeks | Notifications + lead management on mobile |

> **Most impactful next feature:** Voice mode. By connecting Greetly to the existing Convo LiveKit backend (already built), Greetly becomes a fully voice-capable AI receptionist. This is a 2-week integration and unlocks medical, legal, and high-value B2B markets where voice is preferred over chat.

---

*Built with FastAPI · Next.js · OpenAI GPT-4o-mini · SQLite*
