"use client";
import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { ChatWidget } from "@/components/ChatWidget";
import {
  Plus, Trash2, Save, Code2, CheckCircle, Eye,
  Zap, Building2, Globe, MessageSquare
} from "lucide-react";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const INDUSTRY_OPTIONS = [
  "dental", "medical", "physiotherapy", "real estate", "recruitment",
  "legal", "accounting", "beauty & wellness", "automotive", "education", "general",
];

interface FAQ { q: string; a: string }

export default function Configure() {
  const [step, setStep] = useState(1);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [embedCode, setEmbedCode] = useState("");
  const [previewKey, setPreviewKey] = useState(0);

  const [config, setConfig] = useState({
    business_name: "",
    industry: "general",
    language: "English",
    primary_color: "#2563eb",
    services: [""] as string[],
    faqs: [{ q: "", a: "" }] as FAQ[],
    qualification_questions: [""] as string[],
    calendar_url: "",
    notification_email: "",
  });

  // The business_id derived from business name (slug)
  const bizId = config.business_name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .slice(0, 40) || "my_business";

  const handleSave = async () => {
    if (!config.business_name) {
      alert("Please enter a business name first.");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        ...config,
        services: config.services.filter(Boolean),
        qualification_questions: config.qualification_questions.filter(Boolean),
        faqs: config.faqs.reduce((acc: Record<string, string>, f) => {
          if (f.q && f.a) acc[f.q] = f.a;
          return acc;
        }, {}),
      };
      const res = await fetch(`${API_URL}/api/config/${bizId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      setEmbedCode(data.embed_snippet || "");
      setSaved(true);
      setStep(3);
    } catch {
      alert("Failed to save. Make sure the backend is running.");
    } finally {
      setSaving(false);
    }
  };

  const updateService = (i: number, val: string) => {
    const s = [...config.services];
    s[i] = val;
    setConfig({ ...config, services: s });
  };
  const removeService = (i: number) => setConfig({ ...config, services: config.services.filter((_, j) => j !== i) });

  const updateFaq = (i: number, field: "q" | "a", val: string) => {
    const f = [...config.faqs];
    f[i] = { ...f[i], [field]: val };
    setConfig({ ...config, faqs: f });
  };
  const removeFaq = (i: number) => setConfig({ ...config, faqs: config.faqs.filter((_, j) => j !== i) });

  const updateQuestion = (i: number, val: string) => {
    const q = [...config.qualification_questions];
    q[i] = val;
    setConfig({ ...config, qualification_questions: q });
  };
  const removeQuestion = (i: number) => setConfig({ ...config, qualification_questions: config.qualification_questions.filter((_, j) => j !== i) });

  const inputCls = "w-full px-3 py-2.5 rounded-xl border border-slate-200 text-sm text-slate-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-300 focus:border-blue-400 transition-all";
  const labelCls = "block text-xs font-semibold text-slate-600 mb-1.5 uppercase tracking-wide";

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar />
      <div className="max-w-6xl mx-auto px-6 py-10">
        <div className="mb-8">
          <h1 className="text-2xl font-bold text-slate-900">Configure your AI</h1>
          <p className="text-slate-500 text-sm mt-1">Tell the AI about your business — no code required.</p>
        </div>

        {/* Steps */}
        <div className="flex items-center gap-2 mb-8">
          {[
            { n: 1, label: "Business info" },
            { n: 2, label: "FAQs & questions" },
            { n: 3, label: "Embed & go live" },
          ].map(({ n, label }, i) => (
            <div key={n} className="flex items-center gap-2">
              <button
                onClick={() => n <= (saved ? 3 : 2) && setStep(n)}
                className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition-colors ${
                  step === n
                    ? "bg-blue-600 text-white"
                    : n < step
                    ? "bg-green-100 text-green-700"
                    : "bg-white text-slate-400 border border-slate-200"
                }`}
              >
                {n < step ? <CheckCircle size={14} /> : <span className="w-4 h-4 flex items-center justify-center rounded-full border border-current text-xs">{n}</span>}
                {label}
              </button>
              {i < 2 && <div className="w-6 h-px bg-slate-300" />}
            </div>
          ))}
        </div>

        <div className="grid lg:grid-cols-2 gap-8 items-start">
          {/* Form */}
          <div className="space-y-6">
            {step === 1 && (
              <>
                <div className="bg-white rounded-2xl p-6 border border-slate-200">
                  <h2 className="font-semibold text-slate-900 mb-5 flex items-center gap-2">
                    <Building2 size={18} className="text-blue-600" /> Basic information
                  </h2>
                  <div className="space-y-4">
                    <div>
                      <label className={labelCls}>Business name *</label>
                      <input
                        className={inputCls}
                        placeholder="e.g. SmilePlus Dental"
                        value={config.business_name}
                        onChange={(e) => setConfig({ ...config, business_name: e.target.value })}
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className={labelCls}>Industry</label>
                        <select
                          className={inputCls}
                          value={config.industry}
                          onChange={(e) => setConfig({ ...config, industry: e.target.value })}
                        >
                          {INDUSTRY_OPTIONS.map((o) => (
                            <option key={o} value={o}>{o.charAt(0).toUpperCase() + o.slice(1)}</option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className={labelCls}>Language</label>
                        <select
                          className={inputCls}
                          value={config.language}
                          onChange={(e) => setConfig({ ...config, language: e.target.value })}
                        >
                          {["English", "Dutch", "German", "French", "Spanish"].map((l) => (
                            <option key={l}>{l}</option>
                          ))}
                        </select>
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className={labelCls}>Brand colour</label>
                        <div className="flex items-center gap-2">
                          <input type="color" value={config.primary_color}
                            onChange={(e) => setConfig({ ...config, primary_color: e.target.value })}
                            className="w-10 h-10 rounded-lg border border-slate-200 cursor-pointer p-1" />
                          <input className={`${inputCls} flex-1`} value={config.primary_color}
                            onChange={(e) => setConfig({ ...config, primary_color: e.target.value })} />
                        </div>
                      </div>
                      <div>
                        <label className={labelCls}>Notification email</label>
                        <input className={inputCls} placeholder="you@company.com" type="email"
                          value={config.notification_email}
                          onChange={(e) => setConfig({ ...config, notification_email: e.target.value })} />
                      </div>
                    </div>
                    <div>
                      <label className={labelCls}>Booking / calendar URL</label>
                      <input className={inputCls} placeholder="https://calendly.com/your-link"
                        value={config.calendar_url}
                        onChange={(e) => setConfig({ ...config, calendar_url: e.target.value })} />
                    </div>
                  </div>
                </div>

                <div className="bg-white rounded-2xl p-6 border border-slate-200">
                  <h2 className="font-semibold text-slate-900 mb-4 flex items-center gap-2">
                    <Globe size={18} className="text-blue-600" /> Services offered
                  </h2>
                  <div className="space-y-2">
                    {config.services.map((s, i) => (
                      <div key={i} className="flex gap-2">
                        <input className={`${inputCls} flex-1`} placeholder={`Service ${i + 1}`}
                          value={s} onChange={(e) => updateService(i, e.target.value)} />
                        <button onClick={() => removeService(i)}
                          className="p-2 text-slate-400 hover:text-red-500 rounded-lg hover:bg-red-50 transition-colors">
                          <Trash2 size={14} />
                        </button>
                      </div>
                    ))}
                    <button onClick={() => setConfig({ ...config, services: [...config.services, ""] })}
                      className="flex items-center gap-1.5 text-sm text-blue-600 hover:text-blue-700 font-medium">
                      <Plus size={14} /> Add service
                    </button>
                  </div>
                </div>

                <button onClick={() => setStep(2)}
                  className="w-full py-3 bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded-xl transition-colors">
                  Continue to FAQs →
                </button>
              </>
            )}

            {step === 2 && (
              <>
                <div className="bg-white rounded-2xl p-6 border border-slate-200">
                  <h2 className="font-semibold text-slate-900 mb-4 flex items-center gap-2">
                    <MessageSquare size={18} className="text-blue-600" /> Frequently asked questions
                  </h2>
                  <p className="text-xs text-slate-400 mb-4">The AI will answer these questions automatically.</p>
                  <div className="space-y-4">
                    {config.faqs.map((f, i) => (
                      <div key={i} className="space-y-1.5 p-3 bg-slate-50 rounded-xl">
                        <input className={inputCls} placeholder="Question e.g. What are your opening hours?"
                          value={f.q} onChange={(e) => updateFaq(i, "q", e.target.value)} />
                        <textarea className={`${inputCls} resize-none`} rows={2}
                          placeholder="Answer..."
                          value={f.a} onChange={(e) => updateFaq(i, "a", e.target.value)} />
                        <button onClick={() => removeFaq(i)}
                          className="flex items-center gap-1 text-xs text-red-400 hover:text-red-600">
                          <Trash2 size={12} /> Remove
                        </button>
                      </div>
                    ))}
                    <button onClick={() => setConfig({ ...config, faqs: [...config.faqs, { q: "", a: "" }] })}
                      className="flex items-center gap-1.5 text-sm text-blue-600 font-medium">
                      <Plus size={14} /> Add FAQ
                    </button>
                  </div>
                </div>

                <div className="bg-white rounded-2xl p-6 border border-slate-200">
                  <h2 className="font-semibold text-slate-900 mb-4 flex items-center gap-2">
                    <Zap size={18} className="text-blue-600" /> Qualification questions
                  </h2>
                  <p className="text-xs text-slate-400 mb-4">The AI will ask these to understand what each visitor needs.</p>
                  <div className="space-y-2">
                    {config.qualification_questions.map((q, i) => (
                      <div key={i} className="flex gap-2">
                        <input className={`${inputCls} flex-1`}
                          placeholder={`e.g. Are you a new or existing patient?`}
                          value={q} onChange={(e) => updateQuestion(i, e.target.value)} />
                        <button onClick={() => removeQuestion(i)}
                          className="p-2 text-slate-400 hover:text-red-500 rounded-lg hover:bg-red-50 transition-colors">
                          <Trash2 size={14} />
                        </button>
                      </div>
                    ))}
                    <button onClick={() => setConfig({ ...config, qualification_questions: [...config.qualification_questions, ""] })}
                      className="flex items-center gap-1.5 text-sm text-blue-600 font-medium">
                      <Plus size={14} /> Add question
                    </button>
                  </div>
                </div>

                <div className="flex gap-3">
                  <button onClick={() => setStep(1)}
                    className="flex-1 py-3 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 font-semibold rounded-xl transition-colors">
                    ← Back
                  </button>
                  <button onClick={handleSave} disabled={saving || !config.business_name}
                    className="flex-1 py-3 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-semibold rounded-xl transition-colors flex items-center justify-center gap-2">
                    <Save size={16} />
                    {saving ? "Saving..." : "Save & get embed code"}
                  </button>
                </div>
              </>
            )}

            {step === 3 && (
              <div className="space-y-6">
                <div className="bg-green-50 rounded-2xl p-6 border border-green-200">
                  <div className="flex items-center gap-2 mb-2">
                    <CheckCircle size={20} className="text-green-600" />
                    <h2 className="font-semibold text-green-900">Your AI is live!</h2>
                  </div>
                  <p className="text-sm text-green-700">Paste this one line of code before the closing &lt;/body&gt; tag on your website.</p>
                </div>

                <div className="bg-slate-900 rounded-2xl p-5 border border-slate-700">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2 text-slate-400 text-xs">
                      <Code2 size={13} />
                      Embed code
                    </div>
                    <button
                      onClick={() => navigator.clipboard.writeText(embedCode)}
                      className="text-xs text-blue-400 hover:text-blue-300 font-medium"
                    >
                      Copy
                    </button>
                  </div>
                  <code className="text-green-400 text-xs font-mono leading-relaxed break-all">
                    {embedCode || `<script src="https://greetly.io/widget.js" data-business-id="${bizId}" async></script>`}
                  </code>
                </div>

                <div className="bg-white rounded-2xl p-5 border border-slate-200">
                  <h3 className="font-semibold text-slate-900 mb-3 flex items-center gap-2">
                    <Eye size={16} className="text-blue-600" /> Preview your widget
                  </h3>
                  <button
                    onClick={() => setPreviewKey(k => k + 1)}
                    className="flex items-center gap-1.5 text-sm text-blue-600 font-medium mb-4"
                  >
                    <RefreshCw size={13} /> Restart conversation
                  </button>
                  <div className="h-[380px]" key={previewKey}>
                    <ChatWidget
                      businessId={bizId}
                      floating={false}
                      primaryColor={config.primary_color}
                      title={`${config.business_name || "Your Business"} AI`}
                    />
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Live preview (steps 1 & 2) */}
          {step < 3 && (
            <div className="sticky top-20">
              <div className="bg-white rounded-2xl p-5 border border-slate-200">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
                    <Eye size={15} className="text-blue-600" /> Live preview
                  </h3>
                  <button onClick={() => setPreviewKey(k => k + 1)}
                    className="text-xs text-slate-400 hover:text-slate-600 flex items-center gap-1">
                    <RefreshCw size={12} /> Reset
                  </button>
                </div>
                <div className="h-[400px]" key={previewKey}>
                  <ChatWidget
                    businessId="demo_dental"
                    floating={false}
                    primaryColor={config.primary_color || "#2563eb"}
                    title={config.business_name ? `${config.business_name} AI` : "Your Business AI"}
                  />
                </div>
              </div>
              <p className="text-xs text-center text-slate-400 mt-2">
                Preview uses the dental demo — your config activates after saving.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function RefreshCw({ size, className }: { size: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" />
      <path d="M21 3v5h-5" />
      <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" />
      <path d="M8 16H3v5" />
    </svg>
  );
}
