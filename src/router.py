from src.schemas import IntentRouting

class IntentRouter:
    def __init__(self, llm_client):
        self.llm_client = llm_client

    def route_query(self, query: str) -> IntentRouting:
        system_prompt = (
            "You are a routing unit. Categorize the user's input into exactly one of these intents:\n"
            "- 'GREETING': If the user is saying hello, starting a basic casual chat, or greeting you.\n"
            "- 'TOOL_CALL': If the user requests to send an email, dispatch information to an email address, "
            "provide their contact details, register their email/name, or trigger an administrative action.\n"
            "- 'RAG': If they are asking standard questions requiring device specifications, manuals, safety "
            "instructions, or technical documentation to be answered immediately in the chat window.\n\n"
            
            "Strict Precedence Rules:\n"
            "1. If the user's message contains an email address (e.g., '@gmail.com', '@company.com') or requests "
            "to receive any information (pricing, manuals, support, quotes) via email or phone, you MUST classify "
            "it as 'TOOL_CALL'. This rule takes precedence over RAG even if they are asking for technical or pricing details.\n"
            "2. If the user is only asking standard technical questions to be answered directly here in the chat "
            "without requesting an email dispatch, classify it as 'RAG'."
        )

        try:
            return self.llm_client.generate_structured(system_prompt, f"Categorize this input: '{query}'", IntentRouting)
        except Exception as e:
            print(f"[ROUTER ERROR] {str(e)}")
            return IntentRouting(intent="RAG", reasoning="Router error fallback.")