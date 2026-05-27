"""
Comando: task --list [--all] [--today]

Exibe tarefas em texto puro, compatível com pipes e scripts.
Com --today: exibe em formato de agenda diária com prioridade destacada.
"""

import json
import sys
from datetime import date

from radtask.db.models import Task, Schedule
from radtask.db.session import get_session


# ──────────────────────────────────────────────────────────────────────────────
# Helpers de data / agenda
# ──────────────────────────────────────────────────────────────────────────────

_WEEKDAYS_PT = [
    "segunda-feira", "terca-feira", "quarta-feira",
    "quinta-feira",  "sexta-feira", "sabado", "domingo",
]
_MONTHS_PT = [
    "", "janeiro", "fevereiro", "marco", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def _get_today_schedule(task: Task, today: date) -> Schedule | None:
    """
    Retorna o schedule ativo para hoje (specific_date OU recorrência semanal).
    Devolve None se a tarefa não tem agendamento para hoje.
    """
    today_weekday = today.strftime("%A").lower()

    for schedule in task.schedules:
        if schedule.specific_date == today:
            return schedule

        if schedule.weekdays:
            try:
                weekdays = json.loads(schedule.weekdays)
            except (ValueError, TypeError):
                weekdays = []

            if today_weekday in weekdays:
                if schedule.repeat_until and today > schedule.repeat_until:
                    continue
                return schedule

    return None


def _today_task_ids(session) -> set[int]:
    """Retorna IDs das tarefas agendadas para hoje (status ativos)."""
    today = date.today()
    tasks = (
        session.query(Task)
        .filter(Task.status.in_(["pending", "in_progress"]))
        .all()
    )
    return {t.id for t in tasks if _get_today_schedule(t, today) is not None}


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


# ──────────────────────────────────────────────────────────────────────────────
# Modo calendário diário (--today)
# ──────────────────────────────────────────────────────────────────────────────

# Marcadores de prioridade (ASCII, sem emoji para compatibilidade total)
_PRIORITY_CONFIG = {
    #            cor ANSI    marcador  label PT-BR
    "urgent": ("\033[91m",  "[!!!]",  "URGENTE"),
    "high":   ("\033[93m",  "[!! ]",  "ALTA   "),
    "medium": ("\033[96m",  "[ . ]",  "MEDIA  "),
    "low":    ("\033[2m",   "[   ]",  "BAIXA  "),
    None:     ("",          "[   ]",  "       "),
}

_RESET = "\033[0m"
_BOLD  = "\033[1m"
_DIM   = "\033[2m"
_GREEN = "\033[32m"


def _color_enabled() -> bool:
    """Habilita ANSI apenas quando conectado a um terminal real."""
    return sys.stdout.isatty()


def _c(ansi: str) -> str:
    """Retorna o código ANSI ou string vazia se cor desabilitada."""
    return ansi if _color_enabled() else ""


def _priority_marker(priority: str | None) -> tuple[str, str, str]:
    """Retorna (cor, marcador, label) para a prioridade dada."""
    color, marker, label = _PRIORITY_CONFIG.get(priority, _PRIORITY_CONFIG[None])
    return _c(color), marker, label


def _print_today_calendar(tasks: list[Task]) -> None:
    """Renderiza o calendário diário das tarefas de hoje."""
    today = date.today()
    weekday_name = _WEEKDAYS_PT[today.weekday()]
    month_name   = _MONTHS_PT[today.month]
    date_label   = f"{today.day} de {month_name} de {today.year}"

    SEP  = "=" * 64
    SEP2 = "-" * 64

    # Cabeçalho
    print()
    print(_c(_BOLD) + SEP + _c(_RESET))
    header = f"  AGENDA DE HOJE  |  {weekday_name}, {date_label}"
    print(_c(_BOLD) + header + _c(_RESET))
    print(_c(_BOLD) + SEP + _c(_RESET))

    # Classifica tarefas: com horário x sem horário
    scheduled:   list[tuple[str, str | None, Task]] = []  # (start, end, task)
    unscheduled: list[Task] = []

    for task in tasks:
        sched = _get_today_schedule(task, today)
        if sched and sched.start_time:
            scheduled.append((sched.start_time, sched.end_time, task))
        else:
            unscheduled.append(task)

    # Ordena por horário de início (HH:MM – comparação lexicográfica funciona)
    scheduled.sort(key=lambda x: x[0])

    # ── Bloco com horário ──────────────────────────────────────────────────
    if scheduled:
        print()
        for start, end, task in scheduled:
            color, marker, p_label = _priority_marker(task.priority)
            end_str   = end if end else "     "
            time_slot = f"{start} -> {end_str}"
            title     = _truncate(task.title, 36)

            # Tarefas concluídas ficam em dimmed/tachado
            if task.status == "done":
                line = (
                    f"  {_c(_DIM)}{time_slot}  {marker}  {p_label}  "
                    f"[CONCLUIDA]  {title}{_c(_RESET)}"
                )
            else:
                line = (
                    f"  {color}{time_slot}  {marker}  {p_label}{_c(_RESET)}"
                    f"  {title}"
                )

            # Indicador de alerta configurado
            if task.alert_minutes_before:
                line += _c(_DIM) + f"  (alerta -{task.alert_minutes_before}min)" + _c(_RESET)

            print(line)

    # ── Tarefas sem horário definido ──────────────────────────────────────
    if unscheduled:
        print()
        print(_c(_DIM) + "  Sem horario definido:" + _c(_RESET))
        for task in unscheduled:
            color, marker, p_label = _priority_marker(task.priority)
            title = _truncate(task.title, 42)
            print(
                f"    #{task.id:<3}  {color}{marker}  {p_label}{_c(_RESET)}  {title}"
            )

    # ── Rodapé ────────────────────────────────────────────────────────────
    print()
    print(SEP2)

    total = len(scheduled) + len(unscheduled)
    legend_parts = []
    if any(t.priority == "urgent" for _, _, t in scheduled) or \
       any(t.priority == "urgent" for t in unscheduled):
        legend_parts.append(_c("\033[91m") + "[!!!] urgente" + _c(_RESET))
    if any(t.priority == "high" for _, _, t in scheduled) or \
       any(t.priority == "high" for t in unscheduled):
        legend_parts.append(_c("\033[93m") + "[!! ] alta" + _c(_RESET))
    if any(t.priority == "medium" for _, _, t in scheduled) or \
       any(t.priority == "medium" for t in unscheduled):
        legend_parts.append(_c("\033[96m") + "[ . ] media" + _c(_RESET))
    if any(t.priority == "low" for _, _, t in scheduled) or \
       any(t.priority == "low" for t in unscheduled):
        legend_parts.append(_c(_DIM) + "[   ] baixa" + _c(_RESET))

    print(f"  Total: {total} tarefa(s) hoje" +
          (("  |  " + "  ".join(legend_parts)) if legend_parts else ""))
    print()


# ──────────────────────────────────────────────────────────────────────────────
# Lista padrão (tabela simples)
# ──────────────────────────────────────────────────────────────────────────────

def _print_table(tasks: list[Task]) -> None:
    """Exibe tarefas em tabela simples."""
    print()
    header = f"{'ID':<5} {'Titulo':<42} {'Status':<14} {'Prioridade':<10} {'Prazo':<12}"
    print(header)
    print("-" * len(header))

    for task in tasks:
        prazo  = task.due_date.strftime("%d/%m/%Y") if task.due_date else "-"
        titulo = _truncate(task.title, 42)
        print(
            f"{task.id:<5} {titulo:<42} {task.status_label:<14} "
            f"{task.priority_label:<10} {prazo:<12}"
        )

    print()
    print(f"Total: {len(tasks)} tarefa(s)")


# ──────────────────────────────────────────────────────────────────────────────
# Ponto de entrada
# ──────────────────────────────────────────────────────────────────────────────

def run_list(show_all: bool = False, today_only: bool = False) -> None:
    """
    Lista tarefas.

    Args:
        show_all:   Se True, inclui tarefas concluídas e canceladas.
        today_only: Se True, exibe em formato de agenda diária (--today).
    """
    session = get_session()

    query = session.query(Task).order_by(Task.id)

    if not show_all:
        query = query.filter(Task.status.in_(["pending", "in_progress"]))

    tasks = query.all()

    if today_only:
        today = date.today()
        tasks = [t for t in tasks if _get_today_schedule(t, today) is not None]

    if not tasks:
        if today_only:
            print("Nenhuma tarefa agendada para hoje.")
        elif show_all:
            print("Nenhuma tarefa cadastrada.")
        else:
            print("Nenhuma tarefa pendente.")
        return

    if today_only:
        _print_today_calendar(tasks)
    else:
        _print_table(tasks)
