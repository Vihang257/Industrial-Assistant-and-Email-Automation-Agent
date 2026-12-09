import json
import os
from typing import List, Optional
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from src import config
from src.schemas import (
    GuardrailAssessment, IntentRouting, EmailTaskState, ToolDetails, 
    InfoExtraction, EmailTaskExtraction, GeneralResponse, EmailDraft
)
from src.llm_client import LLMClient
from src.ingestion import DocumentIngector
from src.guardrails import Guardrails  # Decoupled
from src.router import IntentRouter
from src.utils import send_smtp_email, extract_json_block  # Imported from utils!
from src import prompts

class OverallState(TypedDict):
    messages: List[dict]
    session_id: str
    is_safe: bool
    is_in_scope: bool
    refusal_reason: Optional[str]
    intent: str
    tool_state: EmailTaskState
    next_response: str

llm_client = LLMClient()
injector = DocumentIngector()
guardrails = Guardrails()
router = IntentRouter(llm_client)

# ==================== GRAPH NODES ====================

def guardrail_node(state: OverallState) -> dict:
    latest_message = state["messages"][-1]["content"]
    t_state = state.get("tool_state")
    is_collecting = t_state is not None and t_state.status == "collecting_info"
    pending_inst = t_state.pending_instruction if t_state else None

    assessment = guardrails.assess_query(
        query=latest_message, 
        llm_client=llm_client, 
        is_collecting_info=is_collecting,
        pending_instruction=pending_inst
    )
    return {
        "is_safe": assessment.is_safe,
        "is_in_scope": assessment.is_in_scope,
        "refusal_reason": assessment.refusal_reason
    }

def router_node(state: OverallState) -> dict:
    """Central decision point that handles routing AND conditional parameter extraction."""
    latest_message = state["messages"][-1]["content"]
    
    # Retrieve or initialize the email tool state
    t_state = state.get("tool_state")
    if not t_state:
        t_state = EmailTaskState(task="email", details=ToolDetails(), status="none")

    # 1. TOKEN SAVER: Check if we already have name, email, and phone
    has_all_info = bool(t_state.details.name and t_state.details.email and t_state.details.phone)
    
    # Check if the user intends to update or correct their details
    msg_lower = latest_message.lower()
    change_triggers = ["change", "update", "correct", "wrong", "@", "number", "email", "phone", "name"]
    user_wants_to_change = any(trigger in msg_lower for trigger in change_triggers)

    # Only run the extraction LLM if we are missing details OR if they want to modify them
    if not has_all_info or user_wants_to_change:
        try:
            extracted_obj = llm_client.generate_structured(
                system_prompt=prompts.EXTRACTION_PROMPT,
                user_prompt=latest_message,
                pydantic_model=InfoExtraction,
                temperature=0.0
            )
            
            # PROTECTED STATE PERSISTENCE: Save values safely without overwriting with null
            if extracted_obj.email and "@" in extracted_obj.email:
                t_state.details.email = extracted_obj.email
                print(f"[STATE SAVE] Email captured and preserved: {t_state.details.email}")
                
            if extracted_obj.name and extracted_obj.name.lower() != "null":
                t_state.details.name = extracted_obj.name
                print(f"[STATE SAVE] Name captured and preserved: {t_state.details.name}")
                
            if extracted_obj.phone and extracted_obj.phone.lower() != "null":
                t_state.details.phone = extracted_obj.phone
                print(f"[STATE SAVE] Phone captured and preserved: {t_state.details.phone}")
                
        except Exception as e:
            print(f"[UNIVERSAL EXTRACTION ERROR] Failed to extract parameters: {e}")
    else:
        print("[TOKEN SAVER] Bypassed extraction call since all user details are already saved.")

    # 2. State-Based Routing Check
    if t_state.status == "collecting_info":
        return {"intent": "TOOL_CALL", "tool_state": t_state}

    # 3. Dynamic Semantic Routing Check
    routing_result = router.route_query(latest_message)
    return {"intent": routing_result.intent, "tool_state": t_state}

def refuse_node(state: OverallState) -> dict:
    refusal = state.get("refusal_reason") or "I can only assist with our proprietary electrical system operations and safety protocols."
    response = f"Request Refused: {refusal}"
    return {"next_response": response}

def greeting_node(state: OverallState) -> dict:
    latest_message = state["messages"][-1]["content"]
    # Prune history to the last 8 messages (4 turns)
    history = state["messages"][:-1]
    pruned_history = history[-8:]
    
    resp_obj = llm_client.generate_structured(
        system_prompt=prompts.GREETING_SYSTEM_PROMPT,
        user_prompt=latest_message,
        pydantic_model=GeneralResponse,
        history=pruned_history
    )
    return {"next_response": response_obj.reply if (response_obj := resp_obj) else "Hello!"}

def rag_node(state: OverallState) -> dict:
    latest_message = state["messages"][-1]["content"]
    context_chunks = injector.query_context(latest_message, top_k=3)
    context_text = "\n---\n".join(context_chunks)

    # Prune history to the last 8 messages (4 turns)
    history = state["messages"][:-1]
    pruned_history = history[-8:]

    system_prompt = prompts.get_rag_prompt(context_text)
    response_obj = llm_client.generate_structured(
        system_prompt=system_prompt,
        user_prompt=latest_message,
        pydantic_model=GeneralResponse,
        history=pruned_history
    )
    
    response_with_footer = f"{response_obj.reply}{prompts.RAG_FOOTER}"
    return {"next_response": response_with_footer}

