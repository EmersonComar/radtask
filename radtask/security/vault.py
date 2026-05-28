"""
Operações de criptografia — AES-256-GCM.

Formato do arquivo criptografado:
  [nonce: 12 bytes][ciphertext + tag GCM: N + 16 bytes]

AES-256-GCM garante confidencialidade E integridade autenticada:
qualquer adulteração no arquivo é detectada na decriptação.
"""

import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


# ──────────────────────────────────────────────────────────────────────────────
# Primitivas
# ──────────────────────────────────────────────────────────────────────────────

def generate_key() -> bytes:
    """Gera uma chave AES-256 aleatória (32 bytes)."""
    return os.urandom(32)


def encrypt_data(plaintext: bytes, key: bytes) -> bytes:
    """
    Cifra `plaintext` com AES-256-GCM usando a `key` fornecida.

    Retorna: nonce (12 B) + ciphertext+tag (N+16 B)
    """
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)  # tag embutida no ct
    return nonce + ciphertext


def decrypt_data(data: bytes, key: bytes) -> bytes:
    """
    Decifra dados produzidos por `encrypt_data`.

    Lança `cryptography.exceptions.InvalidTag` se os dados foram adulterados
    ou se a chave estiver errada.
    """
    nonce = data[:12]
    ciphertext = data[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, None)


# ──────────────────────────────────────────────────────────────────────────────
# Operações em arquivo
# ──────────────────────────────────────────────────────────────────────────────

def encrypted_path(src: Path) -> Path:
    """Retorna o caminho do arquivo criptografado correspondente (.enc)."""
    return src.with_suffix(src.suffix + ".enc")


def encrypt_file(src: Path, key: bytes) -> Path:
    """
    Lê `src`, cifra seu conteúdo e grava em `src.enc`.
    Define permissões 0o600 no arquivo de saída.
    Retorna o caminho do arquivo cifrado.
    """
    plaintext = src.read_bytes()
    enc = encrypt_data(plaintext, key)
    enc_path = encrypted_path(src)
    enc_path.write_bytes(enc)
    enc_path.chmod(0o600)
    return enc_path


def decrypt_file(enc_path: Path, key: bytes) -> bytes:
    """
    Lê o arquivo cifrado `enc_path` e retorna o conteúdo decifrado em memória.
    Nunca escreve o conteúdo decifrado em disco.
    """
    return decrypt_data(enc_path.read_bytes(), key)


def encrypt_file_from_bytes(dest: Path, plaintext: bytes, key: bytes) -> None:
    """
    Cifra `plaintext` com `key` e grava diretamente em `dest`.
    Útil para cifrar dados em memória sem criar arquivo temporário.
    Define permissões 0o600 no arquivo de saída.
    """
    enc = encrypt_data(plaintext, key)
    dest.write_bytes(enc)
    dest.chmod(0o600)


# ──────────────────────────────────────────────────────────────────────────────
# Utilitários de env
# ──────────────────────────────────────────────────────────────────────────────

def parse_env_text(text: str) -> dict[str, str]:
    """Analisa texto no formato KEY=VALUE e retorna dicionário."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            result[k.strip()] = v.strip()
    return result


def build_env_text(values: dict[str, str]) -> str:
    """Serializa dicionário como texto KEY=VALUE."""
    lines = [f"{k}={v}" for k, v in values.items()]
    return "\n".join(lines) + "\n"
