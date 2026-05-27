"""
Comando: task --new "descrição"

Fluxo:
  1. Envia a descrição para a IA (Gemini/Ollama)
  2. Exibe o resultado ao usuário
  3. Aguarda escolha: [a] Aprovar | [r] Re-analisar | [e] Editar | [d] Descartar
  4. Se aprovado: salva no banco e sincroniza com Google Calendar
"""

import json
import sys
from datetime import date, datetime

from radtask import config
from radtask.ai import parser as ai_parser
from radtask.db.models import Task, Schedule, Tag
from radtask.db.session import get_session


# ──────────────────────────────────────────────────────────────────────────────
# Formatação / display
# ──────────────────────────────────────────────────────────────────────────────

_PRIORITY_LABELS = {
    "low": "baixa",
    "medium": "media",
    "high": "alta",
    "urgent": "urgente",
}

_WEEKDAY_ABBR = {
    "monday": "Seg", "tuesday": "Ter", "wednesday": "Qua",
    "thursday": "Qui", "friday": "Sex", "saturday": "Sab", "sunday": "Dom",
}


def _fmt(value, suffix: str = "") -> str:
    """Formata um valor para exibição."""
    if value is None or value == [] or value == "":
        return "(nao informado)"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return f"{value}{suffix}"


def _fmt_weekdays(days: list[str] | None) -> str:
    if not days:
        return "(nao informado)"
    return "/".join(_WEEKDAY_ABBR.get(d, d) for d in days)


def _display_parsed(parsed: dict) -> None:
    """Exibe o resultado da análise da IA de forma legível."""
    sep = "-" * 60
    print()
    print(sep)
    print("  ANALISE DA IA")
    print(sep)

    print(f"Titulo:      {_fmt(parsed.get('title'))}")
    print(f"Prioridade:  {_PRIORITY_LABELS.get(parsed.get('priority'), _fmt(parsed.get('priority')))}")
    print(f"Categoria:   {_fmt(parsed.get('category'))}")
    print(f"Tags:        {_fmt(parsed.get('tags'))}")
    print(f"Prazo:       {_fmt(parsed.get('due_date'))}")
    print(f"Horas est.:  {_fmt(parsed.get('estimated_hours'), 'h')}")

    alert = parsed.get("alert_minutes_before")
    print(f"Alerta:      {_fmt(alert, ' min antes') if alert else '(nao informado)'}")

    schedules = parsed.get("schedules", [])
    if schedules:
        print("Horarios:")
        for s in schedules:
            days_str = _fmt_weekdays(s.get("weekdays"))
            start = s.get("start_time") or "-"
            end = s.get("end_time") or "-"
            until = s.get("repeat_until")
            specific = s.get("specific_date")
            date_info = f"ate {until}" if until else (f"em {specific}" if specific else "sem prazo definido")
            print(f"  {days_str} | {start} -> {end} | {date_info}")
    else:
        print("Horarios:    (nao informado)")

    # Indica campos faltantes
    missing = []
    if not parsed.get("due_date"):
        missing.append("prazo final")
    if not schedules:
        missing.append("horario de trabalho")
    if not parsed.get("priority"):
        missing.append("prioridade")

    if missing:
        print()
        print(f"Campos nao informados: {', '.join(missing)}")
        print("(Voce pode aprovar mesmo assim ou editar/re-analisar)")

    print(sep)


# ──────────────────────────────────────────────────────────────────────────────
# Edição manual campo a campo
# ──────────────────────────────────────────────────────────────────────────────

def _input_or_keep(prompt: str, current) -> str | None:
    """Exibe o valor atual e aguarda novo valor; Enter mantém o atual."""
    current_str = str(current) if current is not None else "(vazio)"
    raw = input(f"{prompt} [{current_str}]: ").strip()
    if raw == "":
        return current
    if raw.lower() in ("-", "none", "nenhum", "nao"):
        return None
    return raw


