"""
Comando: task --show <id>

Exibe todos os detalhes de uma tarefa específica.
"""

import sys

from radtask.db.models import Task
from radtask.db.session import get_session


def run_show(task_id: int) -> None:
    session = get_session()
    task: Task | None = session.get(Task, task_id)

    if task is None:
        print(f"Erro: tarefa #{task_id} nao encontrada.")
        sys.exit(1)

    sep = "=" * 60
    print()
    print(sep)
    print(f"  Tarefa #{task.id}")
    print(sep)

    print(f"Titulo:      {task.title}")
    print(f"Descricao:   {task.description}")
    print(f"Status:      {task.status_label}")
    print(f"Prioridade:  {task.priority_label}")
    print(f"Categoria:   {task.category or '-'}")

    tags = ", ".join(task.tag_names) if task.tag_names else "-"
    print(f"Tags:        {tags}")

    prazo = task.due_date.strftime("%d/%m/%Y") if task.due_date else "-"
    print(f"Prazo:       {prazo}")

    horas = f"{task.estimated_hours}h" if task.estimated_hours else "-"
    print(f"Horas est.:  {horas}")

    alerta = f"{task.alert_minutes_before} min antes" if task.alert_minutes_before else "-"
    print(f"Alerta:      {alerta}")

    criada = task.created_at.strftime("%d/%m/%Y %H:%M")
    print(f"Criada em:   {criada}")

    if task.schedules:
        print("Horarios:")
        for s in task.schedules:
            days_str = s.weekdays_display()
            start = s.start_time or "-"
            end = s.end_time or "-"

            if s.repeat_until:
                date_info = f"ate {s.repeat_until.strftime('%d/%m/%Y')}"
            elif s.specific_date:
                date_info = f"em {s.specific_date.strftime('%d/%m/%Y')}"
            else:
                date_info = "sem prazo definido"

            print(f"  [{s.id}] {days_str} | {start} -> {end} | {date_info}")
    else:
        print("Horarios:    -")

    gcal = task.gcal_event_id or "-"
    print(f"Google Agenda: {gcal if task.gcal_event_id else 'nao sincronizado'}")

    print(sep)
