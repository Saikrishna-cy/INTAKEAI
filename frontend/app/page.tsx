"use client";
import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { ChatWidget } from "@/components/ChatWidget";
import {
  Zap, Clock, Globe, BarChart2, CheckCircle, ArrowRight, Star, Code2
} from "lucide-react";

const DEMO_BUSINESSES = [
  { id: "demo_dental", label: "Dental Clinic", color: "#0ea5e9", emoji: "🦷" },
  { id: "demo_realestate", label: "Real Estate", color: "#16a34a", emoji: "🏠" },
  { id: "demo_recruitment", label: "Recruitment Agency", color: "#7c3aed", emoji: "💼" },
];

export default function Home() {
  const [selectedBiz, setSelectedBiz] = useState(DEMO_BUSINESSES[0]);

  return (
    <div className="min-h-screen bg-white">
      <Navbar />

      {/* ── Hero ─────────────────────────────────────────────────────────────── */}
      <section className="max-w-6xl mx-auto px-6 pt-20 pb-16">
        <div className="grid lg:grid-cols-2 gap-12 items-start">
          {/* Left */}
          <div className="pt-4">
            <div className="inline-flex items-center gap-2 bg-blue-50 text-blue-700 text-xs font-semibold px-3 py-1.5 rounded-full mb-6">
              <Zap size={12} />
              Zero setup cost · 10-minute deploy
            </div>

            <h1 className="text-4xl lg:text-5xl font-bold text-slate-900 leading-tight mb-5">
              Your website needs a
              <span className="text-blue-600"> 24/7 AI receptionist</span>
            </h1>

            <p className="text-lg text-slate-500 leading-relaxed mb-8">
              Greetly qualifies leads, answers FAQs, and captures contact info
              automatically — while you sleep. Works for any business. Set up in
              10 minutes.
            </p>

            <div className="flex flex-wrap gap-3 mb-10">
              <a
                href="/configure"
                className="flex items-center gap-2 px-5 py-3 bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded-xl transition-colors"
              >
                Deploy your chatbot <ArrowRight size={16} />
              </a>
              <a
                href="/dashboard"
                className="flex items-center gap-2 px-5 py-3 bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold rounded-xl transition-colors"
              >
                View leads dashboard
              </a>
            </div>

            <div className="flex flex-wrap gap-4">
              {[
                "Never miss a lead",
                "Works in any language",
                "€99/month flat",
                "No code required",
              ].map((t) => (
                <div key={t} className="flex items-center gap-1.5 text-sm text-slate-600">
                  <CheckCircle size={14} className="text-green-500" />
                  {t}
                </div>
              ))}
            </div>
          </div>

          {/* Right — live demo */}
          <div>
            <div className="bg-slate-50 rounded-2xl p-4 border border-slate-200">
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">
                Live demo — try it now
              </p>

              {/* Business switcher */}
              <div className="flex gap-2 mb-4">
                {DEMO_BUSINESSES.map((biz) => (
                  <button
                    key={biz.id}
                    onClick={() => setSelectedBiz(biz)}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-all ${
                      selectedBiz.id === biz.id
                        ? "border-transparent text-white"
                        : "border-slate-200 text-slate-600 bg-white hover:bg-slate-50"
                    }`}
                    style={selectedBiz.id === biz.id ? { backgroundColor: biz.color } : {}}
                  >
                    <span>{biz.emoji}</span>
                    {biz.label}
                  </button>
                ))}
              </div>

              {/* Chat — force remount on business change */}
              <div className="h-[420px]" key={selectedBiz.id}>
                <ChatWidget
                  businessId={selectedBiz.id}
                  floating={false}
                  primaryColor={selectedBiz.color}
                  title={`${selectedBiz.emoji} ${selectedBiz.label} AI`}
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── Features ─────────────────────────────────────────────────────────── */}
      <section className="bg-slate-50 py-20">
        <div className="max-w-6xl mx-auto px-6">
          <h2 className="text-3xl font-bold text-slate-900 text-center mb-3">
            Everything your front desk does, automated
          </h2>
          <p className="text-slate-500 text-center mb-12 max-w-xl mx-auto">
            Greetly handles the repetitive work so your team can focus on clients.
          </p>

          <div className="grid md:grid-cols-3 gap-6">
            {[
              {
                icon: Clock,
                color: "text-blue-600 bg-blue-50",
                title: "24/7 lead capture",
                desc: "Your AI never sleeps, takes sick days, or goes on holiday. Every visitor gets an instant response.",
              },
              {
                icon: Globe,
                color: "text-green-600 bg-green-50",
                title: "Any industry, any language",
                desc: "Pre-built playbooks for dental, legal, real estate, HR, and more. Supports English, Dutch, German, French.",
              },
              {
                icon: Zap,
                color: "text-amber-600 bg-amber-50",
                title: "10-minute setup",
                desc: "Tell the AI about your business in plain text — no decision trees, no flowcharts. Just describe what you do.",
              },
              {
                icon: BarChart2,
                color: "text-purple-600 bg-purple-50",
                title: "Lead dashboard",
                desc: "All captured leads in one place: name, email, phone, and what they wanted — ready to follow up.",
              },
              {
                icon: Code2,
                color: "text-red-600 bg-red-50",
                title: "One-line embed",
                desc: "Paste a single script tag on your website. Works with any website builder: WordPress, Squarespace, Wix.",
              },
              {
                icon: CheckCircle,
                color: "text-teal-600 bg-teal-50",
                title: "Instant notifications",
                desc: "Get an email the moment a new lead is captured — so you can follow up while they're still warm.",
              },
            ].map(({ icon: Icon, color, title, desc }) => (
              <div key={title} className="bg-white rounded-2xl p-6 border border-slate-200 hover:shadow-md transition-shadow">
                <div className={`w-10 h-10 rounded-xl flex items-center justify-center mb-4 ${color}`}>
                  <Icon size={20} />
                </div>
                <h3 className="font-semibold text-slate-900 mb-2">{title}</h3>
                <p className="text-sm text-slate-500 leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── How it works ─────────────────────────────────────────────────────── */}
      <section className="py-20">
        <div className="max-w-6xl mx-auto px-6">
          <h2 className="text-3xl font-bold text-slate-900 text-center mb-12">How it works</h2>
          <div className="grid md:grid-cols-3 gap-8">
            {[
              { step: "1", title: "Configure your AI", desc: "Fill in your business name, services, FAQs, and the questions you want the AI to ask visitors. Takes 5 minutes." },
              { step: "2", title: "Get your embed code", desc: "Copy one line of code and paste it into your website. Works with any platform — WordPress, Webflow, custom HTML." },
              { step: "3", title: "Collect leads 24/7", desc: "The AI widget qualifies visitors, captures their contact info, and notifies you instantly. You only talk to warm leads." },
            ].map(({ step, title, desc }) => (
              <div key={step} className="text-center">
                <div className="w-12 h-12 bg-blue-600 text-white rounded-2xl flex items-center justify-center text-xl font-bold mx-auto mb-4">
                  {step}
                </div>
                <h3 className="font-semibold text-slate-900 mb-2">{title}</h3>
                <p className="text-sm text-slate-500 leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Pricing ──────────────────────────────────────────────────────────── */}
      <section className="bg-slate-50 py-20">
        <div className="max-w-6xl mx-auto px-6">
          <h2 className="text-3xl font-bold text-slate-900 text-center mb-3">Simple pricing</h2>
          <p className="text-slate-500 text-center mb-12">No contracts. Cancel anytime.</p>

          <div className="grid md:grid-cols-3 gap-6 max-w-4xl mx-auto">
            {[
              {
                name: "Starter",
                price: "€99",
                period: "/month",
                setup: "+ €149 setup",
                popular: false,
                features: ["200 AI conversations/month", "1 chatbot widget", "Lead dashboard", "Email notifications", "Email support"],
              },
              {
                name: "Growth",
                price: "€249",
                period: "/month",
                setup: "+ €149 setup",
                popular: true,
                features: ["1,000 AI conversations/month", "3 chatbot widgets", "Lead dashboard", "Email + Slack notifications", "Custom branding", "Priority support"],
              },
              {
                name: "Scale",
                price: "€449",
                period: "/month",
                setup: "Free setup",
                popular: false,
                features: ["Unlimited conversations", "Unlimited widgets", "All Growth features", "White-label option", "Dedicated onboarding", "SLA guarantee"],
              },
            ].map(({ name, price, period, setup, popular, features }) => (
              <div
                key={name}
                className={`rounded-2xl p-6 border ${popular ? "border-blue-600 bg-blue-600 text-white shadow-xl shadow-blue-200 scale-105" : "border-slate-200 bg-white"}`}
              >
                {popular && (
                  <div className="flex items-center gap-1 text-xs font-semibold text-blue-100 mb-3">
                    <Star size={12} /> Most popular
                  </div>
                )}
                <h3 className={`font-bold text-xl mb-1 ${popular ? "text-white" : "text-slate-900"}`}>{name}</h3>
                <div className="flex items-baseline gap-1 mb-1">
                  <span className={`text-3xl font-bold ${popular ? "text-white" : "text-slate-900"}`}>{price}</span>
                  <span className={`text-sm ${popular ? "text-blue-200" : "text-slate-400"}`}>{period}</span>
                </div>
                <p className={`text-xs mb-5 ${popular ? "text-blue-200" : "text-slate-400"}`}>{setup}</p>
                <ul className="space-y-2.5 mb-6">
                  {features.map((f) => (
                    <li key={f} className="flex items-center gap-2 text-sm">
                      <CheckCircle size={14} className={popular ? "text-blue-200" : "text-green-500"} />
                      <span className={popular ? "text-blue-100" : "text-slate-600"}>{f}</span>
                    </li>
                  ))}
                </ul>
                <a
                  href="/configure"
                  className={`block text-center py-2.5 rounded-xl text-sm font-semibold transition-colors ${
                    popular
                      ? "bg-white text-blue-600 hover:bg-blue-50"
                      : "bg-blue-600 hover:bg-blue-700 text-white"
                  }`}
                >
                  Get started
                </a>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Footer ───────────────────────────────────────────────────────────── */}
      <footer className="border-t border-slate-200 py-8">
        <div className="max-w-6xl mx-auto px-6 flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-slate-700">
            <div className="w-6 h-6 bg-blue-600 rounded flex items-center justify-center">
              <Zap size={12} className="text-white" />
            </div>
            Greetly
          </div>
          <p className="text-sm text-slate-400">© 2025 Greetly. Built by students, for businesses.</p>
        </div>
      </footer>
    </div>
  );
}
