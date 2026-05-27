"""Provedor Google Gemini para interpretação de tarefas.

Usa o pacote `google-genai` (substituto oficial do depreciado `google-generativeai`).
Documentação: https://googleapis.github.io/python-genai/
"""

from google import genai
from google.genai import types

from radtask import config


def call_gemini(prompt: str) -> str:
    """
    Envia o prompt para o Gemini e retorna o texto bruto da resposta JSON.
    Levanta RuntimeError em caso de falha.
    """
    if not config.GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY nao configurada. Execute: task --config"
        )

    client = genai.Client(api_key=config.GEMINI_API_KEY)

    response = client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,           # baixa temperatura = respostas consistentes
            response_mime_type="application/json",
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini retornou resposta vazia.")

    return response.text
