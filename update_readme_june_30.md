Chatbot Frontend Integration & SMTP Setup Guide
This document contains integration copy and code blocks for:
Dynamic Suggestion Chips (Frontend Action Buttons) [2.1.0]
Automated Session-End Follow-Up (CRM Lifecycle endpoint) [1.1.2, 1.2.8]
Real-Time Response Streaming (Reader API setup) [5.1]
Google SMTP Setup (Generating App Passwords securely) [1.2.5]
1. Dynamic Suggestion Chips (Action Buttons)
To make the chatbot interactive, the API returns a string array named suggested_chips inside the JSON response of both GET /welcome and POST /chat [2.1.0].
Response Payload Structure
code
JSON
{
  "response": "Hello! Welcome to the safety assistant...",
  "intent": "GREETING",
  "session_id": "session_12345",
  "suggested_chips": [
    "Send brochure via email",
    "Contact via email"
  ]
}
Frontend Implementation
Extract the array: Access suggested_chips from the JSON response [2.1.0].
Render the buttons: Generate clickable buttons on screen, positioned just above or below the chat input box.
Handle clicks: When a user clicks a chip (e.g., "Send brochure via email"), append that text as a "user message" bubble in your local UI, and POST it as a standard chat query to the backend.
JavaScript Code Snippet
code
JavaScript
// Render suggestion buttons in UI
function displaySuggestionChips(chipsArray) {
    const chipsContainer = document.getElementById("chat-chips-container");
    chipsContainer.innerHTML = ""; // Clear old buttons

    if (!chipsArray || chipsArray.length === 0) return;

    chipsArray.forEach(chipText => {
        const button = document.createElement("button");
        button.className = "chatbot-chip-button"; // Your custom CSS styling
        button.innerText = chipText;

        // When clicked, automatically post the text to the chatbot
        button.onclick = () => {
            chipsContainer.innerHTML = ""; // Hide chips immediately on select
            simulateUserAction(chipText);
        };

        chipsContainer.appendChild(button);
    });
}

function simulateUserAction(messageText) {
    appendMessageToUI("user", messageText); // Show locally
    sendStreamingMessage(messageText, sessionID); // Stream back-end response
}
2. Automated Session-End Follow-Up
The backend has an intelligent CRM endpoint: POST /session/end?session_id=XYZ. If the user provided their name and email during the chat, calling this endpoint when they leave will automatically email them the brochure.pdf [1.1.2, 1.2.8].
When to Trigger It:
Trigger A: The user clicks the physical close ("X") button on your webpage's chatbot widget.
Trigger B: The user completely closes their browser tab or navigates away from your website.
JavaScript Code Snippet
To ensure the network request completes even if the user is closing the browser tab, use the browser's native navigator.sendBeacon API (or fetch with keepalive: true) [5.1].
code
JavaScript
const backendURL = "http://127.0.0.1:8080";

// --- TRIGGER A: User clicks the physical close/cross button on the widget ---
function onCloseChatButtonClick() {
    hideChatWidgetUI(); // Close your visual container

    // Fire-and-forget the session end signal
    fetch(`${backendURL}/session/end?session_id=${sessionID}`, {
        method: "POST",
        keepalive: true // Ensures request completes even if they close tab instantly
    });
}

// --- TRIGGER B: User closes browser tab or exits the website entirely ---
window.addEventListener("pagehide", () => {
    // navigator.sendBeacon is highly reliable for background operations on page exit
    navigator.sendBeacon(`${backendURL}/session/end?session_id=${sessionID}`);
});
3. Real-Time Response Streaming
Because streaming (POST /chat/stream) returns a continuous raw stream of text word-by-word instead of a standard JSON object, you must read the network stream using a ReadableStream reader [5.1].
JavaScript Code Snippet
code
JavaScript
async function sendStreamingMessage(userText, sessionID) {
    const botBubble = createEmptyChatBubbleInUI("assistant");

    try {
        const response = await fetch(`${backendURL}/chat/stream`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                session_id: sessionID,
                message: userText
            })
        });

        if (!response.ok) throw new Error("Streaming request failed.");

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let isDone = false;

        while (!isDone) {
            const { value, done } = await reader.read();
            isDone = done;
            
            if (value) {
                const textChunk = decoder.decode(value, { stream: !isDone });
                botBubble.innerHTML += textChunk; // Append words progressively
            }
        }
    } catch (error) {
        console.error("Streaming error:", error);
        botBubble.innerHTML = "I ran into a connection error while trying to generate a response.";
    }
}
4. Generating Google SMTP App Passwords
To enable the backend to send physical emails (and attach the PDF brochure) using a Gmail account [1.1.2], you cannot use your normal login password. Google security policies require a dedicated 16-digit App Password [1.2.5].
Step-by-Step Instructions:
1. Turn On 2-Step Verification (Prerequisite)
Google will not allow you to generate an App Password unless 2-Step Verification (2FA) is active on the account [1.2.4].
Go to your Google Account Dashboard [1.2.4].
Click on Security in the left-hand menu [1.2.4].
Under the "How you sign in to Google" section, check 2-Step Verification [1.2.4].
If it is turned Off, follow the prompts to configure it [1.2.4].
2. Generate the 16-Digit App Password
Once 2-Step Verification is active, return to the Security page [1.2.4].
Scroll down and click on 2-Step Verification [1.2.4].
Scroll to the very bottom of the page and click on App passwords [1.2.4]. (Shortcut: Type "App passwords" directly into the search bar at the top of your Google Account page.) [1.2.5]
Type a recognizable label under "App name" (e.g., VoltGuard SMTP Client) [1.2.5].
Click Create [1.2.5].
A pop-up box will display a unique 16-character code (e.g., abcd efgh ijkl mnop) [1.1.1, 1.2.5]. Copy this code immediately. (Once closed, you cannot view this code again.) [1.2.5]
3. Update the .env File
When adding the copied code to your backend environment variables, remove any spaces:
code
Ini
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your_sender_account@gmail.com

# PASTE YOUR copied 16-DIGIT CODE HERE (NO SPACES)
SMTP_PASSWORD=abcdefghijklmnop