def _edit_parsed(parsed: dict) -> dict:
    """Interação campo a campo para edição manual."""
    print()
    print("Editar tarefa (Enter para manter o valor atual, '-' para limpar):")
    print()

    result = dict(parsed)

    result["title"] = _input_or_keep("Titulo", parsed.get("title"))

    priority_raw = _input_or_keep(
        "Prioridade [low/medium/high/urgent]", parsed.get("priority")
    )
    if priority_raw in ("low", "medium", "high", "urgent", None):
        result["priority"] = priority_raw
    else:
        print("  Prioridade invalida — mantendo valor anterior.")

    result["category"] = _input_or_keep("Categoria", parsed.get("category"))

    tags_raw = _input_or_keep(
        "Tags (separadas por virgula)", ", ".join(parsed.get("tags") or [])
    )
    if tags_raw is None:
        result["tags"] = []
    elif isinstance(tags_raw, str):
        result["tags"] = [t.strip() for t in tags_raw.split(",") if t.strip()]
    else:
        result["tags"] = tags_raw

    result["due_date"] = _input_or_keep("Prazo (YYYY-MM-DD)", parsed.get("due_date"))

    alert_raw = _input_or_keep(
        "Alerta (minutos antes)", parsed.get("alert_minutes_before")
    )
    if alert_raw is None:
        result["alert_minutes_before"] = None
    else:
        try:
            result["alert_minutes_before"] = int(alert_raw)
        except (ValueError, TypeError):
            print("  Valor invalido — mantendo anterior.")

    # Edição de horários
    schedules = parsed.get("schedules", [])
    if schedules:
        keep = input("\nManter horarios atuais? [S/n]: ").strip().lower()
        if keep == "n":
            result["schedules"] = _input_schedules()
    else:
        add = input("\nDeseja adicionar horario? [s/N]: ").strip().lower()
        if add == "s":
            result["schedules"] = _input_schedules()

    return result


def _input_schedules() -> list[dict]:
    """Solicita dados de um ou mais horários ao usuário."""
    schedules = []
    print()
    print("Informe os dados do horario (Enter para pular campo):")

    days_raw = input("Dias da semana (ex: seg,ter,qua ou 'uteis' ou 'todo dia'): ").strip().lower()
    weekdays = _parse_weekdays_input(days_raw) if days_raw else None

    start = input("Hora de inicio (HH:MM): ").strip() or None
    end   = input("Hora de fim   (HH:MM): ").strip() or None
    until = input("Repetir ate (YYYY-MM-DD): ").strip() or None
    specific = input("Data especifica (YYYY-MM-DD, deixe vazio se recorrente): ").strip() or None

    schedules.append({
        "weekdays": weekdays,
        "start_time": start,
        "end_time": end,
        "repeat_until": until,
        "specific_date": specific,
    })
    return schedules


def _parse_weekdays_input(raw: str) -> list[str] | None:
    """Converte entrada do usuário em lista de weekdays em inglês."""
    _MAP = {
        "seg": "monday", "segunda": "monday",
        "ter": "tuesday", "terca": "tuesday", "terça": "tuesday",
        "qua": "wednesday", "quarta": "wednesday",
        "qui": "thursday", "quinta": "thursday",
        "sex": "friday", "sexta": "friday",
        "sab": "saturday", "sabado": "saturday", "sábado": "saturday",
        "dom": "sunday", "domingo": "sunday",
    }
    if "uteis" in raw or "úteis" in raw:
        return ["monday", "tuesday", "wednesday", "thursday", "friday"]
    if "todo" in raw or "todos" in raw:
        return ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

    parts = [p.strip() for p in raw.replace(";", ",").split(",")]
    result = [_MAP[p] for p in parts if p in _MAP]
    return result if result else None


# ──────────────────────────────────────────────────────────────────────────────
# Persistência (salvar no banco)
# ──────────────────────────────────────────────────────────────────────────────

