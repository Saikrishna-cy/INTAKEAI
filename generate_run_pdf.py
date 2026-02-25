"""
Greetly — How to Run Guide PDF
"""
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.colors import HexColor, white
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
import datetime

OUTPUT = "D:/intakeai/Greetly_How_To_Run.pdf"
W, H = A4
MARGIN = 2.0 * cm

NAVY   = HexColor("#0f172a")
BLUE   = HexColor("#2563eb")
LBLUE  = HexColor("#dbeafe")
GREEN  = HexColor("#16a34a")
LGREEN = HexColor("#dcfce7")
ORANGE = HexColor("#ea580c")
LORANGE= HexColor("#fff7ed")
LGREY  = HexColor("#f1f5f9")
MGREY  = HexColor("#64748b")
DGREY  = HexColor("#1e293b")
BORDER = HexColor("#e2e8f0")
CODE_BG= HexColor("#0f172a")
CODE_FG= HexColor("#4ade80")
RED    = HexColor("#dc2626")


def S(name, **kw): return ParagraphStyle(name, **kw)

def styles():
    return {
        "title": S("title", fontSize=26, textColor=white, fontName="Helvetica-Bold", leading=34, alignment=TA_CENTER),
        "sub":   S("sub",   fontSize=12, textColor=LBLUE, fontName="Helvetica",      leading=17, alignment=TA_CENTER),
        "meta":  S("meta",  fontSize=10, textColor=HexColor("#94a3b8"), fontName="Helvetica", leading=14, alignment=TA_CENTER),
        "ch":    S("ch",    fontSize=15, textColor=white, fontName="Helvetica-Bold", leading=20, alignment=TA_CENTER),
        "sec":   S("sec",   fontSize=12, textColor=NAVY,  fontName="Helvetica-Bold", leading=18, spaceBefore=14, spaceAfter=4),
        "sub2":  S("sub2",  fontSize=10, textColor=BLUE,  fontName="Helvetica-Bold", leading=14, spaceBefore=8, spaceAfter=3),
        "body":  S("body",  fontSize=9.5, textColor=DGREY, fontName="Helvetica",     leading=14, spaceAfter=4, alignment=TA_JUSTIFY),
        "bullet":S("bullet",fontSize=9.5, textColor=DGREY, fontName="Helvetica",     leading=13, leftIndent=14, firstLineIndent=-10, spaceAfter=3),
        "code":  S("code",  fontSize=9,  textColor=CODE_FG, fontName="Courier",      leading=14, spaceAfter=2),
        "codec": S("codec", fontSize=8.5,textColor=HexColor("#94a3b8"), fontName="Courier", leading=14, spaceAfter=2),
        "th":    S("th",    fontSize=9,  textColor=white, fontName="Helvetica-Bold", leading=12, alignment=TA_CENTER),
        "td":    S("td",    fontSize=9,  textColor=DGREY, fontName="Helvetica",      leading=12, alignment=TA_CENTER),
        "tdl":   S("tdl",   fontSize=9,  textColor=DGREY, fontName="Helvetica",      leading=12, alignment=TA_LEFT),
        "step_n":S("step_n",fontSize=13, textColor=white, fontName="Helvetica-Bold", leading=16, alignment=TA_CENTER),
        "step_t":S("step_t",fontSize=10, textColor=BLUE,  fontName="Helvetica-Bold", leading=14, spaceAfter=3),
    }

def sp(n=6): return Spacer(1, n)
def hr(c=BLUE): return HRFlowable(width="100%", thickness=0.5, color=c, spaceAfter=5)

def banner(title, color=NAVY):
    t = Table([[Paragraph(title, ParagraphStyle("b", fontSize=15, textColor=white,
               fontName="Helvetica-Bold", leading=20, alignment=TA_CENTER))]],
              colWidths=[W-2*MARGIN])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),color),
        ("TOPPADDING",(0,0),(-1,-1),10),("BOTTOMPADDING",(0,0),(-1,-1),10),
        ("LEFTPADDING",(0,0),(-1,-1),14),("RIGHTPADDING",(0,0),(-1,-1),14)]))
    return t

