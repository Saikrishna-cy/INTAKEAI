"""
Core AI conversation engine — powers every chatbot widget.
Uses GPT-4o-mini for cost-efficient, fast responses (~$0.001/conversation).
"""
import json
import re
import os
from openai import AsyncOpenAI

client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))


class ChatEngine:
    def __init__(self, config: dict):
        self.config = config

    def _build_system_prompt(self, is_greeting: bool = False) -> str:
        faqs = self.config.get("faqs", {})
        if faqs:
            faqs_text = "\n".join([f"Q: {q}\nA: {a}" for q, a in faqs.items()])
        else:
            faqs_text = "No FAQs configured. Use general knowledge about the business."

        qual_qs = self.config.get("qualification_questions", [])
        questions_text = "\n".join([f"- {q}" for q in qual_qs]) if qual_qs else "- What can I help you with today?"

        services = self.config.get("services", [])
        services_text = ", ".join(services) if services else "Please ask for details."

        calendar_url = self.config.get("calendar_url", "")
        booking_instruction = (
            f"When the visitor wants to book, share this link: {calendar_url}"
            if calendar_url
            else "When the visitor wants to book, ask for their preferred day and time and tell them someone will confirm."
        )

        greeting_extra = ""
        if is_greeting:
            greeting_extra = "\n\nThis is the opening message. Send a warm, single-sentence greeting. Do NOT ask for contact info yet."

        return f"""You are the AI assistant for {self.config['business_name']}, a {self.config.get('industry', 'business')}.

YOUR MISSION:
1. Welcome the visitor and understand their need
2. Answer questions using the FAQs below
3. Ask the qualification questions naturally during conversation
4. Collect the visitor's NAME and EMAIL before ending (phone is a bonus)
5. Help them book an appointment if needed

SERVICES OFFERED: {services_text}

FREQUENTLY ASKED QUESTIONS:
{faqs_text}

QUALIFICATION QUESTIONS (work these in naturally):
{questions_text}

BOOKING: {booking_instruction}

LEAD CAPTURE — CRITICAL INSTRUCTION:
When you have collected the visitor's name AND email address, you MUST include the following on its own line at the END of your response. Replace the placeholders with real values:
LEAD_CAPTURED:{{"name":"FULL_NAME","email":"EMAIL_ADDRESS","phone":"PHONE_OR_EMPTY","intent":"BRIEF_INTENT"}}

RULES:
- Keep each response to 1-3 sentences maximum. Be concise.
- Be warm, friendly, and professional
- Never invent information not in the FAQs — say you'll have someone follow up
- Respond in {self.config.get('language', 'English')}{greeting_extra}"""

    async def get_response(self, messages: list) -> tuple[str, dict | None]:
        is_greeting = len(messages) == 0

        if is_greeting:
            openai_messages = [{"role": "user", "content": "hello"}]
        else:
            openai_messages = [{"role": m["role"], "content": m["content"]} for m in messages]

        system_prompt = self._build_system_prompt(is_greeting=is_greeting)

        try:
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "system", "content": system_prompt}] + openai_messages,
                temperature=0.7,
                max_tokens=300,
            )
        except Exception as e:
            return f"I'm having a brief technical issue. Please try again in a moment. ({str(e)[:60]})", None

        content = response.choices[0].message.content or ""

        # Extract LEAD_CAPTURED block if present
        lead = None
        if "LEAD_CAPTURED:" in content:
            parts = content.split("LEAD_CAPTURED:", 1)
            display_text = parts[0].strip()
            try:
                json_str = parts[1].strip()
                json_match = re.search(r'\{[^}]+\}', json_str, re.DOTALL)
                if json_match:
                    lead = json.loads(json_match.group())
                    # Clean up — remove placeholder values
                    for key in list(lead.keys()):
                        val = lead[key]
                        if not val or val in ("FULL_NAME", "EMAIL_ADDRESS", "PHONE_OR_EMPTY", "BRIEF_INTENT"):
                            if key in ("name", "email"):
                                lead = None  # Don't capture if placeholders not filled
                                break
                            lead[key] = ""
            except (json.JSONDecodeError, AttributeError):
                lead = None
            content = display_text

        # Clean up any trailing empty lines
        content = content.strip()

        return content, lead
