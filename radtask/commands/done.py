"""
Comando: task --done <id>

Marca uma tarefa como concluída.
"""

import sys
from datetime import datetime

from radtask.db.models import Task
from radtask.db.session import get_session


def run_done(task_id: int) -> None:
    session = get_session()
    task: Task | None = session.get(Task, task_id)

    if task is None:
        print(f"Erro: tarefa #{task_id} nao encontrada.")
        sys.exit(1)

    if task.status == "done":
        print(f"Tarefa #{task_id} ja esta concluida.")
        return

    task.status = "done"
    task.updated_at = datetime.now()
    session.commit()

    print(f"Tarefa #{task_id} marcada como concluida: {task.title}")
