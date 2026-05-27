"""
Daemon de alertas do RadTask (radtaskd).

Executa em background (via systemd user service) e verifica a cada 60 segundos
se alguma tarefa agendada está prestes a iniciar, disparando notify-send.

Execução direta (para teste):
    python -m radtask.alerts.daemon
"""

import json
import logging
import os
import subprocess
import time
from datetime import date, datetime, timedelta

# Configuração de log — vai para syslog/journald quando rodando via systemd
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [radtaskd] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Notificação via notify-send
# ──────────────────────────────────────────────────────────────────────────────

def _get_dbus_env() -> dict:
    """
    Retorna variáveis de ambiente necessárias para o notify-send funcionar
    quando executado a partir de um serviço systemd sem sessão gráfica direta.
    """
    uid = os.getuid()
    env = os.environ.copy()
    # Garante que o bus de sessão do Dbus está acessível
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    env.setdefault("DISPLAY", ":0")
    return env


def send_notification(title: str, body: str, urgency: str = "normal") -> None:
    """Envia notificação desktop via notify-send."""
    try:
        subprocess.run(
            ["notify-send", "-u", urgency, "-t", "15000", "--", title, body],
            env=_get_dbus_env(),
            timeout=5,
            check=False,
        )
        log.info("Notificacao enviada: %s", title)
    except FileNotFoundError:
        log.warning("notify-send nao encontrado. Instale: sudo apt install libnotify-bin")
    except Exception as exc:
        log.error("Erro ao enviar notificacao: %s", exc)


# ──────────────────────────────────────────────────────────────────────────────
# Verificação de agendamentos
# ──────────────────────────────────────────────────────────────────────────────

def _check_and_alert() -> None:
    """
    Verifica tarefas ativas e dispara notificações quando o horário do alerta
    (start_time - alert_minutes_before) coincide com o minuto atual.
    """
    from radtask.db.models import Task
    from radtask.db.session import get_session

    now = datetime.now()
    today = date.today()
    today_weekday = now.strftime("%A").lower()  # 'monday', etc.

    session = get_session()

    try:
        tasks = (
            session.query(Task)
            .filter(Task.status.in_(["pending", "in_progress"]))
            .filter(Task.alert_minutes_before.isnot(None))
            .all()
        )

        for task in tasks:
            for schedule in task.schedules:
                if not schedule.start_time:
                    continue

                # Verifica se hoje é um dia agendado
                is_today = _is_scheduled_today(schedule, today, today_weekday)
                if not is_today:
                    continue

                # Calcula o momento do alerta
                start_h, start_m = map(int, schedule.start_time.split(":"))
                task_start = now.replace(
                    hour=start_h, minute=start_m, second=0, microsecond=0
                )
                alert_time = task_start - timedelta(minutes=task.alert_minutes_before)

                # Compara com o minuto atual (sem segundos)
                now_floor = now.replace(second=0, microsecond=0)
                if now_floor == alert_time:
                    end_str = schedule.end_time or "?"
                    body = (
                        f"{task.title}\n"
                        f"{schedule.start_time} -> {end_str}"
                    )
                    title = f"RadTask — Iniciando em {task.alert_minutes_before} min"
                    send_notification(title, body)

    except Exception as exc:
        log.error("Erro ao verificar agendamentos: %s", exc)
    finally:
        session.close()


def _is_scheduled_today(schedule, today: date, today_weekday: str) -> bool:
    """Verifica se o schedule está ativo para o dia de hoje."""
    # Evento em data específica
    if schedule.specific_date:
        return schedule.specific_date == today

    # Recorrência semanal
    if schedule.weekdays:
        try:
            weekdays = json.loads(schedule.weekdays)
        except (ValueError, TypeError):
            weekdays = []

        if today_weekday not in weekdays:
            return False

        # Verifica se ainda está dentro do prazo
        if schedule.repeat_until and today > schedule.repeat_until:
            return False

        return True

    return False


# ──────────────────────────────────────────────────────────────────────────────
# Loop principal
# ──────────────────────────────────────────────────────────────────────────────

def run() -> None:
    """Loop principal do daemon — roda indefinidamente verificando a cada 60s."""
    log.info("RadTask daemon iniciado. Verificando alertas a cada 60 segundos.")
    while True:
        _check_and_alert()
        time.sleep(60)


if __name__ == "__main__":
    run()