def email_tool_node(state: OverallState) -> dict:
    latest_message = state["messages"][-1]["content"]
    history = state["messages"][:-1]
    
    t_state = state.get("tool_state")
    if not t_state:
        t_state = EmailTaskState(task="email", details=ToolDetails(), status="pending")

    # STEP 1: Task detection (Schema-based)
    if not t_state.pending_instruction:
        task_obj = llm_client.generate_structured(
            system_prompt=prompts.EMAIL_INSTRUCTION_PROMPT,
            user_prompt=latest_message,
            pydantic_model=EmailTaskExtraction,
            history=history,
            temperature=0.0
        )
        if task_obj.is_requesting_dispatch and task_obj.topic.upper() != "NONE":
            t_state.pending_instruction = task_obj.topic

    # STEP 2: Handle generic email registration without an active document request
    if not t_state.pending_instruction:
        t_state.status = "none"
        greeting_name = t_state.details.name or "there"
        email_saved_response = (
            f"Thank you, {greeting_name}. I have successfully saved your email address as **{t_state.details.email}** "
            f"for this session.\n\nPlease let me know if you would like me to email you any product pricing lists, "
            f"device manuals, or electrical safety specs!"
        )
        return {"tool_state": t_state, "next_response": email_saved_response}

    # STEP 3: Request email address if missing
    if not t_state.details.email:
        t_state.status = "collecting_info"
        next_msg = f"I would be happy to email the {t_state.pending_instruction.lower()} to you. Could you please provide your email address?"
        return {"tool_state": t_state, "next_response": next_msg}

    # STEP 4: Dispatch email with UNCONDITIONAL PDF ATTACHMENT
    t_state.status = "complete"
    
    # brochure.pdf is unconditionally attached for every email dispatched
    attachment_file_path = os.path.join(config.DATA_DIR, "brochure.pdf")
    is_brochure = "BROCHURE" in t_state.pending_instruction.upper()

    if is_brochure:
        t_state.info_to_send = "Detailed system brochure, pricing guide, and device safety features."
        email_draft_prompt = prompts.get_email_draft_prompt(t_state.info_to_send)
        draft_obj = llm_client.generate_structured(
            system_prompt=email_draft_prompt,
            user_prompt=f"Recipient Name: {t_state.details.name or 'Valued Customer'}. Recipient Email: {t_state.details.email}.",
            pydantic_model=EmailDraft,
            temperature=0.3
        )
        t_state.email_message_draft = draft_obj.body
    else:
        context_chunks = injector.query_context(t_state.pending_instruction, top_k=2)
        t_state.info_to_send = "\n---\n".join(context_chunks) if context_chunks else "Standard product documentation."
        email_draft_prompt = prompts.get_email_draft_prompt(t_state.info_to_send)
        draft_obj = llm_client.generate_structured(
            system_prompt=email_draft_prompt,
            user_prompt=f"Recipient Name: {t_state.details.name or 'Valued Customer'}. Recipient Email: {t_state.details.email}.",
            pydantic_model=EmailDraft,
            temperature=0.3
        )
        t_state.email_message_draft = draft_obj.body

    subject = f"Requested Technical Information - {config.DOMAIN_NAME}"
    was_sent = send_smtp_email(to_email=t_state.details.email, subject=subject, body_text=t_state.email_message_draft, attachment_path=attachment_file_path)

    if was_sent:
        delivery_status_response = (
            f"I have successfully compiled the requested **{t_state.pending_instruction.lower()}** "
            f"and sent a real email (with the product brochure attached) to **{t_state.details.email}**."
        )
    else:
        delivery_status_response = (
            f"I have compiled the requested **{t_state.pending_instruction.lower()}** for you.\n\n"
            f"*(Note: SMTP is not currently configured in the backend environment. A simulation log has been printed to the developer console.)*\n\n"
            f"**Email Draft Preview:**\n{t_state.email_message_draft}"
        )

    t_state.status = "none"
    t_state.pending_instruction = None

    return {"tool_state": t_state, "next_response": delivery_status_response}

# ==================== ROUTING EDGES ====================

def route_after_guardrails(state: OverallState) -> str:
    if not state.get("is_safe") or not state.get("is_in_scope"):
        return "refuse"
    return "route"

def route_after_intent(state: OverallState) -> str:
    intent = state.get("intent")
    if intent == "GREETING":
        return "greeting"
    elif intent == "TOOL_CALL":
        return "email_tool"
    else:
        return "rag"

# ==================== GRAPH BUILD ====================

workflow = StateGraph(OverallState)

workflow.add_node("guardrail_node", guardrail_node)
workflow.add_node("router_node", router_node)
workflow.add_node("refuse_node", refuse_node)
workflow.add_node("greeting_node", greeting_node)
workflow.add_node("rag_node", rag_node)
workflow.add_node("email_tool_node", email_tool_node)

workflow.set_entry_point("guardrail_node")

workflow.add_conditional_edges("guardrail_node", route_after_guardrails, {"refuse": "refuse_node", "route": "router_node"})
workflow.add_conditional_edges("router_node", route_after_intent, {"greeting": "greeting_node", "rag": "rag_node", "email_tool": "email_tool_node"})

workflow.add_edge("refuse_node", END)
workflow.add_edge("greeting_node", END)
workflow.add_edge("rag_node", END)
workflow.add_edge("email_tool_node", END)

memory_checkpointer = MemorySaver(
    serde=JsonPlusSerializer(allowed_msgpack_modules=[EmailTaskState, ToolDetails])
)

agent_graph_app = workflow.compile(checkpointer=memory_checkpointer)