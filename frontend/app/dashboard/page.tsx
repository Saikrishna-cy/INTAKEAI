"use client";
import { useState, useEffect } from "react";
import { Navbar } from "@/components/Navbar";
import {
  Users, Mail, Phone, Briefcase, Clock, TrendingUp,
  RefreshCw, Trash2, CheckCircle, ChevronDown
} from "lucide-react";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const DEMO_BUSINESSES = [
  { id: "demo_dental", label: "SmilePlus Dental", color: "#0ea5e9" },
  { id: "demo_realestate", label: "Maas & Partners RE", color: "#16a34a" },
  { id: "demo_recruitment", label: "TalentBridge", color: "#7c3aed" },
];

interface Lead {
  id: number;
  business_id: string;
  name: string;
  email: string;
  phone: string;
  intent: string;
  created_at: string;
}

interface Stats {
  total: number;
  today: number;
  this_week: number;
}

export default function Dashboard() {
  const [selectedBiz, setSelectedBiz] = useState(DEMO_BUSINESSES[0]);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [stats, setStats] = useState<Stats>({ total: 0, today: 0, this_week: 0 });
  const [loading, setLoading] = useState(false);
  const [dropdownOpen, setDropdownOpen] = useState(false);

  useEffect(() => {
    fetchLeads();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBiz]);

  const fetchLeads = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_URL}/api/leads/${selectedBiz.id}`);
      const data = await res.json();
      setLeads(data.leads || []);
      setStats(data.stats || { total: 0, today: 0, this_week: 0 });
    } catch {
      setLeads([]);
    } finally {
      setLoading(false);
    }
  };

  const deleteLead = async (id: number) => {
    await fetch(`${API_URL}/api/leads/${selectedBiz.id}/${id}`, { method: "DELETE" });
    setLeads((prev) => prev.filter((l) => l.id !== id));
    setStats((s) => ({ ...s, total: Math.max(0, s.total - 1) }));
  };

  const formatDate = (iso: string) => {
    try {
      return new Date(iso).toLocaleDateString("en-GB", {
        day: "numeric", month: "short", year: "numeric",
        hour: "2-digit", minute: "2-digit",
      });
    } catch {
      return iso;
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar />

      <div className="max-w-6xl mx-auto px-6 py-10">
        {/* Page header */}
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Lead Dashboard</h1>
            <p className="text-slate-500 text-sm mt-1">All captured leads from your AI widgets</p>
          </div>

          <div className="flex items-center gap-3">
            {/* Business selector */}
            <div className="relative">
              <button
                onClick={() => setDropdownOpen(!dropdownOpen)}
                className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 rounded-xl text-sm font-medium text-slate-700 hover:bg-slate-50 transition-colors"
              >
                <div className="w-2 h-2 rounded-full" style={{ backgroundColor: selectedBiz.color }} />
                {selectedBiz.label}
                <ChevronDown size={14} className="text-slate-400" />
              </button>
              {dropdownOpen && (
                <div className="absolute top-full mt-1 right-0 bg-white border border-slate-200 rounded-xl shadow-lg z-10 min-w-[180px]">
                  {DEMO_BUSINESSES.map((biz) => (
                    <button
                      key={biz.id}
                      onClick={() => { setSelectedBiz(biz); setDropdownOpen(false); }}
                      className="flex items-center gap-2 w-full px-4 py-2.5 text-sm text-slate-700 hover:bg-slate-50 first:rounded-t-xl last:rounded-b-xl"
                    >
                      <div className="w-2 h-2 rounded-full" style={{ backgroundColor: biz.color }} />
                      {biz.label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <button
              onClick={fetchLeads}
              disabled={loading}
              className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 rounded-xl text-sm text-slate-600 hover:bg-slate-50 transition-colors"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              Refresh
            </button>
          </div>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-3 gap-4 mb-8">
          {[
            { label: "Total leads", value: stats.total, icon: Users, color: "text-blue-600 bg-blue-50" },
            { label: "This week", value: stats.this_week, icon: TrendingUp, color: "text-green-600 bg-green-50" },
            { label: "Today", value: stats.today, icon: Clock, color: "text-purple-600 bg-purple-50" },
          ].map(({ label, value, icon: Icon, color }) => (
            <div key={label} className="bg-white rounded-2xl p-5 border border-slate-200">
              <div className="flex items-center justify-between mb-3">
                <p className="text-sm text-slate-500">{label}</p>
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${color}`}>
                  <Icon size={16} />
                </div>
              </div>
              <p className="text-3xl font-bold text-slate-900">{value}</p>
            </div>
          ))}
        </div>

        {/* Leads table */}
        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">
              Captured leads
              {leads.length > 0 && (
                <span className="ml-2 text-xs bg-slate-100 text-slate-500 px-2 py-0.5 rounded-full">
                  {leads.length}
                </span>
              )}
            </h2>
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-16 text-slate-400">
              <RefreshCw size={20} className="animate-spin mr-2" />
              Loading leads...
            </div>
          ) : leads.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-slate-400">
              <Users size={32} className="mb-3 text-slate-300" />
              <p className="font-medium text-slate-500">No leads yet</p>
              <p className="text-sm mt-1">Start a conversation in the demo on the home page</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-slate-50 text-left">
                    {["Name", "Email", "Phone", "Intent", "Captured", ""].map((h) => (
                      <th key={h} className="px-5 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {leads.map((lead) => (
                    <tr key={lead.id} className="hover:bg-slate-50 transition-colors">
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center text-blue-700 font-semibold text-sm">
                            {lead.name?.[0]?.toUpperCase() || "?"}
                          </div>
                          <span className="font-medium text-slate-900">{lead.name || "—"}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-1.5 text-sm text-slate-600">
                          <Mail size={13} className="text-slate-400" />
                          {lead.email || "—"}
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-1.5 text-sm text-slate-600">
                          <Phone size={13} className="text-slate-400" />
                          {lead.phone || "—"}
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-1.5">
                          <Briefcase size={13} className="text-slate-400" />
                          <span className="text-sm text-slate-600 max-w-[160px] truncate">{lead.intent || "—"}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-1.5 text-xs text-slate-400">
                          <Clock size={12} />
                          {formatDate(lead.created_at)}
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <a
                            href={`mailto:${lead.email}`}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-blue-600 hover:bg-blue-50 transition-colors"
                            title="Send email"
                          >
                            <Mail size={14} />
                          </a>
                          <button
                            onClick={() => deleteLead(lead.id)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors"
                            title="Delete lead"
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {leads.length > 0 && (
          <div className="flex items-center gap-2 mt-4 text-sm text-slate-400">
            <CheckCircle size={14} className="text-green-500" />
            All leads are stored locally. In production, connect to your CRM or export as CSV.
          </div>
        )}
      </div>
    </div>
  );
}
