from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Optional
import os

from src import config
from src.ingestion import DocumentIngector
from src.agent_graph import agent_graph_app, guardrails, llm_client, router
from src import prompts
from src.schemas import (
    GeneralResponse, EmailDraft, EmailTaskState, ToolDetails,
    InboundClassification, InboundEmailRequest
)
from src.utils import send_smtp_email

injector = DocumentIngector()

DEFAULT_CHIPS = ["Send brochure via email", "Contact via email"]

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Checking document vector database...")
    if os.path.exists(config.DATA_DIR) and len(os.listdir(config.DATA_DIR)) > 0:
        injector.run_ingestion()
    else:
        print("Data directory empty or missing. Awaiting documents.")
    yield
    print("Shutting down safety assistant backend...")

app = FastAPI(
    title="Electrical Safety Chatbot Backend (LangGraph)",
    version="2.3.0",
    description="Production-grade multi-turn conversational agent using LangGraph.",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    session_id: str = Field(..., description="Unique thread/session ID for conversational persistence")
    message: str = Field(..., description="User's query")

class ChatResponse(BaseModel):
    response: str
    intent: str
    session_id: str
    suggested_chips: Optional[List[str]] = None

@app.get("/welcome", response_model=ChatResponse, tags=["Chat"])
def get_welcome_message(session_id: str):
    welcome_text = prompts.WELCOME_TEXT
    
    thread_config = {"configurable": {"thread_id": session_id}}
    initial_history_values = {
        "messages": [{"role": "assistant", "content": welcome_text}]
    }
    
    try:
        agent_graph_app.update_state(thread_config, initial_history_values)
    except Exception as e:
        print(f"[WELCOME STATE WARNING] Could not pre-populate session memory: {e}")

    return ChatResponse(
        response=welcome_text, 
        intent="GREETING", 
        session_id=session_id,
        suggested_chips=DEFAULT_CHIPS
    )

@app.post("/ingest", tags=["Ingestion"])
def trigger_ingestion():
    success = injector.run_ingestion()
    if success:
        return {"status": "success", "message": "Documents processed and indexed successfully."}
    else:
        return {"status": "error", "message": "No valid documents found. Ensure files are in the 'data' directory."}

@app.post("/chat", response_model=ChatResponse, tags=["Chat"])
def chat_endpoint(request: ChatRequest):
    session_id = request.session_id
    query = request.message.strip()

    if not query:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    thread_config = {"configurable": {"thread_id": session_id}}
    inputs = {"messages": [{"role": "user", "content": query}], "session_id": session_id}

    try:
        output = agent_graph_app.invoke(inputs, config=thread_config)
        return ChatResponse(
            response=output.get("next_response", "I ran into a processing error."), 
            intent=output.get("intent", "UNKNOWN"), 
            session_id=session_id,
            suggested_chips=DEFAULT_CHIPS
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Graph Execution Error: {str(e)}")

@app.post("/chat/stream", tags=["Chat"])
def chat_stream_endpoint(request: ChatRequest):
    session_id = request.session_id
    query = request.message.strip()

    if not query:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    assessment = guardrails.assess_query(query, llm_client)
    if not assessment.is_safe:
        def safety_fallback():
            yield "I cannot comply with requests trying to alter system rules or bypass security checks."
        return StreamingResponse(safety_fallback(), media_type="text/plain")

    if not assessment.is_in_scope:
        def scope_fallback():
            refusal_msg = assessment.refusal_reason or "I can only assist with electrical system safety."
            yield f"Request Refused: {refusal_msg}"
        return StreamingResponse(scope_fallback(), media_type="text/plain")

    routing_result = router.route_query(query)
    intent = routing_result.intent

    thread_config = {"configurable": {"thread_id": session_id}}
    state = agent_graph_app.get_state(thread_config)
    history = state.values.get("messages", []) if state.values else []
    
    pruned_history = history[-8:]

    def event_stream_generator():
        accumulated_response = ""
        
        if intent == "GREETING":
            greeting_obj = llm_client.generate_structured(
                system_prompt=prompts.GREETING_SYSTEM_PROMPT,
                user_prompt=query,
                pydantic_model=GeneralResponse,
                history=pruned_history
            )
            accumulated_response = greeting_obj.reply
            yield greeting_obj.reply

        elif intent == "RAG":
            context_chunks = injector.query_context(query, top_k=3)
            context_text = "\n---\n".join(context_chunks)
            system_prompt = prompts.get_rag_prompt(context_text)
            
            rag_obj = llm_client.generate_structured(
                system_prompt=system_prompt,
                user_prompt=query,
                pydantic_model=GeneralResponse,
                history=pruned_history
            )
            accumulated_response = f"{rag_obj.reply}{prompts.RAG_FOOTER}"
            
            yield rag_obj.reply
            yield prompts.RAG_FOOTER

        else:  # TOOL_CALL
            inputs = {"messages": [{"role": "user", "content": query}], "session_id": session_id}
            output = agent_graph_app.invoke(inputs, config=thread_config)
            yield output.get("next_response", "Tool execution completed.")
            return

        updated_history = {
            "messages": history + [{"role": "user", "content": query}, {"role": "assistant", "content": accumulated_response}]
        }
        agent_graph_app.update_state(thread_config, updated_history)

    return StreamingResponse(event_stream_generator(), media_type="text/event-stream")

@app.post("/session/end", tags=["System"])
def end_session_endpoint(session_id: str):
    thread_config = {"configurable": {"thread_id": session_id}}
    state = agent_graph_app.get_state(thread_config)
    
    if not state or not state.values:
        return {"status": "skipped", "reason": "No active session history found."}
        
    t_state = state.values.get("tool_state")
    if not t_state:
        return {"status": "skipped", "reason": "No user session state captured."}

    user_email = t_state.details.email
    user_name = t_state.details.name or "Valued Customer"

    if user_email and not t_state.follow_up_sent:
        print(f"[CRM] Triggering automatic session-end follow-up for {user_email}...")
        
        follow_up_text = prompts.get_follow_up_email_draft(user_name)
        attachment_file_path = os.path.join(config.DATA_DIR, "brochure.pdf")
        subject = f"Thank you for visiting - {config.DOMAIN_NAME}"

        was_sent = send_smtp_email(
            to_email=user_email,
            subject=subject,
            body_text=follow_up_text,
            attachment_path=attachment_file_path
        )

        if was_sent:
            t_state.follow_up_sent = True
            agent_graph_app.update_state(thread_config, {"tool_state": t_state})
            return {"status": "success", "message": f"Follow-up email dispatched successfully to {user_email}."}
        else:
            return {"status": "failed", "reason": "SMTP sending failed. Verify server settings."}

    return {"status": "skipped", "reason": "Follow-up already sent or email ID missing."}

@app.post("/email/inbound", tags=["System"])
def receive_inbound_email(request: InboundEmailRequest):
    """
    Standardizes and processes incoming emails.
    Uses the sender's email directly as the session_id to maintain history context!
    """
    sender = request.sender.strip()
    subject = request.subject.strip()
    body = request.body.strip()
    
    if not sender or not body:
        raise HTTPException(status_code=400, detail="Sender and body parameters cannot be empty.")
        
    # Stateful Continuity: Set session_id to the sender's email address
    session_id = sender
    thread_config = {"configurable": {"thread_id": session_id}}
    
    # Retrieve existing state
    state = agent_graph_app.get_state(thread_config)
    history = state.values.get("messages", []) if (state and state.values) else []
    t_state = state.values.get("tool_state") if (state and state.values) else None
    
    if not t_state:
        # Initialize default state for email sender if missing
        t_state = EmailTaskState(task="email", details=ToolDetails(email=sender), status="none")
    
    # 1. Structure Inbound Intent Routing using Pydantic
    classification = llm_client.generate_structured(
        system_prompt=prompts.INBOUND_CLASSIFICATION_PROMPT,
        user_prompt=f"Subject: {subject}\nBody: {body}",
        pydantic_model=InboundClassification
    )
    
    print(f"\n📬 [INBOUND EMAIL CAPTURED] From: {sender}")
    print(f"Classification Route: {classification.route} (Reasoning: {classification.reasoning})\n")
    
    attachment_file_path = os.path.join(config.DATA_DIR, "brochure.pdf")
    
    if classification.route == "AUTO_RAG_REPLY":
        # Run standard vector search on email body
        context_chunks = injector.query_context(body, top_k=3)
        context_text = "\n---\n".join(context_chunks)
        
        system_prompt = prompts.get_inbound_auto_reply_prompt(context_text)
        draft_obj = llm_client.generate_structured(
            system_prompt=system_prompt,
            user_prompt=f"Reply to Inbound Email from {sender}:\n{body}",
            pydantic_model=EmailDraft
        )
        
        reply_subject = f"Re: {subject}" if not subject.lower().startswith("re:") else subject
        
        # Send physical response, unconditionally attaching the PDF brochure
        was_sent = send_smtp_email(
            to_email=sender,
            subject=reply_subject,
            body_text=draft_obj.body,
            attachment_path=attachment_file_path
        )
        
        # Log email exchange to conversational history thread
        updated_history = history + [
            {"role": "user", "content": f"[Inbound Email] Subject: {subject}\n{body}"},
            {"role": "assistant", "content": f"[Automated Response] {draft_obj.body}"}
        ]
        agent_graph_app.update_state(thread_config, {"messages": updated_history, "tool_state": t_state})
        
        return {"status": "auto_replied", "recipient": sender, "smtp_success": was_sent}
        
    else:  # HUMAN_ESCALATION
        if not config.OWNER_EMAIL:
            print("[CRM ERROR] Owner email is not configured in .env. Cannot escalate.")
            return {"status": "failed", "reason": "System OWNER_EMAIL settings not configured."}
        
        # Format history block for manual review
        history_str = ""
        for msg in history:
            history_str += f"- {msg['role'].upper()}: {msg['content']}\n"
        if not history_str:
            history_str = "No prior chat history found."
            
        # Draft escalation alert using LLM schema
        alert_prompt = prompts.get_escalation_alert_prompt(sender, body, history_str)
        alert_draft_obj = llm_client.generate_structured(
            system_prompt=alert_prompt,
            user_prompt="Compile internal alert notification.",
            pydantic_model=EmailDraft
        )
        
        # Send notification email to owner
        alert_subject = f"[URGENT ESCALATION] Support Inquiry from {sender}"
        was_sent_to_owner = send_smtp_email(
            to_email=config.OWNER_EMAIL,
            subject=alert_subject,
            body_text=alert_draft_obj.body
        )
        
        # Send receipt confirmation with brochure to user
        receipt_body = (
            "Hello,\n\n"
            "Thank you for contacting us. Your technical safety inquiry has been successfully "
            "forwarded to our engineering division for manual review. An engineer will contact you shortly.\n\n"
            "Best regards,\n"
            "VoltGuard Safety Support Team"
        )
        receipt_subject = f"Receipt Confirmation - {subject}"
        was_sent_to_customer = send_smtp_email(
            to_email=sender,
            subject=receipt_subject,
            body_text=receipt_body,
            attachment_path=attachment_file_path  # Attached for helpfulness
        )
        
        # Save escalation log to memory state
        updated_history = history + [
            {"role": "user", "content": f"[Inbound Email] Subject: {subject}\n{body}"},
            {"role": "assistant", "content": f"[Escalated to Engineering Admin] Confirmation receipt sent."}
        ]
        agent_graph_app.update_state(thread_config, {"messages": updated_history, "tool_state": t_state})
        
        return {
            "status": "escalated", 
            "escalation_sent": was_sent_to_owner, 
            "receipt_sent": was_sent_to_customer
        }

@app.get("/health", tags=["System"])
def health_check():
    return {"status": "online", "llm_connected": bool(config.LLM_API_KEY), "vector_db_path": config.VECTOR_DB_DIR}