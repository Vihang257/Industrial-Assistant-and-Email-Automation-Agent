import os
import time
import imaplib
import email
from email.header import decode_header
import re
import requests
from dotenv import load_dotenv

# Absolute pathing for environment loading
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(dotenv_path=ENV_PATH, override=True)

# Configuration pulling
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
API_URL = "http://127.0.0.1:8081/email/inbound"

def get_email_body(msg) -> str:
    """Helper function to parse plain text body from multipart emails."""
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))
            if content_type == "text/plain" and "attachment" not in content_disposition:
                try:
                    body = part.get_payload(decode=True).decode(errors="ignore")
                except Exception:
                    pass
                break
    else:
        try:
            body = msg.get_payload(decode=True).decode(errors="ignore")
        except Exception:
            pass
    return body.strip()

def poll_inbox():
    if not SMTP_USERNAME or not SMTP_PASSWORD:
        print("[POLLER ERROR] SMTP credentials are not fully configured in your .env file.")
        return

    try:
        # 1. Establish SSL connection to IMAP server
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(SMTP_USERNAME, SMTP_PASSWORD)
        mail.select("inbox")

        # 2. Search for UNSEEN (unread) messages
        status, response = mail.search(None, "UNSEEN")
        mail_ids = response[0].split()

        if not mail_ids:
            # Clean disconnect if inbox has no unread messages
            mail.close()
            mail.logout()
            return

        # 3. CRITICAL CHANGE: Extract ONLY the single newest unread email (last index in chronological results)
        latest_mail_id = mail_ids[-1]
        
        print(f"\n📬 [POLLER] Found {len(mail_ids)} unread email(s). Processing the single latest incoming message...")

        # Fetch only the latest email
        status, data = mail.fetch(latest_mail_id, "(RFC822)")
        raw_email = data[0][1]

        # Parse mail object
        msg = email.message_from_bytes(raw_email)

        # Decode Subject
        subject, encoding = decode_header(msg["Subject"] or "No Subject")[0]
        if isinstance(subject, bytes):
            subject = subject.decode(encoding or "utf-8", errors="ignore")

        # Extract Sender Email Address
        sender = msg.get("From", "")
        email_match = re.search(r"<([^>]+)>", sender)
        sender_email = email_match.group(1).strip() if email_match else sender.strip()

        # Extract Text Body
        body = get_email_body(msg)

        print(f"[POLLER] Forwarding latest mail ID {latest_mail_id.decode()} from: {sender_email} (Subject: {subject})")

        # POST payload to FastAPI Inbound endpoint
        payload = {
            "sender": sender_email,
            "subject": subject,
            "body": body
        }
        
        try:
            resp = requests.post(API_URL, json=payload, timeout=20)
            
            if resp.status_code == 200:
                print(f"[POLLER SUCCESS] Backend successfully processed the latest email. Marking as read.")
                # Mark this single email as read on the server
                mail.store(latest_mail_id, "+FLAGS", "\\Seen")
            else:
                print(f"[POLLER ERROR] Backend returned status {resp.status_code}: {resp.text}")
                
        except Exception as e:
            print(f"[POLLER EXCEPTION] Failed to connect to FastAPI endpoint: {e}")

        # Safely logout
        mail.close()
        mail.logout()

    except Exception as e:
        print(f"[POLLER CRITICAL FAILURE] IMAP socket failure: {e}")

if __name__ == "__main__":
    print(f"🚀 VoltGuard Inbound Email Polling Daemon active.")
    print(f"Monitoring server: {IMAP_SERVER}:{IMAP_PORT}")
    print(f"Targeting FastAPI Endpoint: {API_URL}")
    print("Press Ctrl+C to stop.\n")
    
    while True:
        poll_inbox()
        time.sleep(30)  # Check mailbox every 30 seconds