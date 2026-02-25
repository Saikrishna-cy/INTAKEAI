"""
Pre-loaded demo business configurations.
These are used for live demos without requiring account setup.
"""

DEMO_CONFIGS = {
    "demo_dental": {
        "business_name": "SmilePlus Dental Clinic",
        "industry": "dental",
        "language": "English",
        "services": ["General check-ups", "Teeth whitening", "Braces & orthodontics", "Emergency dental care", "Implants"],
        "faqs": {
            "opening hours": "We are open Monday to Friday 8:00 AM – 6:00 PM and Saturday 9:00 AM – 2:00 PM.",
            "insurance": "We accept most major insurance plans including CZ, Zilveren Kruis, Menzis, and VGZ. Contact us to verify your specific plan.",
            "new patient": "New patients are always welcome! Your first appointment includes a full check-up and X-rays. Please arrive 10 minutes early to fill in your intake form.",
            "emergency": "We reserve slots every day for dental emergencies. Call us as soon as possible and we will fit you in.",
            "parking": "Free parking is available directly in front of the clinic.",
            "payment": "We accept cash, debit card, and most major credit cards. Payment plans are available for larger treatments.",
        },
        "qualification_questions": [
            "Are you a new or existing patient?",
            "Is this for a routine check-up or a specific concern?",
            "Do you have dental insurance?",
        ],
        "calendar_url": "https://calendly.com/smileplus-demo",
        "primary_color": "#0ea5e9",
    },

    "demo_realestate": {
        "business_name": "Maas & Partners Real Estate",
        "industry": "real estate",
        "language": "English",
        "services": ["Buying", "Selling", "Property valuation", "Rental management", "Investment advice"],
        "faqs": {
            "valuation": "We offer free property valuations with no obligation. A valuation takes about 45 minutes and we provide a detailed written report.",
            "fees": "Our selling fee is 1.2% of the sale price, all-in. No hidden costs.",
            "areas": "We operate primarily in Rotterdam, Delft, and the surrounding areas.",
            "timeline": "On average, properties in our portfolio sell within 28 days. We have a strong network of qualified buyers.",
            "rental": "We manage the full rental process: finding tenants, contracts, and ongoing management for a flat 8% of monthly rent.",
        },
        "qualification_questions": [
            "Are you looking to buy, sell, or rent?",
            "What is your approximate budget or property value?",
            "Are you looking to move within the next 3 months?",
        ],
        "calendar_url": "https://calendly.com/maas-partners-demo",
        "primary_color": "#16a34a",
    },

    "demo_recruitment": {
        "business_name": "TalentBridge Recruitment",
        "industry": "recruitment",
        "language": "English",
        "services": ["Permanent placement", "Interim & contract", "Executive search", "Employer branding", "Salary benchmarking"],
        "faqs": {
            "process": "Our process: initial call → CV review → interviews → placement. Most placements are completed within 3 weeks.",
            "fees": "For companies: our fee is 15% of the first year salary, payable on placement. No success, no fee.",
            "candidates": "We specialise in tech, finance, and operations roles from mid-level to senior management.",
            "guarantees": "We offer a 3-month replacement guarantee. If a candidate leaves within 3 months, we find a replacement at no extra cost.",
            "cv": "Send your CV to careers@talentbridge.nl or submit via our website. We review all applications within 48 hours.",
        },
        "qualification_questions": [
            "Are you a company looking to hire, or a candidate looking for a role?",
            "What type of role or candidate are you looking for?",
            "What is your target timeline for hiring or starting a new role?",
        ],
        "calendar_url": "https://calendly.com/talentbridge-demo",
        "primary_color": "#7c3aed",
    },
}
