"""
Comando: task --config [--install-daemon] [--setup-calendar]

Gerencia as configurações do RadTask:
  - Configura chave de API Gemini
  - Configura provedor de IA
  - Instala o daemon de alertas via systemd user service
  - Inicializa o fluxo OAuth do Google Calendar
"""

import os
import sys
import subprocess
from pathlib import Path

from radtask import config


# ──────────────────────────────────────────────────────────────────────────────
# Helpers de I/O
# ──────────────────────────────────────────────────────────────────────────────

def _ask(prompt: str, default: str = "") -> str:
    display = f"{prompt} [{default}]: " if default else f"{prompt}: "
    try:
        value = input(display).strip()
    except (KeyboardInterrupt, EOFError):
        print("\nOperacao cancelada.")
        sys.exit(0)
    return value if value else default


def _load_env() -> dict:
    """Lê o arquivo .env atual e retorna um dicionário de chave=valor."""
    env_path = config.get_env_path()
    if not env_path.exists():
        return {}
    result = {}
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            result[k.strip()] = v.strip()
    return result


def _save_env(values: dict) -> None:
    """Persiste o dicionário como arquivo .env em ~/.radtask/.env."""
    env_path = config.get_env_path()
    config.RADTASK_DIR.mkdir(parents=True, exist_ok=True)

    lines = []
    for k, v in values.items():
        lines.append(f"{k}={v}")

    env_path.write_text("\n".join(lines) + "\n")
    print(f"Configuracoes salvas em: {env_path}")


# ──────────────────────────────────────────────────────────────────────────────
# Configuração de API / IA
# ──────────────────────────────────────────────────────────────────────────────

def _configure_ai(current: dict) -> dict:
    print()
    print("=== Configuracao de IA ===")

    provider = _ask(
        "Provedor de IA [gemini/ollama]",
        current.get("AI_PROVIDER", "gemini")
    ).lower()

    current["AI_PROVIDER"] = provider

    if provider == "gemini":
        key = _ask("GEMINI_API_KEY", current.get("GEMINI_API_KEY", ""))
        if key:
            current["GEMINI_API_KEY"] = key
        model = _ask("Modelo Gemini", current.get("GEMINI_MODEL", "gemini-2.0-flash"))
        current["GEMINI_MODEL"] = model or "gemini-2.0-flash"

    elif provider == "ollama":
        host = _ask("Ollama host", current.get("OLLAMA_HOST", "http://localhost:11434"))
        current["OLLAMA_HOST"] = host or "http://localhost:11434"
        model = _ask("Modelo Ollama", current.get("OLLAMA_MODEL", "llama3.2"))
        current["OLLAMA_MODEL"] = model or "llama3.2"

    return current


# ──────────────────────────────────────────────────────────────────────────────
# Setup Google Calendar
# ──────────────────────────────────────────────────────────────────────────────

