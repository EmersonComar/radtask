"""
Backend de gerenciamento de chaves — GNOME Keyring (Secret Service) com
fallback PBKDF2 para ambientes headless/sem sessão gráfica.

Hierarquia de tentativas ao carregar a chave:
  1. GNOME Keyring via D-Bus Secret Service
  2. Fallback: derivação de chave via PBKDF2-HMAC-SHA256 + senha (stdin)

O salt do PBKDF2 é armazenado em ~/.radtask/.salt (não é segredo,
apenas garante unicidade da derivação por instalação).
"""

import base64
import getpass
import os
from pathlib import Path

# Importações opcionais — não disponíveis em todos os ambientes
try:
    import keyring
    import keyring.errors
    from keyring.backends import SecretService as _SS  # noqa: F401

    _KEYRING_IMPORTABLE = True
except ImportError:
    _KEYRING_IMPORTABLE = False

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# ──────────────────────────────────────────────────────────────────────────────
# Constantes
# ──────────────────────────────────────────────────────────────────────────────

SERVICE_NAME = "radtask"
KEY_ACCOUNT  = "enc-key"

# Recomendação OWASP 2023 para PBKDF2-SHA256
_PBKDF2_ITERATIONS = 480_000


# ──────────────────────────────────────────────────────────────────────────────
# Detecção de disponibilidade do Keyring
# ──────────────────────────────────────────────────────────────────────────────

def _keyring_available() -> bool:
    """
    Verifica se o Keyring do sistema está acessível.
    Retorna False se a biblioteca não estiver instalada ou se o backend
    for o stub "FailKeyring" (sem GUI ativa).
    """
    if not _KEYRING_IMPORTABLE:
        return False
    try:
        kr = keyring.get_keyring()
        # FailKeyring é usado quando nenhum backend real está disponível
        return "fail" not in type(kr).__name__.lower()
    except Exception:
        return False


# ──────────────────────────────────────────────────────────────────────────────
# PBKDF2 fallback
# ──────────────────────────────────────────────────────────────────────────────

def _salt_path(radtask_dir: Path) -> Path:
    return radtask_dir / ".salt"


def _get_or_create_salt(radtask_dir: Path) -> bytes:
    """Carrega o salt persistido ou gera um novo (32 bytes, base64)."""
    p = _salt_path(radtask_dir)
    if p.exists():
        return base64.b64decode(p.read_bytes().strip())
    salt = os.urandom(32)
    radtask_dir.mkdir(parents=True, exist_ok=True)
    p.write_bytes(base64.b64encode(salt))
    p.chmod(0o600)
    return salt


def _derive_key_from_password(radtask_dir: Path) -> bytes:
    """
    Fallback headless: solicita senha via stdin e deriva a chave AES-256
    com PBKDF2-HMAC-SHA256 + salt persistido.

    O mesmo password+salt sempre produz a mesma chave, garantindo
    que arquivos cifrados possam ser decifrados em sessões futuras.
    """
    print("\n[RadTask] Keyring do sistema não está disponível nesta sessão.")
    print("          Usando modo de senha para proteger a configuração.")
    password = getpass.getpass("  Senha de desbloqueio RadTask: ")
    if not password:
        raise ValueError("Senha não pode ser vazia.")

    salt = _get_or_create_salt(radtask_dir)
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    return kdf.derive(password.encode("utf-8"))


# ──────────────────────────────────────────────────────────────────────────────
# API pública
# ──────────────────────────────────────────────────────────────────────────────

def store_key(key: bytes, radtask_dir: Path) -> str:
    """
    Armazena a chave AES-256 no Keyring do sistema (modo preferencial)
    ou garante que o salt existe para o fallback PBKDF2.

    Retorna: "keyring" | "pbkdf2" — indica qual backend foi usado.
    """
    if _keyring_available():
        keyring.set_password(SERVICE_NAME, KEY_ACCOUNT, base64.b64encode(key).decode())
        return "keyring"
    else:
        # No modo PBKDF2 não há chave a armazenar; apenas garantimos o salt.
        _get_or_create_salt(radtask_dir)
        return "pbkdf2"


def load_key(radtask_dir: Path) -> bytes:
    """
    Carrega a chave AES-256.

    Tenta o Keyring primeiro; se indisponível, usa o fallback PBKDF2
    (solicita senha ao usuário via stdin).

    Lança RuntimeError se não for possível obter a chave por nenhum meio.
    """
    if _keyring_available():
        try:
            val = keyring.get_password(SERVICE_NAME, KEY_ACCOUNT)
            if val:
                return base64.b64decode(val)
        except keyring.errors.KeyringError as exc:
            print(f"[RadTask] Aviso: falha ao acessar Keyring: {exc}")

    # Fallback: PBKDF2
    return _derive_key_from_password(radtask_dir)


def key_exists(radtask_dir: Path) -> bool:
    """
    Verifica se a chave já foi criada (Keyring ou salt PBKDF2 persistido).
    """
    if _keyring_available():
        try:
            return keyring.get_password(SERVICE_NAME, KEY_ACCOUNT) is not None
        except Exception:
            pass
    return _salt_path(radtask_dir).exists()


def delete_key(radtask_dir: Path) -> None:
    """
    Remove a chave do Keyring (rotação / desinstalação).
    No modo PBKDF2, remove o arquivo salt.
    """
    if _keyring_available():
        try:
            keyring.delete_password(SERVICE_NAME, KEY_ACCOUNT)
        except keyring.errors.PasswordDeleteError:
            pass  # Já não existia

    salt = _salt_path(radtask_dir)
    if salt.exists():
        salt.unlink()


def active_backend(radtask_dir: Path) -> str:
    """Retorna uma descrição legível do backend ativo."""
    if _keyring_available():
        try:
            kr = keyring.get_keyring()
            return f"GNOME Keyring / Secret Service ({type(kr).__name__})"
        except Exception:
            pass
    if _salt_path(radtask_dir).exists():
        return "PBKDF2 (modo senha — fallback headless)"
    return "Não inicializado"
