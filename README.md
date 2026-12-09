This is a RAG chatbot based on company related information, with email agent capability.

# Stateful Domain RAG Chatbot Service

This backend service manages document parsing (PDF, TXT, MD), local semantic search embeddings, and houses an advanced Llama-based LLM routing assistant with prompt guardrails and conversational history state management.

---

## 🛠️ Requirements & Quickstart

### 1. Set up Environment Variables
Create a file named `.env` in the root folder of this project:
```ini
LLM_API_KEY=your_private_api_key_here
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama3-8b-8192
```

> **API Key Generation:**
> - To get a fast and free/cheap Llama API key, go to [Groq Console](https://console.groq.com/) or [Together AI](https://www.together.ai/).
> - Log in, generate a chat completion API key, and paste it into `.env` as shown above.

### 2. Install Dependencies
Run the setup commands in your terminal:
```bash
pip install -r requirements.txt
```

### 3. Placing Project Documents
Put any technical documents, user guides, or electrical safety specs in the `data/` folder:
- Supported formats: **PDF**, **Text (.txt)**, and **Markdown (.md)**.
- If the `data/` folder is not created yet, starting the server will automatically create it.

---

## 🚀 Running the API Server

Launch the local development server with:
```bash
uvicorn src.main:app --reload --port 8000
```
- Interactive API Docs will load at: `http://127.0.0.1:8000/docs`
- Service Health endpoint: `http://127.0.0.1:8000/health`

---

## 🔌 API Documentation for Web Developer (Frontend Integration)

### 1. Ingest Data (Whenever new documents are added to `/data`)
If you add or modify files inside the `/data` directory, call this endpoint to automatically chunk, embed, and rebuild the vector search index.

*   **Endpoint:** `/ingest`
*   **Method:** `POST`
*   **Response:**
```json
{
  "status": "success",
  "message": "Documents processed and indexed successfully."
}
```

### 2. Interactive Stateful Chat Endpoint
This endpoint keeps track of conversational states per session. Generate a unique ID (such as a UUID) on the frontend for each browser session or user to keep the conversation flowing naturally.

*   **Endpoint:** `/chat`
*   **Method:** `POST`
*   **Headers:** `Content-Type: application/json`
*   **Payload Schema:**
```json
{
  "session_id": "user_browser_uuid_1029",
  "message": "What safety precautions must be followed for electrical hazards?"
}
```

*   **Response Schema Examples:**

    *   **Successful RAG Response:**
    ```json
    {
      "response": "According to the device manual page 4, always wear class-0 insulated gloves and verify grounding circuits before energizing the electronic terminal.",
      "intent": "RAG",
      "session_id": "user_browser_uuid_1029"
    }
    ```

    *   **Off-Scope/Out of Domain Query (e.g., asking for python scripts or math):**
    ```json
    {
      "response": "I am strictly a safety assistant for Electrical Safety & Electronic Device Operations Assistant. I cannot provide coding, mathematics, general advice, or creative content.",
      "intent": "REFUSED",
      "session_id": "user_browser_uuid_1029"
    }
    ```

    *   **Greeting Intent:**
    ```json
    {
      "response": "Hello! I am your safety operations assistant. How can I help you check system protocols today?",
      "intent": "GREETING",
      "session_id": "user_browser_uuid_1029"
    }
    ```

### 3. Sample JavaScript Fetch Call
Here is how you can easily connect the chatbot UI icon popup to this API:

```javascript
async function askChatbot(userMessage, sessionID) {
    const response = await fetch("http://127.0.0.1:8000/chat", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            session_id: sessionID,
            message: userMessage
        })
    });
    
    const data = await response.json();
    return data.response; // Output to chat box window UI
}
```

---
