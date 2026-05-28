"""Configuração global do RadTask."""

import os
from pathlib import Path


# ──────────────────────────────────────────────────────────────────────────────
# Diretório de dados
# ──────────────────────────────────────────────────────────────────────────────

RADTASK_DIR = Path.home() / ".radtask"
RADTASK_DIR.mkdir(exist_ok=True)

# Caminhos dos arquivos de configuração
_env_path     = RADTASK_DIR / ".env"        # legado (texto puro)
_env_enc_path = RADTASK_DIR / ".env.enc"    # atual  (AES-256-GCM)

# ──────────────────────────────────────────────────────────────────────────────
# Carregamento seguro da configuração
# ──────────────────────────────────────────────────────────────────────────────

def _load_config() -> None:
    """
    Carrega as variáveis de configuração em os.environ.

    Ordem de resolução:
      1. .env.enc  existe → decifra via Keyring/PBKDF2 e injeta em os.environ
      2. .env      existe → modo legado; exibe aviso de migração
      3. Nenhum           → primeira execução; variáveis ficam vazias
    """
    if _env_enc_path.exists():
        try:
            from radtask.security import keyring_backend, vault
            key  = keyring_backend.load_key(RADTASK_DIR)
            text = vault.decrypt_file(_env_enc_path, key).decode("utf-8")
            for k, v in vault.parse_env_text(text).items():
                os.environ.setdefault(k, v)
        except Exception as exc:
            print(
                f"[RadTask] ⚠  Erro ao decifrar configuração: {exc}\n"
                "         Execute 'task --config' para reconfigurar."
            )
        return

    if _env_path.exists():
        # Modo legado — carrega com python-dotenv e avisa
        from dotenv import load_dotenv
        load_dotenv(_env_path)
        print(
            "\n[RadTask] ⚠  Configuração em texto puro detectada (~/.radtask/.env).\n"
            "          Execute 'task --config' e escolha [5] para criptografar.\n"
        )
        return

    # Primeira execução: sem configuração ainda


_load_config()


# ──────────────────────────────────────────────────────────────────────────────
# Variáveis de configuração
# ──────────────────────────────────────────────────────────────────────────────

# --- Provedor de IA ---
AI_PROVIDER: str = os.getenv("AI_PROVIDER", "gemini").lower()

# --- Google Gemini ---
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL:   str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# --- Ollama ---
OLLAMA_HOST:  str = os.getenv("OLLAMA_HOST",  "http://localhost:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2")

# --- Banco de Dados ---
_db_raw = os.getenv("RADTASK_DB_PATH", str(RADTASK_DIR / "db.sqlite"))
DB_PATH: Path = Path(_db_raw).expanduser()

# --- Google Calendar ---
_creds_raw = os.getenv("GOOGLE_CREDENTIALS_PATH", str(RADTASK_DIR / "credentials.json"))
_token_raw = os.getenv("GOOGLE_TOKEN_PATH",        str(RADTASK_DIR / "token.json"))
GOOGLE_CREDENTIALS_PATH: Path = Path(_creds_raw).expanduser()
GOOGLE_TOKEN_PATH:        Path = Path(_token_raw).expanduser()

# Caminhos dos arquivos cifrados do Google Calendar
GOOGLE_CREDENTIALS_ENC_PATH: Path = RADTASK_DIR / "credentials.json.enc"
GOOGLE_TOKEN_ENC_PATH:        Path = RADTASK_DIR / "token.json.enc"

# Escopos necessários para o Google Calendar
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/calendar"]


# ──────────────────────────────────────────────────────────────────────────────
# Helpers de verificação
# ──────────────────────────────────────────────────────────────────────────────

def is_gemini_configured() -> bool:
    return bool(GEMINI_API_KEY)


def is_calendar_configured() -> bool:
    return GOOGLE_CREDENTIALS_PATH.exists() or GOOGLE_CREDENTIALS_ENC_PATH.exists()


def is_encrypted() -> bool:
    """Retorna True se a configuração está sendo armazenada de forma cifrada."""
    return _env_enc_path.exists()


def get_env_path() -> Path:
    """Retorna o caminho do arquivo .env legado (texto puro)."""
    return _env_path


def get_env_enc_path() -> Path:
    """Retorna o caminho do arquivo .env.enc (cifrado)."""
    return _env_enc_path
