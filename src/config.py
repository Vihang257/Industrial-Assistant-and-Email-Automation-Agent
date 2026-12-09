import os
from dotenv import load_dotenv

# Get absolute path of the root directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")

# Force-load dotenv and override any cached terminal variables
load_dotenv(dotenv_path=ENV_PATH, override=True)

# API Configuration - Load a list of rotating API keys
raw_keys = os.getenv("LLM_API_KEYS", "")
if raw_keys:
    # Split by comma and strip any whitespace/empty elements
    LLM_API_KEYS = [key.strip() for key in raw_keys.split(",") if key.strip()]
else:
    # Backwards compatibility: Fallback to single LLM_API_KEY
    single_key = os.getenv("LLM_API_KEY", "")
    LLM_API_KEYS = [single_key] if single_key else []

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")

# Real Email SMTP Configuration
SMTP_SERVER = os.getenv("SMTP_SERVER", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")  # App-specific password

OWNER_EMAIL = os.getenv("OWNER_EMAIL", "")
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))

# Directories
DATA_DIR = os.path.join(BASE_DIR, "data")
VECTOR_DB_DIR = os.path.join(BASE_DIR, "vector_store")

# Domain Context Guidelines
DOMAIN_NAME = "Electrical Safety & Electronic Device Operations Assistant"
# Load the dynamic product/device name from .env
DEVICE_NAME = os.getenv("DEVICE_NAME", "VoltGuard")
DOMAIN_RESTRICTIONS = """
You are a highly specific assistant for our proprietary Electrical Safety & Electronic Device system.
- You must ONLY answer questions about electrical safety, device operations, device maintenance, or related specifications contained in the documents.
- You are forbidden to write code, solve general mathematics, write stories, or perform general-purpose tasks.
- If the user asks for anything unrelated, politely decline and steer them back to safety operations.
"""

# =================== TEMP DIAGNOSTICS PRINT ===================
print("\n" + "⚙️" * 20 + " CONFIG DIAGNOSTICS " + "⚙️" * 20)
print(f"1. Python is looking for .env at: {ENV_PATH}")
print(f"2. Does the .env file exist there?: {os.path.exists(ENV_PATH)}")
print(f"3. Loaded LLM_MODEL from config:  {LLM_MODEL}")
print(f"4. Total Rotating LLM API Keys Loaded: {len(LLM_API_KEYS)}")
print("⚙️" * 50 + "\n")
# ==============================================================