def _parse_date(value: str | None):
    """Converte string YYYY-MM-DD para objeto date, ou None."""
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def save_task(parsed: dict) -> Task:
    """
    Salva a tarefa parseada no banco de dados SQLite.
    Retorna o objeto Task com o ID atribuído e os relacionamentos populados.
    """
    session = get_session()

    task = Task(
        title=parsed.get("title") or "Sem titulo",
        description=parsed.get("description") or "",
        status="pending",
        priority=parsed.get("priority"),
        category=parsed.get("category"),
        due_date=_parse_date(parsed.get("due_date")),
        estimated_hours=parsed.get("estimated_hours"),
        alert_minutes_before=parsed.get("alert_minutes_before"),
    )
    session.add(task)
    session.flush()  # Atribui o ID sem fechar a transação

    # Usa .append() para popular as listas in-memory do objeto task.
    # Isto evita DetachedInstanceError: os relacionamentos ficam na memória
    # e com expire_on_commit=False persistem após o commit.
    for s in parsed.get("schedules", []):
        weekdays = s.get("weekdays")
        schedule = Schedule(
            weekdays=json.dumps(weekdays) if weekdays else None,
            start_time=s.get("start_time"),
            end_time=s.get("end_time"),
            repeat_until=_parse_date(s.get("repeat_until")),
            specific_date=_parse_date(s.get("specific_date")),
        )
        task.schedules.append(schedule)

    for tag_name in parsed.get("tags", []):
        if tag_name:
            task.tags.append(Tag(name=tag_name.strip()))

    session.commit()
    # Com expire_on_commit=False + scoped_session, task.schedules e
    # task.tags estão acessíveis sem precisar recarregar do banco.
    return task


# ──────────────────────────────────────────────────────────────────────────────
# Sincronização com Google Calendar
# ──────────────────────────────────────────────────────────────────────────────

def _try_sync_calendar(task: Task) -> None:
    """Tenta sincronizar com Google Calendar (falha silenciosamente se não configurado)."""
    if not config.is_calendar_configured():
        return

    try:
        from radtask.calendar_sync.google_calendar import sync_task_to_calendar
        sync_task_to_calendar(task)
    except Exception as exc:
        print(f"Aviso: nao foi possivel sincronizar com Google Agenda: {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# Ponto de entrada do comando
# ──────────────────────────────────────────────────────────────────────────────

def run_new(description: str) -> None:
    """
    Executa o fluxo completo de criação de tarefa via IA com aprovação interativa.
    """
    # Valida configuração da IA
    if config.AI_PROVIDER == "gemini" and not config.is_gemini_configured():
        print("Erro: GEMINI_API_KEY nao configurada.")
        print("Execute 'task --config' para configurar.")
        sys.exit(1)

    print("Analisando com IA...")

    context_history: list[str] = []

    try:
        parsed = ai_parser.parse(description, context_history)
    except Exception as exc:
        print(f"Erro ao analisar com IA: {exc}")
        sys.exit(1)

    while True:
        _display_parsed(parsed)
        print()
        print("Opcoes:")
        print("  [a] Aprovar e salvar")
        print("  [r] Re-analisar com mais informacoes")
        print("  [e] Editar manualmente")
        print("  [d] Descartar")
        print()

        try:
            choice = input("Escolha [a/r/e/d]: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print("\nOperacao cancelada.")
            sys.exit(0)

        if choice == "a":
            task = save_task(parsed)
            print(f"\nTarefa #{task.id} criada com sucesso!")
            if task.schedules:
                _try_sync_calendar(task)
            return

        elif choice == "r":
            try:
                extra = input("Informe contexto adicional ou correcoes: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nOperacao cancelada.")
                sys.exit(0)

            if extra:
                context_history.append(extra)

            print("Re-analisando...")
            try:
                parsed = ai_parser.parse(description, context_history)
            except Exception as exc:
                print(f"Erro ao re-analisar: {exc}")

        elif choice == "e":
            parsed = _edit_parsed(parsed)

        elif choice == "d":
            print("Tarefa descartada.")
            return

        else:
            print("Opcao invalida. Digite a, r, e ou d.")