def code_block(lines, comment=None):
    content = []
    if comment:
        content.append(Paragraph(f"# {comment}", ParagraphStyle("cmt",fontSize=8.5,
            textColor=HexColor("#64748b"),fontName="Courier",leading=13,spaceAfter=3)))
    for line in lines:
        content.append(Paragraph(line.replace(" ", "&nbsp;").replace("<","&lt;").replace(">","&gt;"),
            ParagraphStyle("cl",fontSize=9,textColor=CODE_FG,fontName="Courier",leading=14)))
    t = Table([[content]], colWidths=[W-2*MARGIN])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),CODE_BG),
        ("LEFTPADDING",(0,0),(-1,-1),14),("RIGHTPADDING",(0,0),(-1,-1),14),
        ("TOPPADDING",(0,0),(-1,-1),10),("BOTTOMPADDING",(0,0),(-1,-1),10)]))
    return t

def box(text, bg=LBLUE, border=BLUE, label=None):
    inner = Paragraph(text, ParagraphStyle("bx",fontSize=9.5,textColor=DGREY,fontName="Helvetica",leading=13))
    content = inner if not label else [
        Paragraph(f"<b>{label}</b>", ParagraphStyle("lbl",fontSize=9,textColor=border,
                  fontName="Helvetica-Bold",leading=12,spaceAfter=3)), inner]
    t = Table([[content]], colWidths=[W-2*MARGIN])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),bg),("LEFTPADDING",(0,0),(-1,-1),12),
        ("RIGHTPADDING",(0,0),(-1,-1),12),("TOPPADDING",(0,0),(-1,-1),8),
        ("BOTTOMPADDING",(0,0),(-1,-1),8),("LINEAFTER",(0,0),(0,-1),3,border)]))
    return t

def step_box(n, title, lines, color=BLUE):
    num_cell = Table([[Paragraph(str(n), ParagraphStyle("sn",fontSize=14,textColor=white,
                       fontName="Helvetica-Bold",leading=18,alignment=TA_CENTER))]],
                     colWidths=[1.2*cm])
    num_cell.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),color),
        ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
    content = [Paragraph(f"<b>{title}</b>", ParagraphStyle("st",fontSize=10,textColor=color,
                         fontName="Helvetica-Bold",leading=14,spaceAfter=4))]
    content += [Paragraph(l, ParagraphStyle("sl",fontSize=9.5,textColor=DGREY,
                           fontName="Helvetica",leading=13,spaceAfter=2)) for l in lines]
    row = Table([[num_cell, content]], colWidths=[1.5*cm, W-2*MARGIN-1.5*cm])
    row.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),LGREY),
        ("LEFTPADDING",(0,0),(0,-1),0),("RIGHTPADDING",(0,0),(-1,-1),12),
        ("TOPPADDING",(0,0),(-1,-1),0),("BOTTOMPADDING",(0,0),(-1,-1),0),
        ("VALIGN",(0,0),(-1,-1),"TOP")]))
    return row

def tbl(s, headers, rows, cw=None, hcolor=NAVY):
    data = [[Paragraph(h, s["th"]) for h in headers]]
    for row in rows:
        data.append([Paragraph(
            str(c).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;"),
            s["td"]) for c in row])
    if not cw: n=len(headers); cw=[(W-2*MARGIN)/n]*n
    t = Table(data, colWidths=cw, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),hcolor),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[white,LGREY]),
        ("GRID",(0,0),(-1,-1),0.4,BORDER),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7)]))
    return t

def B(s,t): return Paragraph(f"&bull;  {t}", s["bullet"])
def body(s,t): return Paragraph(t, s["body"])
def sec(s,t): return Paragraph(t, s["sec"])


