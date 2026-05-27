"""Provedor Ollama para interpretação de tarefas (suporte futuro)."""

import json
import urllib.request
import urllib.error

from radtask import config


def call_ollama(prompt: str) -> str:
    """
    Envia o prompt para o Ollama e retorna o texto bruto da resposta.
    Levanta RuntimeError em caso de falha.
    """
    url = f"{config.OLLAMA_HOST.rstrip('/')}/api/generate"

    payload = json.dumps({
        "model": config.OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return body.get("response", "")
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Nao foi possivel conectar ao Ollama em {config.OLLAMA_HOST}: {exc}"
        ) from exc
