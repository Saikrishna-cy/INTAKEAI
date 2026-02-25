"use client";
import { useState, useRef, useEffect, KeyboardEvent } from "react";
import { Send, Bot, User, CheckCircle, Loader2, MessageSquare, X } from "lucide-react";

interface Message {
  role: "user" | "assistant";
  content: string;
}

interface ChatWidgetProps {
  businessId?: string;
  floating?: boolean;
  primaryColor?: string;
  title?: string;
}

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function ChatWidget({
  businessId = "demo_dental",
  floating = false,
  primaryColor = "#2563eb",
  title = "AI Assistant",
}: ChatWidgetProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [isOpen, setIsOpen] = useState(!floating);
  const [leadCaptured, setLeadCaptured] = useState(false);
  const [leadName, setLeadName] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    if ((!floating || isOpen) && messages.length === 0) {
      loadGreeting();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  const loadGreeting = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_URL}/api/chat/${businessId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: [] }),
      });
      const data = await res.json();
      setMessages([{ role: "assistant", content: data.response }]);
    } catch {
      setMessages([{
        role: "assistant",
        content: "Hi! I'm the AI assistant. How can I help you today?",
      }]);
    } finally {
      setLoading(false);
    }
  };

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || loading) return;

    const userMsg: Message = { role: "user", content: text };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/api/chat/${businessId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: updatedMessages }),
      });
      const data = await res.json();
      setMessages([...updatedMessages, { role: "assistant", content: data.response }]);
      if (data.lead_captured && data.lead?.name) {
        setLeadCaptured(true);
        setLeadName(data.lead.name);
      }
    } catch {
      setMessages([
        ...updatedMessages,
        { role: "assistant", content: "Sorry, I had a connection issue. Please try again." },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const chatPanel = (
    <div className="flex flex-col h-full bg-white rounded-2xl shadow-xl overflow-hidden border border-slate-200">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 text-white" style={{ backgroundColor: primaryColor }}>
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-full bg-white/20 flex items-center justify-center">
            <Bot size={16} className="text-white" />
          </div>
          <div>
            <p className="text-sm font-semibold leading-none">{title}</p>
            <p className="text-xs text-white/70 mt-0.5">Typically replies instantly</p>
          </div>
        </div>
        {floating && (
          <button onClick={() => setIsOpen(false)} className="text-white/70 hover:text-white transition-colors">
            <X size={18} />
          </button>
        )}
      </div>

      {/* Lead captured banner */}
      {leadCaptured && (
        <div className="flex items-center gap-2 px-4 py-2 bg-green-50 border-b border-green-100">
          <CheckCircle size={14} className="text-green-600 shrink-0" />
          <p className="text-xs text-green-700 font-medium">
            Thanks {leadName}! We&apos;ll be in touch soon.
          </p>
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3 chat-scroll" style={{ minHeight: 0 }}>
        {messages.map((msg, i) => (
          <div key={i} className={`flex items-end gap-2 ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
            {msg.role === "assistant" && (
              <div className="w-6 h-6 rounded-full flex items-center justify-center shrink-0 mb-0.5" style={{ backgroundColor: primaryColor }}>
                <Bot size={12} className="text-white" />
              </div>
            )}
            <div
              className={`max-w-[78%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                msg.role === "user"
                  ? "text-white rounded-br-sm"
                  : "bg-slate-100 text-slate-800 rounded-bl-sm"
              }`}
              style={msg.role === "user" ? { backgroundColor: primaryColor } : {}}
            >
              {msg.content}
            </div>
            {msg.role === "user" && (
              <div className="w-6 h-6 rounded-full bg-slate-200 flex items-center justify-center shrink-0 mb-0.5">
                <User size={12} className="text-slate-500" />
              </div>
            )}
          </div>
        ))}

        {/* Typing indicator */}
        {loading && (
          <div className="flex items-end gap-2 justify-start">
            <div className="w-6 h-6 rounded-full flex items-center justify-center shrink-0" style={{ backgroundColor: primaryColor }}>
              <Bot size={12} className="text-white" />
            </div>
            <div className="bg-slate-100 rounded-2xl rounded-bl-sm px-4 py-3 flex gap-1">
              <span className="typing-dot w-1.5 h-1.5 bg-slate-400 rounded-full inline-block" />
              <span className="typing-dot w-1.5 h-1.5 bg-slate-400 rounded-full inline-block" />
              <span className="typing-dot w-1.5 h-1.5 bg-slate-400 rounded-full inline-block" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="p-3 border-t border-slate-100 bg-white">
        <div className="flex items-end gap-2 bg-slate-50 rounded-xl border border-slate-200 px-3 py-2 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100 transition-all">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKey}
            placeholder="Type a message..."
            rows={1}
            className="flex-1 bg-transparent text-sm text-slate-800 placeholder-slate-400 resize-none outline-none leading-relaxed max-h-24"
          />
          <button
            onClick={sendMessage}
            disabled={!input.trim() || loading}
            className="p-1.5 rounded-lg text-white transition-all disabled:opacity-40"
            style={{ backgroundColor: primaryColor }}
          >
            {loading ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />}
          </button>
        </div>
        <p className="text-center text-[10px] text-slate-400 mt-1.5">Powered by Greetly</p>
      </div>
    </div>
  );

  if (!floating) {
    return <div className="w-full h-full">{chatPanel}</div>;
  }

  return (
    <div className="fixed bottom-5 right-5 z-50">
      {isOpen && (
        <div className="mb-3 w-80 h-[480px]">{chatPanel}</div>
      )}
      {!isOpen && (
        <button
          onClick={() => setIsOpen(true)}
          className="w-14 h-14 rounded-full text-white shadow-lg flex items-center justify-center hover:scale-105 transition-transform"
          style={{ backgroundColor: primaryColor }}
        >
          <MessageSquare size={24} />
        </button>
      )}
    </div>
  );
}