# ═══════════════════════════════════════════════════════════
def cover(s):
    cb = Table([[
        Paragraph("Greetly", s["title"]), sp(4),
        Paragraph("Developer Guide — How to Run", s["sub"]), sp(4),
        Paragraph("Local setup · API reference · Deployment · Testing · Troubleshooting", s["meta"]), sp(8),
        Paragraph(f"Version 1.0 · {datetime.date.today().strftime('%B %Y')}", s["meta"]),
    ]], colWidths=[W-2*MARGIN])
    cb.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),NAVY),
        ("TOPPADDING",(0,0),(-1,-1),50),("BOTTOMPADDING",(0,0),(-1,-1),50),
        ("LEFTPADDING",(0,0),(-1,-1),20),("RIGHTPADDING",(0,0),(-1,-1),20)]))

    toc = tbl(s, ["Section","Topic","Page"],
        [["1","Prerequisites","2"],["2","Project Structure","2"],
         ["3","Backend Setup","3"],["4","Frontend Setup","4"],
         ["5","Environment Variables","4"],["6","Running Locally","5"],
         ["7","Trying the Demo","5"],["8","API Reference","6"],
         ["9","Deploying to Production","7"],["10","Embed on a Website","8"],
         ["11","Adding a New Business","8"],["12","Troubleshooting","9"]],
        cw=[2*cm,11.5*cm,2*cm], hcolor=BLUE)

    return [cb, sp(20),
            Paragraph("Contents", ParagraphStyle("toc",fontSize=12,textColor=NAVY,
                       fontName="Helvetica-Bold",leading=16,spaceAfter=8)),
            toc, PageBreak()]