def _setup_calendar() -> None:
    print()
    print("=== Configuracao do Google Calendar ===")
    print()
    print("Passos necessarios:")
    print("  1. Acesse: https://console.cloud.google.com/")
    print("  2. Crie um projeto e ative a 'Google Calendar API'")
    print("  3. Em 'Credenciais': crie um OAuth2 Client ID (tipo: Desktop App)")
    print("  4. Baixe o arquivo credentials.json")
    print(f"  5. Coloque o arquivo em: {config.GOOGLE_CREDENTIALS_PATH}")
    print()

    if not config.GOOGLE_CREDENTIALS_PATH.exists():
        print(f"Arquivo nao encontrado em: {config.GOOGLE_CREDENTIALS_PATH}")
        creds_input = _ask(
            "Informe o caminho do credentials.json (ou Enter para pular)"
        )
        if creds_input:
            src = Path(creds_input).expanduser()
            if src.exists():
                config.RADTASK_DIR.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.copy(src, config.GOOGLE_CREDENTIALS_PATH)
                print(f"Copiado para: {config.GOOGLE_CREDENTIALS_PATH}")
            else:
                print(f"Arquivo nao encontrado: {creds_input}")
                return
        else:
            return

    print()
    print("Iniciando autenticacao OAuth2 (o browser sera aberto)...")
    try:
        from radtask.calendar_sync.google_calendar import get_service
        get_service()
        print("Google Calendar configurado com sucesso!")
    except Exception as exc:
        print(f"Erro durante autenticacao: {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# Instalação do daemon via systemd
# ──────────────────────────────────────────────────────────────────────────────

_SERVICE_TEMPLATE = """\
[Unit]
Description=RadTask Alert Daemon
Documentation=https://github.com/seu-usuario/radtask
After=graphical-session.target

[Service]
Type=simple
ExecStart={python} -m radtask.alerts.daemon
Restart=always
RestartSec=30
Environment=DISPLAY=:0

[Install]
WantedBy=default.target
"""


def _install_daemon() -> None:
    print()
    print("=== Instalacao do daemon de alertas (systemd user) ===")

    systemd_dir = Path.home() / ".config" / "systemd" / "user"
    systemd_dir.mkdir(parents=True, exist_ok=True)

    service_path = systemd_dir / "radtaskd.service"
    python_path = sys.executable

    service_content = _SERVICE_TEMPLATE.format(python=python_path)
    service_path.write_text(service_content)
    print(f"Service file criado: {service_path}")

    # Recarregar, habilitar e iniciar
    cmds = [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "radtaskd.service"],
        ["systemctl", "--user", "start", "radtaskd.service"],
    ]

    for cmd in cmds:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            print(f"OK: {' '.join(cmd)}")
        else:
            print(f"Aviso: {' '.join(cmd)} falhou: {result.stderr.strip()}")

    print()
    print("Daemon instalado! Para verificar o status:")
    print("  systemctl --user status radtaskd.service")
    print()
    print("Para ver os logs:")
    print("  journalctl --user -u radtaskd.service -f")


# ──────────────────────────────────────────────────────────────────────────────
# Status atual
# ──────────────────────────────────────────────────────────────────────────────

def _show_status() -> None:
    print()
    print("=== RadTask — Configuracao Atual ===")
    print()

    env = _load_env()

    ai_provider = env.get("AI_PROVIDER", "gemini")
    print(f"Provedor de IA:  {ai_provider}")

    if ai_provider == "gemini":
        key = env.get("GEMINI_API_KEY", "")
        masked = f"{key[:8]}..." if len(key) > 8 else ("(nao configurada)" if not key else key)
        print(f"Gemini API Key:  {masked}")
        print(f"Gemini Model:    {env.get('GEMINI_MODEL', 'gemini-2.0-flash')}")
    elif ai_provider == "ollama":
        print(f"Ollama Host:     {env.get('OLLAMA_HOST', 'http://localhost:11434')}")
        print(f"Ollama Model:    {env.get('OLLAMA_MODEL', 'llama3.2')}")

    print()
    cal_status = "configurado" if config.is_calendar_configured() else "nao configurado"
    token_status = "presente" if config.GOOGLE_TOKEN_PATH.exists() else "ausente"
    print(f"Google Calendar: {cal_status} (token: {token_status})")

    print(f"Banco de dados:  {config.DB_PATH}")
    print(f"Config dir:      {config.RADTASK_DIR}")

    # Status do daemon
    result = subprocess.run(
        ["systemctl", "--user", "is-active", "radtaskd.service"],
        capture_output=True, text=True
    )
    daemon_status = result.stdout.strip() if result.returncode == 0 else "inativo/nao instalado"
    print(f"Daemon alertas:  {daemon_status}")
    print()


# ──────────────────────────────────────────────────────────────────────────────
# Ponto de entrada
# ──────────────────────────────────────────────────────────────────────────────

def run_config(install_daemon: bool = False, setup_calendar: bool = False) -> None:
    """Ponto de entrada do comando task --config."""

    if install_daemon:
        _install_daemon()
        return

    if setup_calendar:
        _setup_calendar()
        return

    # Modo interativo: mostra status e oferece configuração
    _show_status()

    print("O que deseja fazer?")
    print("  [1] Configurar chave de IA (Gemini/Ollama)")
    print("  [2] Configurar Google Calendar")
    print("  [3] Instalar daemon de alertas")
    print("  [4] Sair")
    print()

    try:
        choice = input("Escolha [1-4]: ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if choice == "1":
        current = _load_env()
        updated = _configure_ai(current)
        _save_env(updated)

    elif choice == "2":
        _setup_calendar()

    elif choice == "3":
        _install_daemon()

    elif choice == "4":
        return

    else:
        print("Opcao invalida.")
