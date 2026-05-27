"""Configuração global do RadTask."""

import os
from pathlib import Path
from dotenv import load_dotenv

# Diretório de dados do RadTask
RADTASK_DIR = Path.home() / ".radtask"
RADTASK_DIR.mkdir(exist_ok=True)

# Carrega variáveis de ambiente de ~/.radtask/.env (se existir)
_env_path = RADTASK_DIR / ".env"
load_dotenv(_env_path)

# --- Provedor de IA ---
AI_PROVIDER: str = os.getenv("AI_PROVIDER", "gemini").lower()

# --- Google Gemini ---
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# --- Ollama ---
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2")

# --- Banco de Dados ---
_db_raw = os.getenv("RADTASK_DB_PATH", str(RADTASK_DIR / "db.sqlite"))
DB_PATH: Path = Path(_db_raw).expanduser()

# --- Google Calendar ---
_creds_raw = os.getenv("GOOGLE_CREDENTIALS_PATH", str(RADTASK_DIR / "credentials.json"))
_token_raw = os.getenv("GOOGLE_TOKEN_PATH", str(RADTASK_DIR / "token.json"))
GOOGLE_CREDENTIALS_PATH: Path = Path(_creds_raw).expanduser()
GOOGLE_TOKEN_PATH: Path = Path(_token_raw).expanduser()

# Escopos necessários para o Google Calendar
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/calendar"]


def is_gemini_configured() -> bool:
    return bool(GEMINI_API_KEY)


def is_calendar_configured() -> bool:
    return GOOGLE_CREDENTIALS_PATH.exists()


def get_env_path() -> Path:
    return _env_path
