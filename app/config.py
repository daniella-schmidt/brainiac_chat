import os
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-troque-esta-chave")
    DATABASE = os.getenv("DATABASE_PATH", os.path.join(BASE_DIR, "instance", "secretaria.db"))
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    GEMINI_FALLBACK_MODELS = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
    WEBHOOK_TOKEN = os.getenv("WEBHOOK_TOKEN", "")
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "")   # vazio = integração desligada
    GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", os.path.join(BASE_DIR, "instance", "google-calendar.json"))
    HISTORY_LIMIT = 30          # mensagens enviadas ao Gemini como contexto
    MAX_MESSAGE_LENGTH = 2000
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_HTTPONLY = True