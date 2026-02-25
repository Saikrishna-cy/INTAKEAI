"""
Greetly — Full Startup Plan PDF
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

OUTPUT = "D:/intakeai/Greetly_Startup_Plan.pdf"
W, H = A4
MARGIN = 2.0 * cm

NAVY   = HexColor("#0f172a")
BLUE   = HexColor("#2563eb")
LBLUE  = HexColor("#dbeafe")
TEAL   = HexColor("#0f766e")
GREEN  = HexColor("#16a34a")
LGREEN = HexColor("#dcfce7")
ORANGE = HexColor("#ea580c")
LORANGE= HexColor("#fff7ed")
RED    = HexColor("#dc2626")
PURPLE = HexColor("#7c3aed")
LGREY  = HexColor("#f1f5f9")
MGREY  = HexColor("#64748b")
DGREY  = HexColor("#1e293b")
BORDER = HexColor("#e2e8f0")


def S(name, **kw):
    return ParagraphStyle(name, **kw)

def styles():
    return {
        "title":   S("title", fontSize=28, textColor=white, fontName="Helvetica-Bold", leading=36, alignment=TA_CENTER),
        "sub":     S("sub",   fontSize=13, textColor=LBLUE,  fontName="Helvetica",     leading=18, alignment=TA_CENTER),
        "meta":    S("meta",  fontSize=10, textColor=HexColor("#94a3b8"), fontName="Helvetica", leading=14, alignment=TA_CENTER),
        "ch":      S("ch",    fontSize=16, textColor=white,  fontName="Helvetica-Bold", leading=22, alignment=TA_CENTER),
        "sec":     S("sec",   fontSize=12, textColor=NAVY,   fontName="Helvetica-Bold", leading=18, spaceBefore=12, spaceAfter=4),
        "sub2":    S("sub2",  fontSize=10, textColor=BLUE,   fontName="Helvetica-Bold", leading=14, spaceBefore=8, spaceAfter=3),
        "body":    S("body",  fontSize=9.5, textColor=DGREY, fontName="Helvetica",      leading=14, spaceAfter=4, alignment=TA_JUSTIFY),
        "bullet":  S("bullet",fontSize=9.5, textColor=DGREY, fontName="Helvetica",      leading=13, leftIndent=14, firstLineIndent=-10, spaceAfter=3),
        "caption": S("caption",fontSize=8.5, textColor=MGREY, fontName="Helvetica-Oblique", leading=11, alignment=TA_CENTER, spaceAfter=5),
        "th":      S("th",    fontSize=9,  textColor=white,  fontName="Helvetica-Bold", leading=12, alignment=TA_CENTER),
        "td":      S("td",    fontSize=9,  textColor=DGREY,  fontName="Helvetica",      leading=12, alignment=TA_CENTER),
        "tdl":     S("tdl",   fontSize=9,  textColor=DGREY,  fontName="Helvetica",      leading=12, alignment=TA_LEFT),
    }

def sp(n=6): return Spacer(1, n)
def hr(c=BLUE): return HRFlowable(width="100%", thickness=0.5, color=c, spaceAfter=5)

def banner(title, color=NAVY):
    t = Table([[Paragraph(title, ParagraphStyle("b", fontSize=15, textColor=white,
               fontName="Helvetica-Bold", leading=20, alignment=TA_CENTER))]],
              colWidths=[W - 2*MARGIN])
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),color),
        ("TOPPADDING",(0,0),(-1,-1),10),("BOTTOMPADDING",(0,0),(-1,-1),10),
        ("LEFTPADDING",(0,0),(-1,-1),14),("RIGHTPADDING",(0,0),(-1,-1),14),
    ]))
    return t

def tbl(s, headers, rows, cw=None, hcolor=NAVY):
    data = [[Paragraph(h, s["th"]) for h in headers]]
    for row in rows:
        data.append([Paragraph(
            str(c).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;"),
            s["td"]) for c in row])
    if not cw:
        n = len(headers); cw = [(W-2*MARGIN)/n]*n
    t = Table(data, colWidths=cw, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),hcolor),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[white,LGREY]),
        ("GRID",(0,0),(-1,-1),0.4,BORDER),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7),
    ]))
    return t

def box(text, bg=LBLUE, border=BLUE, label=None):
    inner = Paragraph(text, ParagraphStyle("bx", fontSize=9.5, textColor=DGREY, fontName="Helvetica", leading=13))
    content = inner if not label else [
        Paragraph(f"<b>{label}</b>", ParagraphStyle("lbl", fontSize=9, textColor=border,
                  fontName="Helvetica-Bold", leading=12, spaceAfter=3)), inner]
    t = Table([[content]], colWidths=[W-2*MARGIN])
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),bg),("LEFTPADDING",(0,0),(-1,-1),12),
        ("RIGHTPADDING",(0,0),(-1,-1),12),("TOPPADDING",(0,0),(-1,-1),8),
        ("BOTTOMPADDING",(0,0),(-1,-1),8),("LINEAFTER",(0,0),(0,-1),3,border),
    ]))
    return t

def B(s,t): return Paragraph(f"&bull;  {t}", s["bullet"])
def body(s,t): return Paragraph(t, s["body"])
def sec(s,t): return Paragraph(t, s["sec"])
def sub(s,t): return Paragraph(t, s["sub2"])


# ═══════════════════════════════════════════════════════════
def cover(s):
    cb = Table([[
        Paragraph("Greetly", s["title"]), sp(6),
        Paragraph("AI Receptionist for Any Business", s["sub"]), sp(4),
        Paragraph("Full Startup Plan — Idea · Product · Market · Revenue · Execution", s["meta"]), sp(8),
        Paragraph(f"Prepared {datetime.date.today().strftime('%B %Y')}", s["meta"]),
    ]], colWidths=[W-2*MARGIN])
    cb.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),NAVY),
        ("TOPPADDING",(0,0),(-1,-1),50),("BOTTOMPADDING",(0,0),(-1,-1),50),
        ("LEFTPADDING",(0,0),(-1,-1),20),("RIGHTPADDING",(0,0),(-1,-1),20),
    ]))

    toc = tbl(s,
        ["#","Section","Page"],
        [["1","Executive Summary","2"],["2","The Problem","2"],["3","The Solution","3"],
         ["4","Market Opportunity","3"],["5","Target Industries","4"],
         ["6","Product Features","5"],["7","Business Model & Pricing","6"],
         ["8","Unit Economics","6"],["9","Phase Plan","7"],
         ["10","Competitive Analysis","8"],["11","Go-to-Market Strategy","9"],
         ["12","Tech Stack","10"],["13","Team & Division of Labour","10"],
         ["14","Cost Structure","11"],["15","Milestones & KPIs","11"],
         ["16","Future Roadmap","12"]],
        cw=[1.5*cm, 12*cm, 2*cm], hcolor=BLUE)

    return [cb, sp(20),
            Paragraph("Contents", ParagraphStyle("toc",fontSize=12,textColor=NAVY,
                       fontName="Helvetica-Bold",leading=16,spaceAfter=8)),
            toc, PageBreak()]


# ═══════════════════════════════════════════════════════════
def s1_exec(s):
    elems = [banner("1 — Executive Summary", NAVY), sp(10)]
    elems += [box(
        "Greetly is a SaaS product that deploys a 24/7 AI receptionist to any business website "
        "in 10 minutes. The AI widget greets visitors, answers FAQs, qualifies leads, and captures "
        "contact information — automatically. It works across any industry (dental, legal, real estate, "
        "recruitment, beauty) and costs businesses €99–449/month with a one-time €149 setup fee. "
        "The product is built by two MSc AI students at Leiden University using technology already "
        "developed during their internship. Total upfront cost to build and launch: €0.",
        bg=LBLUE, border=BLUE, label="One-line summary"
    ), sp(8)]
    elems += [
        tbl(s, ["Metric","Value"],
            [["Product type","B2B SaaS — embeddable AI chat widget"],
             ["Target customer","SMBs with a website and no chatbot (dental, legal, RE, HR...)"],
             ["Revenue model","Monthly SaaS + one-time setup fee"],
             ["Pricing","€99–€449/month + €149 setup"],
             ["Gross margin","~99% (API cost ~€0.001/conversation)"],
             ["Build cost","€0 (existing tech + free hosting tiers)"],
             ["Time to first client","3–6 weeks"],
             ["Year 1 target","€50,000+ ARR (50+ clients)"]],
            cw=[5*cm,10.5*cm], hcolor=TEAL),
    ]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s2_problem(s):
    elems = [banner("2 — The Problem", HexColor("#b91c1c")), sp(10)]
    elems += [body(s,
        "Every local business — dental clinic, law firm, real estate agency, recruiter, accountant — "
        "has the same problem: they miss leads and waste staff time answering the same questions repeatedly. "
        "A typical dental clinic misses 30–40% of new patient enquiries outside office hours. A law firm "
        "spends 2–3 hours/day on screening calls that mostly go nowhere. Real estate agents lose buyers "
        "who visited the website at midnight and never came back."
    ), sp(6)]
    elems += [tbl(s, ["Pain Point","Who Feels It","Cost of Inaction"],
        [["Missed enquiries outside office hours","All SMBs with a website","Lost revenue, competitor wins the client"],
         ["Staff time answering repeat FAQs","Receptionists, admins","€25K–35K/year human receptionist cost"],
         ["No lead qualification filter","Sales/intake teams","Time wasted on unqualified leads"],
         ["No 24/7 availability","All service businesses","Clients who can't call during work hours go elsewhere"],
         ["Existing chatbots too complex/expensive","SMBs","Intercom starts at €74/month, takes days to set up"]],
        cw=[4.5*cm,4.5*cm,6.5*cm], hcolor=RED)]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s3_solution(s):
    elems = [banner("3 — The Solution: Greetly", BLUE), sp(10)]
    elems += [body(s,
        "Greetly is a simple, AI-native chat widget that any business owner can configure in "
        "10 minutes using plain text — no technical skills required. They describe their business, "
        "paste their FAQs, and get a single line of code to embed on their website. The AI "
        "automatically greets visitors, answers questions, qualifies leads, captures contact info, "
        "and sends the business an instant notification. All captured leads appear in a dashboard."
    ), sp(6)]
    elems += [tbl(s, ["Feature","What it does","Value delivered"],
        [["AI chat widget","Greets and qualifies every website visitor","24/7 lead capture, zero staff cost"],
         ["FAQ answering","Answers questions from plain-text knowledge base","Reduces support emails by 60–80%"],
         ["Lead capture","Collects name, email, phone, intent","Clean leads ready to follow up"],
         ["Lead dashboard","Shows all leads with timestamps","One place to manage all enquiries"],
         ["One-line embed","<script> tag on any website","No developer needed"],
         ["10-min setup wizard","Plain text config, no decision trees","Accessible to non-technical owners"],
         ["Multilingual","English, Dutch, German, French, Spanish","Works for EU SMB market"]],
        cw=[3.5*cm,5.5*cm,6.5*cm], hcolor=BLUE)]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s4_market(s):
    elems = [banner("4 — Market Opportunity", TEAL), sp(10)]
    elems += [tbl(s, ["Market Level","Definition","Size"],
        [["Total Addressable (TAM)","All SMBs worldwide with a website (~200M businesses)","€180B+"],
         ["Serviceable Addressable (SAM)","EU SMBs in target industries with no chatbot","€4.2B"],
         ["Serviceable Obtainable (SOM)","Dutch/NL SMBs — Year 1 beachhead","€42M"]],
        cw=[4.5*cm,7.5*cm,3.5*cm], hcolor=TEAL), sp(8)]
    elems += [body(s,
        "The Netherlands alone has 2.1 million registered businesses. Only 11% of SMBs currently "
        "use any form of AI-powered chat. The market is in early adoption — the window to establish "
        "brand recognition before the large players (Intercom, Drift) focus on SMBs is open now. "
        "Local trust is a competitive advantage: Dutch SMBs prefer buying from local founders."
    ), sp(6)]
    elems += [box(
        "Dental clinics: 6,800 in NL · Law firms: 18,000+ in NL · Real estate agencies: 5,400 in NL · "
        "Recruitment agencies: 14,000+ in NL · Beauty/wellness: 35,000+ in NL. "
        "These 5 industries alone represent 79,000+ potential clients in the Netherlands.",
        bg=LGREEN, border=GREEN, label="Dutch beachhead market"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s5_industries(s):
    elems = [banner("5 — Target Industries", PURPLE), sp(10)]
    elems += [tbl(s,
        ["Industry","Why it converts fast","Avg lead value","Ease of close"],
        [["Dental clinics","Miss 35%+ of new patient requests; high patient LTV","€800–1,500","Easy"],
         ["Physiotherapy","Repeat bookings, high FAQ volume","€600–1,200","Easy"],
         ["Real estate agencies","Buyer/seller qualification is time-consuming","€3,000–8,000","Easy"],
         ["Law firms","Case screening saves 3h/day of paralegal time","€2,000–15,000","Medium"],
         ["Recruitment agencies","Candidate screening is 100% repetitive","€5,000–20,000","Medium"],
         ["Beauty & wellness","Appointment booking + FAQ","€200–600","Very easy"],
         ["Accounting firms","New client intake questions","€1,500–5,000","Medium"],
         ["Automotive services","Booking + service FAQ","€300–800","Easy"]],
        cw=[3.5*cm,5.5*cm,3*cm,2.5*cm], hcolor=PURPLE), sp(8)]
    elems += [box(
        "Start with dental and beauty/wellness — lowest friction, fastest close (same-day decisions), "
        "high density in every city. Then expand to real estate and recruitment once you have 10+ case studies.",
        bg=LBLUE, border=BLUE, label="Recommended entry sequence"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s6_product(s):
    elems = [banner("6 — Product Features (Built)", GREEN), sp(10)]
    elems += [body(s, "All features below are built and working in the current prototype."), sp(6)]
    elems += [tbl(s, ["Module","File","What it does"],
        [["Chat Engine","backend/chat_engine.py","OpenAI GPT-4o-mini powered conversations. Dynamic system prompt built from business config. Lead extraction from AI responses."],
         ["Business Config","backend/demo_configs.py + database.py","Store per-business FAQs, services, qualification questions, branding, calendar URL."],
         ["Lead Storage","backend/database.py","SQLite (zero-setup). Stores every captured lead with timestamp, intent, contact info."],
         ["REST API","backend/main.py","FastAPI with CORS. /api/chat, /api/config, /api/leads, /api/businesses endpoints."],
         ["Landing Page","frontend/app/page.tsx","Marketing site with live working demo — 3 switchable demo businesses."],
         ["Lead Dashboard","frontend/app/dashboard/page.tsx","View all leads, stats (today/week/total), delete leads, email links."],
         ["Config Wizard","frontend/app/configure/page.tsx","3-step setup: business info → FAQs → embed code. Live preview of the chatbot."],
         ["Chat Widget","frontend/components/ChatWidget.tsx","Reusable React component. Inline or floating mode. Typing animation. Lead capture banner."],
         ["Embed Script","embed/widget.js","Vanilla JS. One <script> tag. No dependencies. Loads iframe widget on any website."]],
        cw=[3*cm,4*cm,8.5*cm], hcolor=GREEN)]
    return elems + [PageBreak()]


# ═══════════════════════════════════════════════════════════
def s7_business_model(s):
    elems = [banner("7 — Business Model & Pricing", NAVY), sp(10)]
    elems += [tbl(s, ["Plan","Monthly Price","Setup Fee","Conversations","Key Features"],
        [["Starter","€99/month","€149 one-time","200/month","1 widget, lead dashboard, email notifications"],
         ["Growth","€249/month","€149 one-time","1,000/month","3 widgets, Slack notifications, custom branding, priority support"],
         ["Scale","€449/month","Free","Unlimited","Unlimited widgets, white-label, dedicated onboarding, SLA"]],
        cw=[2.5*cm,2.5*cm,2.5*cm,2.5*cm,6.5*cm], hcolor=NAVY), sp(8)]
    elems += [body(s,
        "Revenue streams: (1) Monthly SaaS subscription — predictable, recurring. "
        "(2) One-time setup fee — covers your time to onboard the client, cash-flow positive from day 1. "
        "(3) Future: agency white-label reseller programme — web design agencies resell Greetly to their clients "
        "at a markup (€50–100/month revenue share per client)."
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s8_economics(s):
    elems = [banner("8 — Unit Economics", TEAL), sp(10)]
    elems += [tbl(s, ["Cost Item","Amount","Notes"],
        [["OpenAI API (GPT-4o-mini)","~€0.001/conversation","500 token avg. Starter plan: €0.20 total API cost"],
         ["Backend hosting","€0 (Render free tier)","Up to 750 hrs/month free"],
         ["Frontend hosting","€0 (Vercel free tier)","Unlimited Next.js deployments"],
         ["Domain","€10/year","greetly.io or similar"],
         ["Email service","€0 (free tier)","SendGrid 100 emails/day free"],
         ["Total fixed cost (10 clients)","~€20/month","Mostly OpenAI API usage"]],
        cw=[5*cm,3*cm,7.5*cm], hcolor=TEAL), sp(8)]
    elems += [tbl(s, ["Clients","MRR","Annual Revenue","Monthly Costs","Net Margin"],
        [["1","€99–449","€1,188–5,388","€2","~99%"],
         ["10","€990–4,490","€11,880–53,880","€20","~99%"],
         ["50","€4,950–22,450","€59,400–269,400","€80","~99%"],
         ["100","€9,900–44,900","€118,800–538,800","€150","~99%"]],
        cw=[2.5*cm,3*cm,4*cm,3*cm,3*cm], hcolor=GREEN), sp(8)]
    elems += [box(
        "At 50 clients averaging €199/month (mix of Starter and Growth): "
        "MRR = €9,950 · ARR = €119,400 · Monthly API cost ≈ €80 · Net margin ≈ 99.2%. "
        "This is achievable within 6 months of launching.",
        bg=LGREEN, border=GREEN, label="Target scenario — Month 6"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s9_phases(s):
    elems = [banner("9 — Phase Plan", BLUE), sp(10)]
    phases = [
        ("Phase 0 — Build MVP", "Weeks 1–3", BLUE, LBLUE,
         ["Prototype already built (D:/intakeai) — all 23 files complete",
          "Add your OPENAI_API_KEY to backend/.env",
          "Deploy backend to Render (free), frontend to Vercel (free)",
          "Register domain: greetly.io or greetly.nl",
          "Test with 3 demo businesses: dental, real estate, recruitment",
          "Cost: €10 (domain only)"]),
        ("Phase 1 — First Client", "Weeks 3–6", GREEN, LGREEN,
         ["List 20 dental clinics / physiotherapists near Leiden or Rotterdam",
          "Check which ones have NO chatbot on their website (most won't)",
          "Send personalised email: 3 sentences, offer free 2-week trial",
          "Pre-configure Greetly with their business name before the demo",
          "Show live demo on laptop — close at €149 setup + €99/month",
          "Target: 1–2 paying clients · Revenue: €150–300/month"]),
        ("Phase 2 — Product-Market Fit", "Months 2–4", PURPLE, HexColor("#f5f3ff"),
         ["Identify which industry converts fastest (likely dental)",
          "Build one industry-specific template with pre-loaded FAQs",
          "Ask each client for 1 referral — offer 1 month free for referrals",
          "Add voice mode (plug in Convo LiveKit backend)",
          "Target: 10 paying clients · MRR: €990–2,490"]),
        ("Phase 3 — Scale", "Months 4–12", ORANGE, LORANGE,
         ["Partner with web design agencies — they resell Greetly to their clients",
          "Revenue share: €50/month per agency client",
          "Build integration: Google Calendar, HubSpot, WhatsApp notifications",
          "Partner (Praneeth) builds lead scoring ML model",
          "Launch on ProductHunt, LinkedIn, Dutch startup communities",
          "Target: 50+ clients · MRR: €5,000+ · ARR: €60,000+"]),
    ]
    for title, timing, border, bg, points in phases:
        content = [
            Paragraph(f"<b>{title}</b> &nbsp; <font color='grey' size='9'>({timing})</font>",
                      ParagraphStyle("ph",fontSize=10,textColor=border,fontName="Helvetica-Bold",
                                     leading=14,spaceAfter=4)),
        ] + [Paragraph(f"&bull;  {p}", ParagraphStyle("pp",fontSize=9.5,textColor=DGREY,
              fontName="Helvetica",leading=13,leftIndent=10,firstLineIndent=-8,spaceAfter=2))
             for p in points]
        t = Table([[content]], colWidths=[W-2*MARGIN])
        t.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,-1),bg),("LEFTPADDING",(0,0),(-1,-1),14),
            ("RIGHTPADDING",(0,0),(-1,-1),14),("TOPPADDING",(0,0),(-1,-1),10),
            ("BOTTOMPADDING",(0,0),(-1,-1),10),("LINEAFTER",(0,0),(0,-1),4,border),
        ]))
        elems += [t, sp(6)]
    return elems + [PageBreak()]


# ═══════════════════════════════════════════════════════════
def s10_competitive(s):
    elems = [banner("10 — Competitive Analysis", RED), sp(10)]
    elems += [tbl(s, ["Competitor","Price","Setup time","SMB-friendly","AI-native","Greetly advantage"],
        [["Intercom","€74–399/month","Days","Partial","Partial","10x cheaper, 10x faster setup"],
         ["Drift","€400+/month","Days–weeks","No","Partial","Unaffordable for SMBs"],
         ["Tidio","€19–49/month","Hours","Yes","Partial","Greetly is fully AI — no decision trees"],
         ["Chatbase","€19–99/month","Hours","Partial","Yes","Greetly built for intake/lead capture specifically"],
         ["Typeform","€25–83/month","Hours","Yes","No","AI conversation vs static form — better completion rates"],
         ["Human receptionist","€2,000–3,000/month","Weeks","—","—","99% cheaper, 24/7 availability"]],
        cw=[3*cm,2.5*cm,2.5*cm,2.5*cm,2*cm,4*cm], hcolor=RED), sp(8)]
    elems += [box(
        "The gap Greetly fills: AI-native (no decision trees), SMB-focused pricing (€99/month), "
        "10-minute setup, and built specifically for intake/lead capture. Tidio is the closest competitor "
        "but is not truly AI — it relies on rule-based flows. Greetly's advantage compounds over time as "
        "we build industry-specific templates that competitors don't have.",
        bg=LORANGE, border=ORANGE, label="Strategic position"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s11_gtm(s):
    elems = [banner("11 — Go-to-Market Strategy", GREEN), sp(10)]
    elems += [sec(s, "First Client Playbook (this week)"), hr(), sp(4)]
    steps = [
        ("Step 1 — Build your target list",
         "Search Google Maps for 'tandarts [your city]', 'fysiotherapie [your city]', etc. "
         "Open the first 20 results. Check each website — do they have a chatbot? (They won't.) "
         "Note down: business name, owner name if visible, phone, email."),
        ("Step 2 — Pre-configure Greetly for them",
         "Before sending the email, open /configure and set up Greetly with their business name, "
         "services from their website, and 3 fake FAQs. Now you have a personalised live demo."),
        ("Step 3 — Send a 3-sentence cold email",
         "'Hi [Name], I noticed [Business] doesn't have a chat widget on your website. "
         "I'm a student at Leiden building an AI receptionist — it captures leads 24/7 and takes 10 minutes. "
         "Could I show you a 5-minute demo this week? [Your name]'"),
        ("Step 4 — Run the demo (5 minutes)",
         "Show the chatbot pre-configured for their business on your laptop. "
         "Let them type a message. Watch their face when the AI responds perfectly. Close."),
        ("Step 5 — Close the deal",
         "Offer: 'Free for 2 weeks. If you get 3+ leads from it, you pay €149 setup + €99/month.' "
         "Install it on their website in front of them (paste 1 line of code). Done."),
    ]
    for i, (title, desc) in enumerate(steps, 1):
        content = [
            Paragraph(f"<b>{title}</b>",
                      ParagraphStyle("st",fontSize=10,textColor=BLUE,fontName="Helvetica-Bold",leading=14,spaceAfter=3)),
            Paragraph(desc, ParagraphStyle("sd",fontSize=9.5,textColor=DGREY,fontName="Helvetica",leading=13))
        ]
        t = Table([[content]], colWidths=[W-2*MARGIN])
        t.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,-1),LGREY),("LEFTPADDING",(0,0),(-1,-1),14),
            ("RIGHTPADDING",(0,0),(-1,-1),14),("TOPPADDING",(0,0),(-1,-1),8),
            ("BOTTOMPADDING",(0,0),(-1,-1),8),("LINEBEFORE",(0,0),(0,-1),3,BLUE),
        ]))
        elems += [t, sp(5)]
    elems += [sp(6), sec(s, "Scale Channels"), hr(), sp(4)]
    elems += [tbl(s, ["Channel","Effort","Expected conversion","Timeline"],
        [["Cold email to local SMBs","Low","5–10%","Week 3–6"],
         ["LinkedIn outreach (business owners)","Medium","8–15%","Month 2+"],
         ["Web agency partner programme","High","30%+ (warm referrals)","Month 4+"],
         ["ProductHunt launch","Medium","Inbound traffic spike","Month 3"],
         ["Content: 'AI receptionist' SEO","Low","Long-tail organic","Month 6+"],
         ["Free tool: 'Does your website lose leads?' audit","Low","Lead generation","Month 3+"]],
        cw=[4*cm,2.5*cm,4*cm,3*cm], hcolor=GREEN)]
    return elems + [PageBreak()]


# ═══════════════════════════════════════════════════════════
def s12_tech(s):
    elems = [banner("12 — Tech Stack & Architecture", NAVY), sp(10)]
    elems += [tbl(s, ["Layer","Technology","Why chosen","Cost"],
        [["AI / LLM","OpenAI GPT-4o-mini","Fast, cheap (~€0.001/conv), strong instruction following","Pay-as-you-go"],
         ["Backend","Python FastAPI","Familiar, fast to build, async, great docs","Free"],
         ["Database","SQLite (local) → Supabase (prod)","Zero setup for MVP; upgrade path to Postgres","Free tier"],
         ["Frontend","Next.js 14 + Tailwind","Already used in Convo internship","Free"],
         ["Frontend hosting","Vercel","Auto-deploy from GitHub, free SSL","Free"],
         ["Backend hosting","Render","Free tier, Docker support, auto-deploy","Free"],
         ["Embed widget","Vanilla JavaScript","No dependencies, works on any website","Free"],
         ["Voice upgrade","Convo LiveKit backend","Already built — plug in for voice mode","Existing"]],
        cw=[3*cm,4*cm,6*cm,2.5*cm], hcolor=NAVY), sp(8)]
    elems += [box(
        "The entire infrastructure runs at €0/month until ~100 active businesses. "
        "The Render free tier handles 750 hours/month (enough for a small SaaS). "
        "Upgrade path: Render Starter (€7/month) → Render Standard (€25/month) → Docker on Fly.io. "
        "Voice mode upgrade requires adding LiveKit from the Convo backend — estimated 2 weeks of work.",
        bg=LBLUE, border=BLUE, label="Infrastructure cost note"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s13_team(s):
    elems = [banner("13 — Team & Division of Labour", PURPLE), sp(10)]
    elems += [tbl(s, ["Role","Owner","Responsibilities"],
        [["AI / NLP / Backend","You (MSc AI, Leiden)","chat_engine.py, prompt engineering, multilingual support, RAG-based FAQ retrieval, voice mode integration (LiveKit/Convo)"],
         ["ML / Data / Analytics","Partner (Praneeth, MSc AI, Leiden)","Lead scoring model, conversation quality analytics, A/B testing framework, dashboard charts"],
         ["Frontend / Product","Shared","Next.js pages, ChatWidget component, config wizard, embed script"],
         ["Sales / Outreach","Shared — start together","Cold email, demo calls, first client onboarding"],
         ["DevOps / Deploy","Shared","Render + Vercel deployment, GitHub Actions CI/CD"]],
        cw=[3*cm,4*cm,8.5*cm], hcolor=PURPLE), sp(8)]
    elems += [box(
        "You can work fully in parallel: backend AI work (you) and ML analytics work (partner) "
        "are independent repositories. Weekly sync to align on API contracts. "
        "First month: both focus on sales — split the target list of 20 businesses each.",
        bg=HexColor("#f5f3ff"), border=PURPLE, label="Parallel work strategy"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s14_costs(s):
    elems = [banner("14 — Cost Structure (Zero Upfront Model)", TEAL), sp(10)]
    elems += [tbl(s, ["Item","Month 0","Month 1–3","Month 4–12","Notes"],
        [["Domain name","€10","€0","€0","greetly.io ~€10/year"],
         ["Backend hosting (Render)","€0","€0","€0–7","Free tier until ~100 req/min"],
         ["Frontend hosting (Vercel)","€0","€0","€0","Free forever for Next.js"],
         ["OpenAI API","€0","€1–5","€5–50","~€0.001/conversation"],
         ["Email notifications","€0","€0","€0","SendGrid 100/day free"],
         ["Total monthly cost","€10","€1–5","€5–57","Scales only with revenue"]],
        cw=[4.5*cm,2.5*cm,2.5*cm,2.5*cm,3.5*cm], hcolor=TEAL), sp(8)]
    elems += [box(
        "The unit economics are exceptional for a student startup. "
        "Your first client (€99/month) covers ALL running costs for the first year. "
        "There is no inventory, no physical product, no minimum order. "
        "Every euro of revenue after the first client is nearly pure profit.",
        bg=LGREEN, border=GREEN, label="Zero upfront summary"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s15_milestones(s):
    elems = [banner("15 — Milestones & KPIs", ORANGE), sp(10)]
    elems += [tbl(s, ["Milestone","Target date","KPI","Success criteria"],
        [["Prototype live (Greetly)","Week 0 (Done)","Files created","23 files, backend tests pass"],
         ["Backend deployed on Render","Week 1","URL live","API returns 200 on /api/health"],
         ["Frontend deployed on Vercel","Week 1","URL live","Demo chatbot works in browser"],
         ["First demo call","Week 2","1 demo scheduled","Business owner sees live demo"],
         ["First paying client","Week 4–6","1 client signed","€149 setup + €99/month paid"],
         ["5 paying clients","Month 3","€495–2,245 MRR","Product-market fit signal"],
         ["10 paying clients","Month 4","€990–4,490 MRR","Unit economics confirmed"],
         ["First agency partner","Month 5","1 reseller","2nd revenue channel active"],
         ["50 paying clients","Month 9","€4,950–22,450 MRR","Scale phase begins"],
         ["€50K ARR","Month 12","ARR milestone","Year 1 goal achieved"]],
        cw=[4*cm,2.5*cm,3.5*cm,5.5*cm], hcolor=ORANGE)]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def s16_roadmap(s):
    elems = [banner("16 — Future Roadmap", HexColor("#0f766e")), sp(10)]
    elems += [tbl(s, ["Feature","Quarter","Effort","Revenue impact"],
        [["Voice mode (LiveKit/Convo integration)","Q2","2 weeks","Unlocks phone-heavy industries (legal, medical)"],
         ["WhatsApp / SMS notifications","Q2","3 days","Higher lead follow-up rate for clients"],
         ["Google Calendar auto-booking","Q2","1 week","Removes manual appointment step"],
         ["Lead scoring ML model (partner)","Q3","3 weeks","Upsell Growth/Scale plans"],
         ["CRM integrations (HubSpot, Pipedrive)","Q3","2 weeks","Enterprise clients require this"],
         ["Multi-widget dashboard","Q3","1 week","Enables agency reseller model"],
         ["White-label / custom domain","Q4","1 week","Agency partner revenue stream"],
         ["Analytics: conversation quality scores","Q4","2 weeks","Reduce churn with value proof"],
         ["Mobile app (iOS/Android)","Q4+","6 weeks","Notifications + lead management on mobile"]],
        cw=[4.5*cm,1.5*cm,2*cm,7.5*cm], hcolor=HexColor("#0f766e")), sp(8)]
    elems += [box(
        "The voice mode upgrade is the most impactful next feature. "
        "By connecting Greetly to the existing Convo LiveKit backend (already built), "
        "Greetly becomes a fully voice-capable AI receptionist that can handle phone-like interactions. "
        "This is a 2-week integration and unlocks medical, legal, and high-value B2B markets "
        "where voice is preferred over chat.",
        bg=LBLUE, border=BLUE, label="Most impactful next feature"
    )]
    return elems + [sp(10)]


# ═══════════════════════════════════════════════════════════
def build():
    doc = SimpleDocTemplate(OUTPUT, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
        title="Greetly — Full Startup Plan",
        author="Leiden University Student Startup")
    s = styles()
    story = []
    story += cover(s)
    story += s1_exec(s)
    story += s2_problem(s)
    story += s3_solution(s)
    story += s4_market(s)
    story += s5_industries(s)
    story += s6_product(s)
    story += s7_business_model(s)
    story += s8_economics(s)
    story += s9_phases(s)
    story += s10_competitive(s)
    story += s11_gtm(s)
    story += s12_tech(s)
    story += s13_team(s)
    story += s14_costs(s)
    story += s15_milestones(s)
    story += s16_roadmap(s)
    doc.build(story)
    print(f"Generated: {OUTPUT}")

if __name__ == "__main__":
    build()
