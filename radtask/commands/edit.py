"""
Comando: task --edit <id>

Permite editar uma tarefa existente:
  - Campo a campo manualmente, OU
  - Re-análise via IA com contexto adicional

Após editar, re-sincroniza com Google Calendar se necessário.
"""

import json
import sys
from datetime import datetime, date

from radtask import config
from radtask.db.models import Task, Schedule, Tag
from radtask.db.session import get_session


def _parse_date(value: str | None):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None


def _input_or_keep(prompt: str, current) -> str | None:
    current_str = str(current) if current is not None else "(vazio)"
    try:
        raw = input(f"  {prompt} [{current_str}]: ").strip()
    except (KeyboardInterrupt, EOFError):
        print("\nOperacao cancelada.")
        sys.exit(0)
    if raw == "":
        return current
    if raw.lower() in ("-", "none", "nenhum", "nao", "null"):
        return None
    return raw


def _show_current(task: Task) -> None:
    """Exibe o estado atual da tarefa antes de editar."""
    print()
    print(f"Editando Tarefa #{task.id}: {task.title}")
    print("-" * 50)


def _edit_fields(task: Task) -> bool:
    """
    Edita os campos da tarefa campo a campo.
    Retorna True se houve alterações que precisam re-sincronizar o Calendar.
    """
    session = get_session()
    schedules_changed = False

    print()
    print("Editar campos (Enter para manter, '-' para limpar):")
    print()

    # Título
    new_title = _input_or_keep("Titulo", task.title)
    task.title = new_title or task.title

    # Descrição
    new_desc = _input_or_keep("Descricao", task.description)
    task.description = new_desc or task.description

    # Prioridade
    new_priority = _input_or_keep("Prioridade [low/medium/high/urgent]", task.priority)
    if new_priority in ("low", "medium", "high", "urgent", None):
        task.priority = new_priority
    elif new_priority is not None:
        print("    Prioridade invalida — mantendo.")

    # Categoria
    task.category = _input_or_keep("Categoria", task.category)

    # Tags
    current_tags = ", ".join(task.tag_names)
    new_tags_raw = _input_or_keep("Tags (separadas por virgula)", current_tags or None)
    if new_tags_raw is None:
        # Remove todas as tags
        for tag in list(task.tags):
            session.delete(tag)
    elif isinstance(new_tags_raw, str) and new_tags_raw != current_tags:
        # Atualiza tags
        for tag in list(task.tags):
            session.delete(tag)
        session.flush()
        for name in new_tags_raw.split(","):
            name = name.strip()
            if name:
                session.add(Tag(task_id=task.id, name=name))

    # Prazo
    new_due_raw = _input_or_keep("Prazo (YYYY-MM-DD)", task.due_date)
    task.due_date = _parse_date(str(new_due_raw)) if new_due_raw else None

    # Alerta
    new_alert_raw = _input_or_keep("Alerta (minutos antes)", task.alert_minutes_before)
    if new_alert_raw is None:
        task.alert_minutes_before = None
    elif new_alert_raw != task.alert_minutes_before:
        try:
            task.alert_minutes_before = int(new_alert_raw)
        except (ValueError, TypeError):
            print("    Valor invalido — mantendo.")

    # Horários (schedules)
    if task.schedules:
        print()
        print("Horarios atuais:")
        for s in task.schedules:
            print(f"  [{s.id}] {s.weekdays_display()} | {s.start_time or '-'} -> {s.end_time or '-'}")

        try:
            keep = input("  Manter horarios? [S/n]: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            keep = "s"

        if keep == "n":
            for s in list(task.schedules):
                session.delete(s)
            new_schedules = _input_new_schedule(task.id)
            for sch in new_schedules:
                session.add(sch)
            schedules_changed = True
    else:
        try:
            add = input("  Adicionar horario? [s/N]: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            add = "n"

        if add == "s":
            new_schedules = _input_new_schedule(task.id)
            for sch in new_schedules:
                session.add(sch)
            if new_schedules:
                schedules_changed = True

    task.updated_at = datetime.now()
    session.commit()

    return schedules_changed


def _input_new_schedule(task_id: int) -> list[Schedule]:
    """Coleta dados de um novo horário do usuário."""
    print()
    print("Novo horario (Enter para pular campo):")

    try:
        days_raw = input("  Dias da semana (ex: seg,ter ou 'uteis' ou 'todo dia'): ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        return []

    weekdays = _parse_weekdays(days_raw) if days_raw else None
    start = input("  Hora de inicio (HH:MM): ").strip() or None
    end   = input("  Hora de fim (HH:MM): ").strip() or None
    until = input("  Repetir ate (YYYY-MM-DD): ").strip() or None
    specific = input("  Data especifica (YYYY-MM-DD, vazio se recorrente): ").strip() or None

    s = Schedule(
        task_id=task_id,
        weekdays=json.dumps(weekdays) if weekdays else None,
        start_time=start,
        end_time=end,
        repeat_until=_parse_date(until),
        specific_date=_parse_date(specific),
    )
    return [s] if (start or specific) else []


def _parse_weekdays(raw: str) -> list[str] | None:
    _MAP = {
        "seg": "monday", "segunda": "monday",
        "ter": "tuesday", "terca": "tuesday",
        "qua": "wednesday", "quarta": "wednesday",
        "qui": "thursday", "quinta": "thursday",
        "sex": "friday", "sexta": "friday",
        "sab": "saturday", "sabado": "saturday",
        "dom": "sunday", "domingo": "sunday",
    }
    if "uteis" in raw or "úteis" in raw:
        return ["monday", "tuesday", "wednesday", "thursday", "friday"]
    if "todo" in raw or "todos" in raw:
        return ["monday", "tuesday", "wednesday", "thursday",
                "friday", "saturday", "sunday"]

    parts = [p.strip() for p in raw.replace(";", ",").split(",")]
    result = [_MAP[p] for p in parts if p in _MAP]
    return result or None


def _resync_calendar(task: Task) -> None:
    """Re-sincroniza o evento no Google Calendar."""
    if not config.is_calendar_configured():
        return
    try:
        from radtask.calendar_sync.google_calendar import (
            delete_task_events, sync_task_to_calendar
        )
        if task.gcal_event_id:
            delete_task_events(task)
        task.gcal_event_id = None
        session = get_session()
        db_task = session.get(Task, task.id)
        if db_task:
            db_task.gcal_event_id = None
            session.commit()
        task = session.get(Task, task.id)
        if task:
            sync_task_to_calendar(task)
    except Exception as exc:
        print(f"Aviso: erro ao re-sincronizar Google Agenda: {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# Ponto de entrada
# ──────────────────────────────────────────────────────────────────────────────

def run_edit(task_id: int) -> None:
    session = get_session()
    task: Task | None = session.get(Task, task_id)

    if task is None:
        print(f"Erro: tarefa #{task_id} nao encontrada.")
        sys.exit(1)

    _show_current(task)

    print("Como deseja editar?")
    print("  [m] Editar manualmente campo a campo")
    print("  [r] Re-analisar com IA (informando alteracoes)")
    print("  [c] Cancelar")
    print()

    try:
        choice = input("Escolha [m/r/c]: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print("\nOperacao cancelada.")
        sys.exit(0)

    if choice == "m":
        schedules_changed = _edit_fields(task)
        print(f"\nTarefa #{task_id} atualizada.")
        if schedules_changed:
            _resync_calendar(task)

    elif choice == "r":
        # Re-análise via IA
        from radtask.ai import parser as ai_parser
        from radtask.commands.new import _display_parsed, save_task, _edit_parsed

        if config.AI_PROVIDER == "gemini" and not config.is_gemini_configured():
            print("Erro: GEMINI_API_KEY nao configurada. Execute: task --config")
            sys.exit(1)

        try:
            extra = input("Descreva as alteracoes desejadas: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nOperacao cancelada.")
            sys.exit(0)

        print("Re-analisando com IA...")
        try:
            # Passa a descrição original + contexto de edição
            parsed = ai_parser.parse(task.description, [extra])
        except Exception as exc:
            print(f"Erro ao re-analisar: {exc}")
            sys.exit(1)

        while True:
            _display_parsed(parsed)
            print()
            print("  [a] Aprovar alteracoes")
            print("  [e] Editar manualmente")
            print("  [c] Cancelar")
            print()
            try:
                sub = input("Escolha [a/e/c]: ").strip().lower()
            except (KeyboardInterrupt, EOFError):
                print("\nOperacao cancelada.")
                sys.exit(0)

            if sub == "a":
                # Apaga a tarefa antiga e cria nova com mesmo contexto
                old_gcal = task.gcal_event_id
                if old_gcal and config.is_calendar_configured():
                    try:
                        from radtask.calendar_sync.google_calendar import delete_task_events
                        delete_task_events(task)
                    except Exception:
                        pass

                session.delete(task)
                session.commit()

                new_task = save_task(parsed)
                print(f"\nTarefa #{task_id} substituida pela #{new_task.id}.")
                if new_task.schedules:
                    _resync_calendar(new_task)
                return

            elif sub == "e":
                parsed = _edit_parsed(parsed)

            elif sub == "c":
                print("Edicao cancelada.")
                return

    elif choice == "c":
        print("Edicao cancelada.")
