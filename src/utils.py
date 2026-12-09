import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from src import config

def extract_json_block(text: str) -> str:
    """
    Lexical Balanced-Bracket Parser.
    Extracts the first complete JSON object {...} from text, ignoring 
    any trailing characters, double braces, or conversational postambles.
    """
    start = text.find('{')
    if start == -1:
        return text
        
    brace_count = 0
    in_string = False
    escape_char = False
    
    # Traverse text starting from the first open brace
    for i in range(start, len(text)):
        char = text[i]
        
        # Track string boundaries so we ignore brackets inside quote values
        if char == '"' and not escape_char:
            in_string = not in_string
            
        if not in_string:
            if char == '{':
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0:
                    # Found the exact matching closing brace. Cut off and return immediately.
                    return text[start:i+1]
        
        # Track escape characters inside strings
        if char == '\\' and not escape_char:
            escape_char = True
        else:
            escape_char = False
            
    # Fallback to basic search if balanced parse fails
    end = text.rfind('}')
    if end != -1:
        return text[start:end+1]
    return text

def send_smtp_email(to_email: str, subject: str, body_text: str, attachment_path: str = None) -> bool:
    """
    Connects to the configured SMTP server and sends a text email, 
    optionally attaching a physical document (like a PDF).
    """
    if not config.SMTP_SERVER or not config.SMTP_USERNAME or not config.SMTP_PASSWORD:
        print("[EMAIL CONFIG WARNING] SMTP parameters are incomplete in .env. Falling back to terminal simulation.")
        return False

    try:
        msg = MIMEMultipart()
        msg['From'] = config.SMTP_USERNAME
        msg['To'] = to_email
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body_text, 'plain'))
        
        if attachment_path:
            if os.path.exists(attachment_path):
                print(f"[SMTP] Attaching document: {attachment_path}...")
                filename = os.path.basename(attachment_path)
                
                with open(attachment_path, "rb") as attachment:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(attachment.read())
                
                encoders.encode_base64(part)
                part.add_header(
                    "Content-Disposition",
                    f"attachment; filename={filename}",
                )
                msg.attach(part)
            else:
                print(f"[SMTP WARNING] Attachment path not found on disk: {attachment_path}. Sending text-only instead.")
        
        print(f"[SMTP] Connecting to {config.SMTP_SERVER}:{config.SMTP_PORT}...")
        server = smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT)
        server.starttls()
        server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        print(f"[EMAIL SUCCESS] Physical email (with attachment if specified) sent to {to_email}.")
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] Failed to send SMTP email: {str(e)}")
        return False