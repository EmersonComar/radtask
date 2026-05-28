"""
Comando: task --config [--install-daemon] [--setup-calendar]

Gerencia as configurações do RadTask:
  - Configura chave de API Gemini / Ollama
  - Instala o daemon de alertas via systemd user service
  - Inicializa o fluxo OAuth do Google Calendar
  - Gerencia criptografia da configuração (migração, rotação de chave, backup)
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


def _confirm(prompt: str, default: bool = False) -> bool:
    suffix = " [S/n]" if default else " [s/N]"
    try:
        resp = input(prompt + suffix + ": ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        return default
    if not resp:
        return default
    return resp in ("s", "sim", "y", "yes")


# ──────────────────────────────────────────────────────────────────────────────
# Carregamento / salvamento cifrado do .env
# ──────────────────────────────────────────────────────────────────────────────

def _get_key():
    """Obtém a chave AES-256 do Keyring (ou cria uma nova se não existir)."""
    from radtask.security import keyring_backend, vault

    if not keyring_backend.key_exists(config.RADTASK_DIR):
        key = vault.generate_key()
        backend = keyring_backend.store_key(key, config.RADTASK_DIR)
        print(f"  [Segurança] Nova chave AES-256 gerada e armazenada via {backend}.")
        return key

    return keyring_backend.load_key(config.RADTASK_DIR)


def _load_env() -> dict:
    """
    Lê a configuração atual e retorna dicionário de chave=valor.
    Prefere .env.enc; cai em .env (legado) se necessário.
    """
    from radtask.security import vault

    enc_path = config.get_env_enc_path()
    if enc_path.exists():
        key  = _get_key()
        text = vault.decrypt_file(enc_path, key).decode("utf-8")
        return vault.parse_env_text(text)

    # Legado
    env_path = config.get_env_path()
    if env_path.exists():
        from radtask.security.vault import parse_env_text
        return parse_env_text(env_path.read_text())

    return {}


def _save_env(values: dict) -> None:
    """Cifra e persiste o dicionário como .env.enc em ~/.radtask/."""
    from radtask.security import vault

    config.RADTASK_DIR.mkdir(parents=True, exist_ok=True)
    key  = _get_key()
    text = vault.build_env_text(values)
    vault.encrypt_file_from_bytes(
        config.get_env_enc_path(),
        text.encode("utf-8"),
        key,
    )
    print(f"  Configuracao salva (criptografada) em: {config.get_env_enc_path()}")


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

    creds_plain = config.GOOGLE_CREDENTIALS_PATH
    creds_enc   = config.GOOGLE_CREDENTIALS_ENC_PATH

    if not creds_plain.exists() and not creds_enc.exists():
        print(f"Arquivo nao encontrado em: {creds_plain}")
        creds_input = _ask(
            "Informe o caminho do credentials.json (ou Enter para pular)"
        )
        if creds_input:
            src = Path(creds_input).expanduser()
            if src.exists():
                config.RADTASK_DIR.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.copy(src, creds_plain)
                print(f"Copiado para: {creds_plain}")
                # Cifra imediatamente após a cópia
                _encrypt_calendar_files()
            else:
                print(f"Arquivo nao encontrado: {creds_input}")
                return
        else:
            return
    elif creds_plain.exists() and not creds_enc.exists():
        print("  credentials.json em texto puro detectado — cifrando...")
        _encrypt_calendar_files()

    print()
    print("Iniciando autenticacao OAuth2 (o browser sera aberto)...")
    try:
        from radtask.calendar_sync.google_calendar import get_service
        get_service()
        print("Google Calendar configurado com sucesso!")
        # Cifra o token.json gerado pelo OAuth
        if config.GOOGLE_TOKEN_PATH.exists():
            _encrypt_calendar_files()
    except Exception as exc:
        print(f"Erro durante autenticacao: {exc}")


def _encrypt_calendar_files() -> None:
    """Cifra credentials.json e token.json se existirem em texto puro."""
    from radtask.security import vault

    key = _get_key()
    for plain_path, enc_path in [
        (config.GOOGLE_CREDENTIALS_PATH, config.GOOGLE_CREDENTIALS_ENC_PATH),
        (config.GOOGLE_TOKEN_PATH,        config.GOOGLE_TOKEN_ENC_PATH),
    ]:
        if plain_path.exists():
            vault.encrypt_file(plain_path, key)
            print(f"  Cifrado: {plain_path.name} → {enc_path.name}")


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
    python_path  = sys.executable

    service_content = _SERVICE_TEMPLATE.format(python=python_path)
    service_path.write_text(service_content)
    print(f"Service file criado: {service_path}")

    cmds = [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "radtaskd.service"],
        ["systemctl", "--user", "start",  "radtaskd.service"],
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
# Gerenciamento de criptografia
# ──────────────────────────────────────────────────────────────────────────────

def _migrate_plaintext_env() -> None:
    """Migra .env em texto puro para .env.enc."""
    env_path = config.get_env_path()
    enc_path = config.get_env_enc_path()

    if enc_path.exists():
        print("  .env.enc ja existe — nada a migrar.")
        return

    if not env_path.exists():
        print("  Nenhum arquivo .env encontrado para migrar.")
        return

    print(f"\n  Migrando {env_path} → {enc_path} ...")
    from radtask.security import vault

    key  = _get_key()
    text = env_path.read_text()
    vault.encrypt_file_from_bytes(enc_path, text.encode("utf-8"), key)
    print(f"  Migrado com sucesso: {enc_path}")

    # Oferece apagar o arquivo legado
    if _confirm("\n  Deseja remover o arquivo .env em texto puro?", default=False):
        env_path.unlink()
        print(f"  Removido: {env_path}")
    else:
        print(f"  Mantido:  {env_path}  (recomenda-se remover manualmente)")

    # Também cifra arquivos do Google Calendar se existirem
    if config.GOOGLE_CREDENTIALS_PATH.exists() or config.GOOGLE_TOKEN_PATH.exists():
        print("\n  Cifrando arquivos do Google Calendar...")
        _encrypt_calendar_files()

        if _confirm("  Deseja remover credentials.json e token.json em texto puro?", default=False):
            for p in [config.GOOGLE_CREDENTIALS_PATH, config.GOOGLE_TOKEN_PATH]:
                if p.exists():
                    p.unlink()
                    print(f"  Removido: {p}")


def _rotate_key() -> None:
    """Rotaciona a chave AES-256: re-cifra todos os arquivos com nova chave."""
    from radtask.security import keyring_backend, vault

    print("\n  === Rotacao de Chave ===")

    if not keyring_backend.key_exists(config.RADTASK_DIR):
        print("  Nenhuma chave encontrada. Execute 'task --config' primeiro.")
        return

    if not _confirm("  Isso vai re-cifrar toda a configuracao. Continuar?", default=False):
        return

    # Carrega dados com a chave antiga
    old_key = keyring_backend.load_key(config.RADTASK_DIR)

    enc_path = config.get_env_enc_path()
    env_data = vault.decrypt_file(enc_path, old_key) if enc_path.exists() else None

    creds_data = (
        vault.decrypt_file(config.GOOGLE_CREDENTIALS_ENC_PATH, old_key)
        if config.GOOGLE_CREDENTIALS_ENC_PATH.exists() else None
    )
    token_data = (
        vault.decrypt_file(config.GOOGLE_TOKEN_ENC_PATH, old_key)
        if config.GOOGLE_TOKEN_ENC_PATH.exists() else None
    )

    # Gera nova chave e armazena
    keyring_backend.delete_key(config.RADTASK_DIR)
    new_key = vault.generate_key()
    backend = keyring_backend.store_key(new_key, config.RADTASK_DIR)
    print(f"  Nova chave armazenada via {backend}.")

    # Re-cifra os arquivos com a nova chave
    if env_data:
        vault.encrypt_file_from_bytes(enc_path, env_data, new_key)
        print(f"  Re-cifrado: {enc_path.name}")

    if creds_data:
        vault.encrypt_file_from_bytes(config.GOOGLE_CREDENTIALS_ENC_PATH, creds_data, new_key)
        print(f"  Re-cifrado: {config.GOOGLE_CREDENTIALS_ENC_PATH.name}")

    if token_data:
        vault.encrypt_file_from_bytes(config.GOOGLE_TOKEN_ENC_PATH, token_data, new_key)
        print(f"  Re-cifrado: {config.GOOGLE_TOKEN_ENC_PATH.name}")

    print("\n  Rotacao concluida com sucesso!")


def _export_key_backup() -> None:
    """Exporta a chave AES-256 em base64 para backup manual."""
    from radtask.security import keyring_backend

    print("\n  === Exportar Chave de Backup ===")
    print("  ATENÇÃO: Guarde esta chave em local seguro (ex: gerenciador de senhas).")
    print("  Com ela é possível decifrar toda a sua configuração RadTask.\n")

    if not _confirm("  Deseja visualizar a chave agora?", default=False):
        return

    import base64
    key = keyring_backend.load_key(config.RADTASK_DIR)
    print(f"\n  Chave (base64): {base64.b64encode(key).decode()}\n")
    print("  ⚠  Não compartilhe esta chave com ninguém.")


def _import_key_backup() -> None:
    """Importa uma chave exportada anteriormente para restaurar acesso."""
    import base64
    from radtask.security import keyring_backend

    print("\n  === Importar Chave de Backup ===")
    raw = _ask("  Cole a chave em base64")
    if not raw:
        return

    try:
        key = base64.b64decode(raw.strip())
        if len(key) != 32:
            print("  Erro: chave inválida (deve ter 32 bytes / 44 caracteres base64).")
            return
    except Exception as exc:
        print(f"  Erro ao decodificar chave: {exc}")
        return

    backend = keyring_backend.store_key(key, config.RADTASK_DIR)
    print(f"  Chave importada com sucesso via {backend}.")


def _manage_security() -> None:
    """Submenu de gerenciamento de segurança e criptografia."""
    from radtask.security import keyring_backend

    print()
    print("=== Gerenciar Criptografia ===")
    print()

    # Status
    enc_path = config.get_env_enc_path()
    env_path = config.get_env_path()

    print(f"  Config cifrada (.env.enc):  {'✓ presente' if enc_path.exists() else '✗ ausente'}")
    print(f"  Config legada  (.env):      {'⚠ presente (migrar!)' if env_path.exists() else '✓ ausente'}")
    print(f"  Creds Calendar cifrado:     {'✓ presente' if config.GOOGLE_CREDENTIALS_ENC_PATH.exists() else '✗ ausente'}")
    print(f"  Token Calendar cifrado:     {'✓ presente' if config.GOOGLE_TOKEN_ENC_PATH.exists() else '✗ ausente'}")
    print(f"  Backend ativo:              {keyring_backend.active_backend(config.RADTASK_DIR)}")
    print()

    print("  [1] Migrar .env para configuração criptografada")
    print("  [2] Rotacionar chave AES-256 (re-cifra tudo)")
    print("  [3] Exportar chave para backup")
    print("  [4] Importar chave de backup")
    print("  [5] Voltar")
    print()

    try:
        choice = input("  Escolha [1-5]: ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if choice == "1":
        _migrate_plaintext_env()
    elif choice == "2":
        _rotate_key()
    elif choice == "3":
        _export_key_backup()
    elif choice == "4":
        _import_key_backup()
    elif choice == "5":
        return
    else:
        print("  Opcao invalida.")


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
        key    = env.get("GEMINI_API_KEY", "")
        masked = f"{key[:8]}..." if len(key) > 8 else ("(nao configurada)" if not key else key)
        print(f"Gemini API Key:  {masked}")
        print(f"Gemini Model:    {env.get('GEMINI_MODEL', 'gemini-2.0-flash')}")
    elif ai_provider == "ollama":
        print(f"Ollama Host:     {env.get('OLLAMA_HOST', 'http://localhost:11434')}")
        print(f"Ollama Model:    {env.get('OLLAMA_MODEL', 'llama3.2')}")

    print()
    cal_status   = "configurado" if config.is_calendar_configured() else "nao configurado"
    token_status = "presente" if (
        config.GOOGLE_TOKEN_PATH.exists() or config.GOOGLE_TOKEN_ENC_PATH.exists()
    ) else "ausente"
    print(f"Google Calendar: {cal_status} (token: {token_status})")
    print(f"Banco de dados:  {config.DB_PATH}")
    print(f"Config dir:      {config.RADTASK_DIR}")

    # Segurança
    enc_ok = config.is_encrypted()
    legacy = config.get_env_path().exists()
    sec_status = "criptografada ✓" if enc_ok else ("⚠ TEXTO PURO — migre com opção [5]" if legacy else "não configurada")
    print(f"Segurança:       {sec_status}")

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

    # Aviso automático se ainda houver .env em texto puro
    if config.get_env_path().exists() and not config.is_encrypted():
        print("  ⚠  Arquivo .env em texto puro detectado.")
        print("     Recomenda-se migrar via opção [5] abaixo.\n")

    print("O que deseja fazer?")
    print("  [1] Configurar chave de IA (Gemini/Ollama)")
    print("  [2] Configurar Google Calendar")
    print("  [3] Instalar daemon de alertas")
    print("  [4] Sair")
    print("  [5] Gerenciar criptografia e segurança")
    print()

    try:
        choice = input("Escolha [1-5]: ").strip()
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

    elif choice == "5":
        _manage_security()

    else:
        print("Opcao invalida.")