# ═══════════════════════════════════════════════════════════
def s1_prereqs(s):
    elems = [banner("1 — Prerequisites", NAVY), sp(10)]
    elems += [tbl(s, ["Tool","Version","Check","Install if missing"],
        [["Python","3.10+","python --version","python.org/downloads"],
         ["Node.js","18+","node --version","nodejs.org"],
         ["npm","9+","npm --version","Comes with Node.js"],
         ["Git","Any","git --version","git-scm.com"],
         ["OpenAI API key","—","—","platform.openai.com → API keys"]],
        cw=[3*cm,2*cm,4*cm,6.5*cm], hcolor=NAVY), sp(8)]
    elems += [box(
        "You need an OpenAI API key with billing enabled. The project uses GPT-4o-mini which costs "
        "approximately €0.001 per conversation. A €5 credit will last thousands of test conversations. "
        "Get your key at: platform.openai.com → API Keys → Create new secret key.",
        bg=LORANGE, border=ORANGE, label="OpenAI API key required"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s2_structure(s):
    elems = [banner("2 — Project Structure", BLUE), sp(10)]
    elems += [code_block([
        "D:\\intakeai\\",
        "├── backend\\",
        "│   ├── main.py              ← FastAPI app, all API routes",
        "│   ├── chat_engine.py       ← OpenAI conversation logic + lead extraction",
        "│   ├── models.py            ← Pydantic request/response models",
        "│   ├── demo_configs.py      ← 3 pre-loaded demo businesses",
        "│   ├── database.py          ← SQLite: store leads + business configs",
        "│   ├── requirements.txt     ← Python dependencies",
        "│   └── .env.example         ← Copy this to .env and add your key",
        "│",
        "├── frontend\\",
        "│   ├── app\\",
        "│   │   ├── page.tsx         ← Landing page + live chatbot demo",
        "│   │   ├── dashboard\\       ← Lead management dashboard",
        "│   │   └── configure\\       ← 3-step AI configuration wizard",
        "│   ├── components\\",
        "│   │   ├── ChatWidget.tsx   ← Reusable chat UI (inline or floating)",
        "│   │   └── Navbar.tsx       ← Top navigation",
        "│   └── package.json",
        "│",
        "├── embed\\",
        "│   ├── widget.js            ← One-line embed for any website",
        "│   └── demo.html            ← Example site with floating widget",
        "│",
        "└── README.md",
    ], "Full project structure")]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s3_backend(s):
    elems = [banner("3 — Backend Setup", GREEN), sp(10)]

    steps = [
        ("Open a terminal and navigate to the backend folder",
         ["cd D:\\intakeai\\backend"]),
        ("Create your environment file",
         ["copy .env.example .env",
          "",
          "# Then open .env in any text editor and add your OpenAI key:",
          "OPENAI_API_KEY=sk-your-actual-key-here"]),
        ("Install Python dependencies",
         ["pip install -r requirements.txt",
          "",
          "# This installs: fastapi, uvicorn, openai, python-dotenv, pydantic, aiofiles"]),
        ("Start the backend server",
         ["uvicorn main:app --reload --port 8000",
          "",
          "# You should see:",
          "# INFO:     Started server process",
          "# INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)"]),
        ("Verify it works",
         ["# Open in browser or run:",
          "curl http://localhost:8000/api/health",
          "",
          "# Expected response:",
          '{ "status": "ok", "version": "1.0.0" }']),
    ]
    for i, (title, lines) in enumerate(steps, 1):
        elems += [
            Paragraph(f"<b>Step {i}: {title}</b>",
                      ParagraphStyle("st",fontSize=10,textColor=GREEN,fontName="Helvetica-Bold",leading=14,
                                     spaceBefore=8,spaceAfter=4)),
            code_block(lines),
            sp(4)
        ]
    elems += [sp(6)]
    elems += [box(
        "The backend creates a greetly.db SQLite file automatically on first run. "
        "This file stores all your business configs and captured leads. "
        "It is local to your machine — no database setup required.",
        bg=LGREEN, border=GREEN, label="Auto database creation"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s4_frontend(s):
    elems = [banner("4 — Frontend Setup", BLUE), sp(10)]

    steps = [
        ("Open a second terminal (keep backend running) and navigate to frontend",
         ["cd D:\\intakeai\\frontend"]),
        ("(Optional) Create environment file",
         ["# Create a .env.local file:",
          "echo NEXT_PUBLIC_API_URL=http://localhost:8000 > .env.local",
          "",
          "# If you skip this, it defaults to http://localhost:8000 automatically"]),
        ("Install Node.js dependencies",
         ["npm install",
          "",
          "# This installs: next, react, react-dom, lucide-react, tailwindcss, typescript"]),
        ("Start the frontend development server",
         ["npm run dev",
          "",
          "# You should see:",
          "# ready - started server on 0.0.0.0:3000, url: http://localhost:3000"]),
        ("Open the app in your browser",
         ["# Navigate to: http://localhost:3000",
          "# You should see the Greetly landing page with a live chatbot demo"]),
    ]
    for i, (title, lines) in enumerate(steps, 1):
        elems += [
            Paragraph(f"<b>Step {i}: {title}</b>",
                      ParagraphStyle("st",fontSize=10,textColor=BLUE,fontName="Helvetica-Bold",leading=14,
                                     spaceBefore=8,spaceAfter=4)),
            code_block(lines),
            sp(4)
        ]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s5_env(s):
    elems = [banner("5 — Environment Variables", HexColor("#7c3aed")), sp(10)]
    elems += [tbl(s, ["Variable","File","Required","Default","Description"],
        [["OPENAI_API_KEY","backend/.env","YES","—","Your OpenAI secret key. Get from platform.openai.com"],
         ["PORT","backend/.env","No","8000","Port the backend runs on"],
         ["DB_PATH","backend/.env","No","greetly.db","Path to SQLite database file"],
         ["NEXT_PUBLIC_API_URL","frontend/.env.local","No","http://localhost:8000","Backend URL the frontend calls"]],
        cw=[4*cm,3.5*cm,2*cm,3*cm,3*cm], hcolor=HexColor("#7c3aed")), sp(8)]
    elems += [code_block([
        "# backend/.env (copy from .env.example)",
        "OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxx",
        "PORT=8000",
        "",
        "# frontend/.env.local (optional - only needed if backend is not on port 8000)",
        "NEXT_PUBLIC_API_URL=http://localhost:8000",
    ], "Example .env files")]
    return elems + [PageBreak()]


# ═══════════════════════════════════════════════════════════
def s6_running(s):
    elems = [banner("6 — Running Locally (Summary)", GREEN), sp(10)]
    elems += [box(
        "You need TWO terminals open simultaneously — one for the backend, one for the frontend.",
        bg=LORANGE, border=ORANGE, label="Important"
    ), sp(6)]
    elems += [code_block([
        "# ── Terminal 1: Backend ─────────────────────────────────────────────────",
        "cd D:\\intakeai\\backend",
        "copy .env.example .env        # then edit .env and add OPENAI_API_KEY",
        "pip install -r requirements.txt",
        "uvicorn main:app --reload --port 8000",
        "",
        "# ── Terminal 2: Frontend ────────────────────────────────────────────────",
        "cd D:\\intakeai\\frontend",
        "npm install",
        "npm run dev",
        "",
        "# ── Then open in browser ────────────────────────────────────────────────",
        "# http://localhost:3000            ← Landing page + demo",
        "# http://localhost:3000/dashboard  ← Lead dashboard",
        "# http://localhost:3000/configure  ← Setup wizard",
        "# http://localhost:8000/docs       ← API Swagger docs",
    ], "Complete startup sequence")]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s7_demo(s):
    elems = [banner("7 — Trying the Demo", BLUE), sp(10)]
    elems += [tbl(s, ["Page","URL","What to do"],
        [["Landing + Live Demo","http://localhost:3000",
          "Switch between Dental / Real Estate / Recruitment tabs. Type a message to each chatbot. They should respond as different AI assistants with different knowledge."],
         ["Lead Dashboard","http://localhost:3000/dashboard",
          "After sending messages and giving name + email in the chat, refresh this page. Your captured leads should appear here."],
         ["Configuration Wizard","http://localhost:3000/configure",
          "Fill in business name, add FAQs, add qualification questions. Save to get your embed code. The right panel shows a live preview."],
         ["Floating Widget Demo","Open embed/demo.html in browser",
          "See the floating chat bubble in the bottom-right corner. This is what appears on a real website after embedding."],
         ["API Swagger Docs","http://localhost:8000/docs",
          "Interactive API documentation. Test any endpoint directly from the browser."]],
        cw=[3.5*cm,4.5*cm,7.5*cm], hcolor=BLUE)]
    elems += [sp(8)]
    elems += [box(
        "To test a full lead capture: open the demo chat → type something → "
        "give your name when asked → give your email when asked → "
        "check the dashboard at /dashboard — your lead should appear instantly.",
        bg=LGREEN, border=GREEN, label="Full lead capture test"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s8_api(s):
    elems = [banner("8 — API Reference", NAVY), sp(10)]
    elems += [tbl(s, ["Method","Endpoint","Body","Description"],
        [["GET","/api/health","—","Health check. Returns {status: ok}"],
         ["GET","/api/businesses","—","List all available business IDs (demo + custom)"],
         ["GET","/api/config/{id}","—","Get business config by ID"],
         ["POST","/api/config/{id}","BusinessConfig JSON","Save/update a business config"],
         ["POST","/api/chat/{id}","{messages: [...]}","Send a chat message, get AI response"],
         ["GET","/api/leads/{id}","—","Get all leads for a business + stats"],
         ["DELETE","/api/leads/{id}/{lid}","—","Delete a specific lead"]],
        cw=[2*cm,5*cm,3.5*cm,5*cm], hcolor=NAVY), sp(8)]

    elems += [Paragraph("<b>Example: Send a chat message</b>",
               ParagraphStyle("ex",fontSize=10,textColor=BLUE,fontName="Helvetica-Bold",leading=14,spaceAfter=4))]
    elems += [code_block([
        "POST http://localhost:8000/api/chat/demo_dental",
        "Content-Type: application/json",
        "",
        "{",
        '  "messages": [',
        '    { "role": "user", "content": "I need an appointment" }',
        '  ]',
        "}",
        "",
        "# Response:",
        "{",
        '  "response": "Of course! May I ask if you are a new or existing patient?",',
        '  "lead_captured": false,',
        '  "lead": null',
        "}",
    ], "Chat API example"), sp(8)]

    elems += [Paragraph("<b>Example: Save a business config</b>",
               ParagraphStyle("ex",fontSize=10,textColor=BLUE,fontName="Helvetica-Bold",leading=14,spaceAfter=4))]
    elems += [code_block([
        "POST http://localhost:8000/api/config/my_clinic",
        "Content-Type: application/json",
        "",
        "{",
        '  "business_name": "My Dental Clinic",',
        '  "industry": "dental",',
        '  "language": "Dutch",',
        '  "services": ["Check-up", "Whitening", "Braces"],',
        '  "faqs": {',
        '    "opening hours": "Monday-Friday 8-18, Saturday 9-14"',
        '  },',
        '  "qualification_questions": ["Nieuwe of bestaande patient?"],',
        '  "primary_color": "#0ea5e9"',
        "}",
    ], "Config API example")]

    elems += [sp(8)]
    elems += [tbl(s, ["Demo business ID","Pre-loaded with","Industry"],
        [["demo_dental","SmilePlus Dental Clinic — opening hours, insurance, services","Dental"],
         ["demo_realestate","Maas & Partners — valuation, fees, areas, timeline","Real estate"],
         ["demo_recruitment","TalentBridge — process, fees, candidates, guarantees","Recruitment"]],
        cw=[4*cm,9*cm,2.5*cm], hcolor=BLUE)]
    return elems + [PageBreak()]


# ═══════════════════════════════════════════════════════════
def s9_deploy(s):
    elems = [banner("9 — Deploying to Production", HexColor("#0f766e")), sp(10)]
    elems += [box(
        "Total hosting cost: €0/month. Both services run on free tiers until you have significant traffic. "
        "No credit card required for either Render or Vercel free tier.",
        bg=LGREEN, border=GREEN, label="Free hosting"
    ), sp(8)]

    elems += [sec(s, "9.1 — Backend on Render (free)"), hr(), sp(4)]
    steps_render = [
        "Push D:\\intakeai to GitHub: create a repo at github.com, then git init / git add . / git commit / git push",
        "Go to render.com → Sign up free → New → Web Service",
        "Connect your GitHub repo → Select the backend/ folder as Root Directory",
        "Set: Runtime = Python 3, Build Command = pip install -r requirements.txt, Start Command = uvicorn main:app --host 0.0.0.0 --port $PORT",
        "Add environment variable: OPENAI_API_KEY = your-key",
        "Click Deploy. Render gives you a URL like https://greetly-backend.onrender.com",
    ]
    for i, step in enumerate(steps_render, 1):
        elems += [Paragraph(f"<b>{i}.</b>  {step}",
                   ParagraphStyle("rs",fontSize=9.5,textColor=DGREY,fontName="Helvetica",
                                  leading=13,leftIndent=10,firstLineIndent=-10,spaceAfter=4))]

    elems += [sp(8), sec(s, "9.2 — Frontend on Vercel (free)"), hr(), sp(4)]
    steps_vercel = [
        "Go to vercel.com → Sign up free → Add New Project",
        "Import your GitHub repository",
        "Set Root Directory to: frontend",
        "Add environment variable: NEXT_PUBLIC_API_URL = https://your-render-url.onrender.com",
        "Click Deploy. Vercel gives you a URL like https://greetly.vercel.app",
        "Optional: connect a custom domain (greetly.io) in Vercel settings — free SSL included",
    ]
    for i, step in enumerate(steps_vercel, 1):
        elems += [Paragraph(f"<b>{i}.</b>  {step}",
                   ParagraphStyle("vs",fontSize=9.5,textColor=DGREY,fontName="Helvetica",
                                  leading=13,leftIndent=10,firstLineIndent=-10,spaceAfter=4))]

    elems += [sp(8)]
    elems += [code_block([
        "# After deploying, update widget.js data-api-url for clients:",
        '<script src="https://greetly.io/widget.js"',
        '        data-business-id="demo_dental"',
        '        data-api-url="https://greetly-backend.onrender.com"',
        '        async>',
        '</script>',
    ], "Production embed code")]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s10_embed(s):
    elems = [banner("10 — Embedding on a Client Website", BLUE), sp(10)]
    elems += [body(s,
        "After a client signs up and you configure their business in /configure, "
        "give them this one line to paste before the closing </body> tag on their website:"
    ), sp(6)]
    elems += [code_block([
        "<!-- Paste before </body> on any webpage -->",
        '<script',
        '  src="https://greetly.io/widget.js"',
        '  data-business-id="their_business_id"',
        '  data-api-url="https://your-backend.onrender.com"',
        '  async>',
        '</script>',
    ], "Client embed code"), sp(8)]
    elems += [tbl(s, ["Platform","How to add the embed code"],
        [["WordPress","Appearance → Theme Editor → footer.php, paste before </body>. Or use Insert Headers and Footers plugin."],
         ["Squarespace","Settings → Advanced → Code Injection → Footer, paste the script tag."],
         ["Wix","Settings → Custom Code → Body - end, paste the script tag."],
         ["Webflow","Project Settings → Custom Code → Footer Code, paste the script tag."],
         ["Shopify","Online Store → Themes → Edit code → theme.liquid, paste before </body>."],
         ["Custom HTML","Any .html file — paste before the closing </body> tag."]],
        cw=[3*cm,12.5*cm], hcolor=BLUE)]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s11_newbiz(s):
    elems = [banner("11 — Adding a New Business", GREEN), sp(10)]
    elems += [body(s,
        "There are two ways to add a new business: via the web UI (easiest) or via the API directly."
    ), sp(6)]

    elems += [sec(s, "Method A: Web UI (Recommended)"), hr(), sp(4)]
    for i, step in enumerate([
        "Open http://localhost:3000/configure",
        "Fill in business name, industry, language, brand colour",
        "Add services, FAQs (question + answer pairs), qualification questions",
        "Click Save & get embed code",
        "Copy the embed snippet and paste it on the client's website",
        "The business ID is auto-generated from the business name (e.g. 'Smith Law Firm' → 'smith_law_firm')",
    ], 1):
        elems += [Paragraph(f"<b>{i}.</b>  {step}",
                   ParagraphStyle("nb",fontSize=9.5,textColor=DGREY,fontName="Helvetica",
                                  leading=13,leftIndent=10,firstLineIndent=-10,spaceAfter=4))]

    elems += [sp(8), sec(s, "Method B: Direct API call"), hr(), sp(4)]
    elems += [code_block([
        "curl -X POST http://localhost:8000/api/config/smith_law_firm \\",
        "  -H 'Content-Type: application/json' \\",
        "  -d '{",
        '    "business_name": "Smith Law Firm",',
        '    "industry": "legal",',
        '    "language": "English",',
        '    "services": ["Contract review", "Employment law", "Business formation"],',
        '    "faqs": {',
        '      "free consultation": "Yes, we offer a 30-minute free initial consultation.",',
        '      "fees": "We charge €150/hour for standard matters, fixed fees for routine work."',
        '    },',
        '    "qualification_questions": [',
        '      "What type of legal matter do you need help with?",',
        '      "Is this urgent or can it wait a few days?"',
        '    ],',
        '    "primary_color": "#1e40af"',
        "  }'",
    ], "Add business via API"), sp(8)]
    elems += [box(
        "To add a demo business permanently (not just for one session), add it to "
        "backend/demo_configs.py using the same dict structure as the existing entries. "
        "This is useful for pre-built industry templates you show in demos.",
        bg=LBLUE, border=BLUE, label="Adding a permanent demo business"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s12_troubleshoot(s):
    elems = [banner("12 — Troubleshooting", RED), sp(10)]
    issues = [
        ("Backend won't start — 'ModuleNotFoundError'",
         "Run: pip install -r requirements.txt\n"
         "If still failing: pip install fastapi uvicorn openai python-dotenv pydantic"),
        ("Frontend won't start — 'Cannot find module'",
         "Run: npm install  (make sure you are in the frontend/ folder, not the root)"),
        ("Chat says 'AuthenticationError' or similar",
         "Your OPENAI_API_KEY in backend/.env is missing or wrong. "
         "Check it starts with 'sk-' and has no spaces. Make sure billing is enabled on OpenAI."),
        ("Chat widget loads but shows connection error",
         "The frontend can't reach the backend. Check: (1) backend is running on port 8000, "
         "(2) NEXT_PUBLIC_API_URL in frontend/.env.local matches the backend URL, (3) no firewall blocking localhost:8000"),
        ("Lead not appearing in dashboard after chat",
         "The AI only outputs LEAD_CAPTURED when it has collected both name AND email. "
         "Make sure you gave a full name and valid email address in the chat conversation."),
        ("'Business not found' error",
         "The business_id in the URL doesn't match any config. "
         "Use one of: demo_dental, demo_realestate, demo_recruitment — or create one via /configure first."),
        ("'uvicorn: command not found'",
         "Python scripts folder is not in PATH. Run instead: python -m uvicorn main:app --reload --port 8000"),
        ("CORS error in browser console",
         "This happens if frontend and backend are on different ports/domains without CORS config. "
         "The backend already has CORS enabled for all origins — this should not happen locally. "
         "Check that you're not running a browser extension blocking requests."),
    ]
    for title, fix in issues:
        content = [
            Paragraph(f"<b>Problem:</b> {title}",
                      ParagraphStyle("pt",fontSize=9.5,textColor=RED,fontName="Helvetica-Bold",leading=13,spaceAfter=3)),
            Paragraph(f"<b>Fix:</b> {fix}",
                      ParagraphStyle("pf",fontSize=9.5,textColor=DGREY,fontName="Helvetica",leading=13)),
        ]
        t = Table([[content]], colWidths=[W-2*MARGIN])
        t.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,-1),LGREY),("LEFTPADDING",(0,0),(-1,-1),12),
            ("RIGHTPADDING",(0,0),(-1,-1),12),("TOPPADDING",(0,0),(-1,-1),8),
            ("BOTTOMPADDING",(0,0),(-1,-1),8),("LINEBEFORE",(0,0),(0,-1),3,RED),
        ]))
        elems += [t, sp(5)]
    elems += [sp(8)]
    elems += [box(
        "Swagger UI at http://localhost:8000/docs lets you test every API endpoint interactively "
        "without writing any code. If the frontend has issues, test the backend directly here first "
        "to isolate whether the problem is in the backend or frontend.",
        bg=LBLUE, border=BLUE, label="Debug tip: use Swagger UI"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def build():
    doc = SimpleDocTemplate(OUTPUT, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
        title="Greetly — Developer Guide",
        author="Greetly")
    s = styles()
    story = []
    story += cover(s)
    story += s1_prereqs(s)
    story += s2_structure(s)
    story += s3_backend(s)
    story += s4_frontend(s)
    story += s5_env(s)
    story += s6_running(s)
    story += s7_demo(s)
    story += s8_api(s)
    story += s9_deploy(s)
    story += s10_embed(s)
    story += s11_newbiz(s)
    story += s12_troubleshoot(s)
    doc.build(story)
    print(f"Generated: {OUTPUT}")

if __name__ == "__main__":
    build()
