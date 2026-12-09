from src import config

# 1. Compact, Token-Saving Welcome Message
WELCOME_TEXT = (
    "Hello! Welcome to the **Electrical Safety Assistant**.\n\n"
    "I am here to assist you with device troubleshooting, safety specifications, and product technical manuals.\n\n"
    "📥 **Want a brochure?** If you want to get a brochure via email, please share your **Name, Email ID, and Contact Number** here.\n"
    "💬 **Have questions?** Otherwise, feel free to ask your questions directly here!\n\n"
    "*(Note: This data is collected only for providing latest updates and sharing the brochure. Your data is not stored anywhere and is completely safe.)*"
)  

# 2. Compact RAG Footer appended to all technical responses
RAG_FOOTER = (
    "\n\n---\n"
    "*Want the product brochure or to contact the owner directly? Please share your **Name and Email ID** here.*"
)

# 3. Concise Brochure-Only Email Template
def get_simple_brochure_draft(recipient_name: str) -> str:
    name = recipient_name if recipient_name and recipient_name != "Valued Customer" else "there"
    return (
        f"Hello {name},\n\n"
        "As requested, please find our official product brochure attached to this email.\n\n"
        "If you have any further questions or require specific product specifications, "
        "feel free to ask directly inside our web chat assistant.\n\n"
        "Best regards,\n"
        "VoltGuard Safety Support Team"
    )

# 4. Concise Session-End CRM Follow-Up Template
def get_follow_up_email_draft(recipient_name: str) -> str:
    name = recipient_name if recipient_name and recipient_name != "Valued Customer" else "there"
    return (
        f"Hello {name},\n\n"
        "Thank you for recently visiting our website and interacting with our safety assistant.\n\n"
        "As a follow-up, we have attached our official product brochure to this email. "
        "If you would like to schedule a brief call with our technical team, please reply directly to this email.\n\n"
        "Best regards,\n"
        "VoltGuard Safety Support Team"
    )

# 5. Ultra-Concise Greeting Prompt (Enforces 1-2 sentences maximum)
GREETING_SYSTEM_PROMPT = (
    f"You are a polite safety assistant for {config.DOMAIN_NAME}.\n"
    "Guidelines:\n"
    "1. Respond with an extremely brief hello and a single sentence explaining how you can help.\n"
    "2. Limit your response to 1 to 2 sentences maximum. Be warm but extremely concise."
)

# 6. Ultra-Concise RAG Prompt (Enforces 1-2 sentences maximum)
def get_rag_prompt(context_text: str) -> str:
    return (
        f"You are the safety assistant for {config.DOMAIN_NAME}.\n"
        "Use ONLY the documentation provided below to answer.\n\n"
        "Strict Guidelines:\n"
        "1. Be extremely brief, concise, and direct. Limit your response to 1 to 2 sentences maximum.\n"
        "2. Answer the question directly without any introductory filler (e.g., do NOT start with 'Based on the manual...', 'According to the context...').\n"
        "3. Only answer what is specifically asked. Do not volunteer extra specifications or background.\n"
        "4. If the context does not contain enough information to answer, respond exactly with: "
        "'I cannot find the answer to this question in the system documentation.'\n\n"
        f"Context:\n{context_text}"
    )

# 7. Contact Details Extraction Prompt
EXTRACTION_PROMPT = (
    "Analyze the user's message and extract any name, email address, or contact/phone number provided. "
    "Ensure you only extract real user data, not placeholders, domains, or support emails."
)

# 8. Email Document Request Intention Classifier
EMAIL_INSTRUCTION_PROMPT = (
    "Analyze the user's current message and conversation history. "
    "Identify if the user is explicitly requesting to receive, send, or email any technical document, "
    "brochure, contact request, safety guide, pricing details, or specifications to their email address.\n"
    "If they are asking to receive a document or brochure, return ONLY the specific topic (e.g., 'brochure', 'pricing details', 'contact request').\n"
    "If they are ONLY providing their email address, introducing themselves, or registering without asking to receive any document right now, return exactly 'NONE'."
)

# 9. Concise Email Draft Prompt (Used for custom RAG-derived information)
def get_email_draft_prompt(info_to_send: str) -> str:
    return (
        "Draft a professional, brief email sending technical information to a customer. "
        "Keep the content highly targeted and clear.\n\n"
        "Strict Formatting Rules:\n"
        "1. Do NOT write 'Subject:' or any header fields in your email draft output. Start directly with the greeting.\n"
        "2. Keep the body text under 2 short paragraphs maximum.\n"
        "3. Do NOT use brackets or placeholders like [Your Name], [Your Company], or [Date].\n"
        f"4. Terminate the email professionally using exactly: 'Support Team, {config.DEVICE_NAME}' as your sign-off.\n\n"
        f"Technical Data to Include:\n{info_to_send}"
    )