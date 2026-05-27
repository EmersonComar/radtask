"""
Interpretação semântica de tarefas via IA.

Recebe texto livre do usuário e retorna um dicionário estruturado
compatível com os modelos do banco de dados.
"""

import json
import re
from datetime import datetime


# ──────────────────────────────────────────────────────────────────────────────
# Prompt do sistema
# ──────────────────────────────────────────────────────────────────────────────

_WEEKDAY_PT = {
    0: "segunda-feira", 1: "terca-feira", 2: "quarta-feira",
    3: "quinta-feira",  4: "sexta-feira", 5: "sabado", 6: "domingo",
}


def _build_prompt(description: str, context_history: list[str]) -> str:
    """Monta o prompt completo enviado à IA."""
    now = datetime.now()
    date_str = now.strftime(f"%d/%m/%Y ({_WEEKDAY_PT[now.weekday()]}) as {now.strftime('%H:%M')})")

    system = f"""Voce e um assistente de gerenciamento de tarefas.

Data e hora atual: {date_str}

Analise o texto de tarefa abaixo e retorne APENAS um objeto JSON valido.
Nao inclua markdown, nao inclua explicacoes. So o JSON.

SCHEMA OBRIGATORIO (use null para campos nao mencionados):
{{
  "title": "string — titulo curto e objetivo em PT-BR (max 80 caracteres)",
  "description": "string — descricao completa melhorando o texto original",
  "priority": "string|null — uma de: low, medium, high, urgent (infira do contexto). Obrigatório considerar low caso não seja especificado",
  "category": "string|null — categoria em PT-BR (ex: infra, desenvolvimento, administracao, pessoal, reuniao, estudo, documentacao)",
  "tags": ["array de strings — palavras-chave relevantes em PT-BR"],
  "due_date": "string|null — prazo final no formato YYYY-MM-DD",
  "alert_minutes_before": "integer|null — minutos antes para alertar (ex: 'me avisa 5 min antes' = 5)",
  "estimated_hours": "float|null — total de horas: numero_de_sessoes x duracao_de_cada_sessao_em_horas",
  "schedules": [
    {{
      "weekdays": ["array de dias em ingles: monday, tuesday, wednesday, thursday, friday, saturday, sunday"] ou null,
      "start_time": "string|null — hora de inicio no formato HH:MM",
      "end_time": "string|null — hora de fim no formato HH:MM",
      "repeat_until": "string|null — data limite no formato YYYY-MM-DD",
      "specific_date": "string|null — data especifica no formato YYYY-MM-DD (para evento unico, nao recorrente)"
    }}
  ]
}}

REGRAS IMPORTANTES:
- Use null para campos que NAO foram mencionados. Nunca invente informacoes.
- schedules deve ser [] quando nenhum horario for mencionado.
- "dias uteis" ou "segunda a sexta" = ["monday","tuesday","wednesday","thursday","friday"]
- "todo dia" ou "todos os dias" = todos os 7 dias da semana
- Datas relativas (amanha, proxima semana, semana que vem) sao calculadas a partir da data atual acima.
- estimated_hours = (numero de dias agendados) x (horas por sessao). Calcule com base nos dados de hoje ate o prazo.
- Se houver horario mas nao houver dias da semana, deixe weekdays como null e use specific_date se for data especifica, ou deixe repeat_until como null se for open-ended.
- Retorne SOMENTE o JSON. Absolutamente nada mais."""

    parts = [system, f"\nTexto da tarefa: {description}"]

    for i, ctx in enumerate(context_history, start=1):
        parts.append(f"\nInformacao adicional {i}: {ctx}")

    return "\n".join(parts)


# ──────────────────────────────────────────────────────────────────────────────
# Extração de JSON da resposta da IA
# ──────────────────────────────────────────────────────────────────────────────

def _extract_json(raw: str) -> dict:
    """
    Extrai o JSON da resposta bruta da IA de forma robusta,
    lidando com possível texto extra ou code fences.
    """
    raw = raw.strip()

    # 1. Tenta extrair de bloco ```json ... ```
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if match:
        return json.loads(match.group(1))

    # 2. Resposta já é JSON direto
    if raw.startswith("{") and raw.endswith("}"):
        return json.loads(raw)

    # 3. Encontra o primeiro bloco { ... }
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        return json.loads(match.group(0))

    raise ValueError(
        f"Nao foi possivel extrair JSON da resposta da IA.\n"
        f"Resposta recebida:\n{raw[:500]}"
    )


# ──────────────────────────────────────────────────────────────────────────────
# Validação e normalização do JSON extraído
# ──────────────────────────────────────────────────────────────────────────────

def _normalize(data: dict) -> dict:
    """Garante que o JSON retornado pela IA tem a estrutura correta."""
    # Campos obrigatórios com defaults
    data.setdefault("title", "Tarefa sem titulo")
    data.setdefault("description", "")
    data.setdefault("priority", None)
    data.setdefault("category", None)
    data.setdefault("tags", [])
    data.setdefault("due_date", None)
    data.setdefault("alert_minutes_before", None)
    data.setdefault("estimated_hours", None)
    data.setdefault("schedules", [])

    # Garante que tags é lista de strings
    if not isinstance(data["tags"], list):
        data["tags"] = []

    # Garante que schedules é lista
    if not isinstance(data["schedules"], list):
        data["schedules"] = []

    # Normaliza cada schedule
    clean_schedules = []
    for s in data["schedules"]:
        if not isinstance(s, dict):
            continue
        clean = {
            "weekdays": s.get("weekdays") or None,
            "start_time": s.get("start_time") or None,
            "end_time": s.get("end_time") or None,
            "repeat_until": s.get("repeat_until") or None,
            "specific_date": s.get("specific_date") or None,
        }
        # Se weekdays é lista vazia, trata como None
        if isinstance(clean["weekdays"], list) and len(clean["weekdays"]) == 0:
            clean["weekdays"] = None
        clean_schedules.append(clean)

    data["schedules"] = clean_schedules
    return data


# ──────────────────────────────────────────────────────────────────────────────
# API pública
# ──────────────────────────────────────────────────────────────────────────────

def parse(description: str, context_history: list[str] | None = None) -> dict:
    """
    Interpreta a descrição de uma tarefa via IA e retorna um dicionário
    estruturado pronto para ser salvo no banco de dados.

    Args:
        description: Texto livre descrevendo a tarefa.
        context_history: Lista de contextos adicionais de re-análises anteriores.

    Returns:
        Dicionário com os campos: title, description, priority, category,
        tags, due_date, alert_minutes_before, estimated_hours, schedules.

    Raises:
        RuntimeError: Se a IA não estiver configurada ou retornar erro.
        ValueError: Se não for possível extrair JSON válido da resposta.
    """
    from radtask import config

    ctx = context_history or []
    prompt = _build_prompt(description, ctx)

    if config.AI_PROVIDER == "gemini":
        from radtask.ai.providers.gemini import call_gemini
        raw = call_gemini(prompt)
    elif config.AI_PROVIDER == "ollama":
        from radtask.ai.providers.ollama import call_ollama
        raw = call_ollama(prompt)
    else:
        raise RuntimeError(
            f"Provedor de IA desconhecido: '{config.AI_PROVIDER}'. "
            "Use: gemini ou ollama"
        )

    data = _extract_json(raw)
    return _normalize(data)
