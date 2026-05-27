"""
Comando: task --delete <id>

Remove uma tarefa do banco e cancela o evento no Google Calendar (se houver).
"""

import sys

from radtask.db.models import Task
from radtask.db.session import get_session
from radtask import config


def run_delete(task_id: int) -> None:
    session = get_session()
    task: Task | None = session.get(Task, task_id)

    if task is None:
        print(f"Erro: tarefa #{task_id} nao encontrada.")
        sys.exit(1)

    # Confirmação
    try:
        confirm = input(
            f"Deseja remover a tarefa #{task_id} '{task.title}'? [s/N]: "
        ).strip().lower()
    except (KeyboardInterrupt, EOFError):
        print("\nOperacao cancelada.")
        sys.exit(0)

    if confirm != "s":
        print("Operacao cancelada.")
        return

    # Remove evento(s) do Google Calendar
    if task.gcal_event_id and config.is_calendar_configured():
        _delete_gcal_events(task)

    session.delete(task)
    session.commit()
    print(f"Tarefa #{task_id} removida.")


def _delete_gcal_events(task: Task) -> None:
    """Remove os eventos do Google Calendar associados à tarefa."""
    try:
        from radtask.calendar_sync.google_calendar import delete_task_events
        delete_task_events(task)
    except Exception as exc:
        print(f"Aviso: nao foi possivel remover evento do Google Agenda: {exc}")
