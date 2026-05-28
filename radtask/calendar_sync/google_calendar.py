"""
Integração com Google Calendar API (OAuth2).

Responsabilidades:
  - Autenticação OAuth2 (abre browser na primeira vez, reutiliza token.json)
  - Criação de eventos (incluindo recorrentes via RRULE)
  - Remoção de eventos
  - Sincronização de lembretes (popup) respeitando alert_minutes_before
  - Suporte transparente a credenciais criptografadas (.enc)
"""

import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from radtask import config
from radtask.db.models import Task, Schedule
from radtask.db.session import get_session

# Fuso horário padrão (Brasil)
TIMEZONE = "America/Sao_Paulo"

# Mapeamento dias da semana para RRULE
_RRULE_DAY = {
    "monday": "MO", "tuesday": "TU", "wednesday": "WE",
    "thursday": "TH", "friday": "FR", "saturday": "SA", "sunday": "SU",
}


# ──────────────────────────────────────────────────────────────────────────────
# Autenticação
# ──────────────────────────────────────────────────────────────────────────────

def _load_key():
    """Carrega a chave AES-256 do keyring (ou fallback PBKDF2)."""
    from radtask.security import keyring_backend
    return keyring_backend.load_key(config.RADTASK_DIR)


def _decrypt_to_tempfile(enc_path: Path, key: bytes) -> str:
    """
    Decifra `enc_path` e grava em um arquivo temporário seguro (0o600).
    Retorna o caminho do tempfile — o chamador é responsável por removê-lo.
    """
    from radtask.security import vault
    data = vault.decrypt_file(enc_path, key)
    fd, tmp_path = tempfile.mkstemp(prefix="radtask_", suffix=".json")
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.chmod(tmp_path, 0o600)
    return tmp_path


def _persist_token(creds: Credentials, key: bytes | None) -> None:
    """
    Salva o token OAuth2.
    Se a chave estiver disponível, cifra diretamente em token.json.enc.
    Mantém token.json em texto puro apenas como fallback de legado.
    """
    token_json = creds.to_json()
    if key is not None:
        from radtask.security import vault
        vault.encrypt_file_from_bytes(
            config.GOOGLE_TOKEN_ENC_PATH,
            token_json.encode("utf-8"),
            key,
        )
        # Remove versão texto puro se existir
        if config.GOOGLE_TOKEN_PATH.exists():
            config.GOOGLE_TOKEN_PATH.unlink()
    else:
        # Modo legado
        config.GOOGLE_TOKEN_PATH.write_text(token_json)


def get_service():
    """
    Retorna um objeto de serviço autenticado da API Google Calendar.
    Na primeira execução, abre o browser para o fluxo OAuth2.

    Suporta credenciais criptografadas (.enc) de forma transparente:
    os arquivos são decifrados para arquivos temporários em memória e
    removidos após uso — nunca ficam no disco em texto puro.
    """
    creds: Credentials | None = None
    tmp_token:  str | None = None
    tmp_creds:  str | None = None

    # Determina se estamos operando em modo criptografado
    key: bytes | None = None
    try:
        from radtask.security import keyring_backend
        if keyring_backend.key_exists(config.RADTASK_DIR):
            key = _load_key()
    except Exception:
        pass

    try:
        # ── Carrega o token ───────────────────────────────────────────────
        if config.GOOGLE_TOKEN_ENC_PATH.exists() and key:
            tmp_token = _decrypt_to_tempfile(config.GOOGLE_TOKEN_ENC_PATH, key)
            creds = Credentials.from_authorized_user_file(tmp_token, config.GOOGLE_SCOPES)
        elif config.GOOGLE_TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(
                str(config.GOOGLE_TOKEN_PATH), config.GOOGLE_SCOPES
            )

        # ── Valida / renova token ─────────────────────────────────────────
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                _persist_token(creds, key)
            else:
                # Precisa do credentials.json para o fluxo OAuth2
                if config.GOOGLE_CREDENTIALS_ENC_PATH.exists() and key:
                    tmp_creds = _decrypt_to_tempfile(config.GOOGLE_CREDENTIALS_ENC_PATH, key)
                    creds_path = tmp_creds
                elif config.GOOGLE_CREDENTIALS_PATH.exists():
                    creds_path = str(config.GOOGLE_CREDENTIALS_PATH)
                else:
                    raise FileNotFoundError(
                        "Arquivo credentials.json nao encontrado.\n"
                        "Execute 'task --config --setup-calendar' para configurar."
                    )

                flow = InstalledAppFlow.from_client_secrets_file(
                    creds_path, config.GOOGLE_SCOPES
                )
                creds = flow.run_local_server(port=0)
                _persist_token(creds, key)

    finally:
        # Limpa tempfiles — nunca deixa conteúdo decifrado no disco
        for tmp in [tmp_token, tmp_creds]:
            if tmp and Path(tmp).exists():
                os.unlink(tmp)

    return build("calendar", "v3", credentials=creds)


# ──────────────────────────────────────────────────────────────────────────────
# Utilitários de data
# ──────────────────────────────────────────────────────────────────────────────

def _next_occurrence(weekdays: list[str], from_date: date) -> date:
    """Retorna a próxima data que cai nos dias da semana informados."""
    _DAY_NUM = {
        "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    }
    target_nums = [_DAY_NUM[d] for d in weekdays if d in _DAY_NUM]
    if not target_nums:
        return from_date

    for delta in range(7):
        candidate = from_date + timedelta(days=delta)
        if candidate.weekday() in target_nums:
            return candidate

    return from_date  # fallback


def _time_add_hours(time_str: str, hours: int = 1) -> str:
    """
    Adiciona `hours` horas a um horário no formato HH:MM.
    Se o resultado ultrapassar 23:59, retorna 23:59 (teto do dia).

    Exemplo: _time_add_hours("16:00", 1) -> "17:00"
             _time_add_hours("23:00", 1) -> "23:59"
    """
    h, m = map(int, time_str.split(":"))
    total_minutes = h * 60 + m + hours * 60

    # Limita ao máximo do dia (23h59)
    total_minutes = min(total_minutes, 23 * 60 + 59)

    new_h = total_minutes // 60
    new_m = total_minutes % 60
    return f"{new_h:02d}:{new_m:02d}"


# ──────────────────────────────────────────────────────────────────────────────
# Criação de eventos
# ──────────────────────────────────────────────────────────────────────────────

def _build_event(task: Task, schedule: Schedule) -> dict:
    """Monta o payload do evento para a Google Calendar API."""
    # Lembrete: usa alert_minutes_before da tarefa, padrão 10 min
    reminder_minutes = task.alert_minutes_before or 10

    # Determina a primeira data do evento
    weekdays = schedule.get_weekdays()
    if schedule.specific_date:
        start_date = schedule.specific_date
    elif weekdays:
        start_date = _next_occurrence(weekdays, date.today())
    else:
        start_date = date.today()

    start_str = start_date.isoformat()
    start_time = schedule.start_time or "09:00"

    # Se end_time não foi informado, usa 1 hora após o start_time.
    # Evita o erro 400 "timeRangeEmpty" do Google Calendar.
    if schedule.end_time:
        end_time = schedule.end_time
    else:
        end_time = _time_add_hours(start_time, 1)

    event: dict = {
        "summary": task.title,
        "description": (
            f"{task.description}\n\n"
            f"[RadTask #{task.id}] "
            f"Categoria: {task.category or '-'} | "
            f"Prioridade: {task.priority_label}"
        ),
        "start": {
            "dateTime": f"{start_str}T{start_time}:00",
            "timeZone": TIMEZONE,
        },
        "end": {
            "dateTime": f"{start_str}T{end_time}:00",
            "timeZone": TIMEZONE,
        },
        "reminders": {
            "useDefault": False,
            "overrides": [
                {"method": "popup", "minutes": reminder_minutes},
            ],
        },
    }

    # Recorrência semanal via RRULE
    if weekdays and not schedule.specific_date:
        byday = ",".join(_RRULE_DAY[d] for d in weekdays if d in _RRULE_DAY)
        rrule = f"RRULE:FREQ=WEEKLY;BYDAY={byday}"

        if schedule.repeat_until:
            until_str = schedule.repeat_until.strftime("%Y%m%dT235959Z")
            rrule += f";UNTIL={until_str}"

        event["recurrence"] = [rrule]

    return event


def create_schedule_event(service, task: Task, schedule: Schedule) -> str | None:
    """
    Cria um evento no Google Calendar para um schedule específico.
    Retorna o event_id ou None em caso de erro.
    """
    if not schedule.start_time:
        return None  # Sem horário definido, não cria evento

    try:
        event_body = _build_event(task, schedule)
        result = (
            service.events()
            .insert(calendarId="primary", body=event_body)
            .execute()
        )
        return result.get("id")
    except HttpError as exc:
        print(f"  Aviso: erro ao criar evento no Google Agenda: {exc}")
        return None
    except Exception as exc:
        print(f"  Aviso: erro inesperado ao criar evento: {exc}")
        return None


# ──────────────────────────────────────────────────────────────────────────────
# API pública
# ──────────────────────────────────────────────────────────────────────────────

def sync_task_to_calendar(task: Task) -> None:
    """
    Sincroniza todos os schedules da tarefa com o Google Calendar.
    Atualiza gcal_event_id na tarefa com os IDs criados.
    """
    service = get_service()
    event_ids: list[str] = []

    for schedule in task.schedules:
        event_id = create_schedule_event(service, task, schedule)
        if event_id:
            event_ids.append(event_id)

    if event_ids:
        session = get_session()
        db_task = session.get(Task, task.id)
        if db_task:
            db_task.gcal_event_id = ",".join(event_ids)
            session.commit()
        print(f"  Google Agenda: {len(event_ids)} evento(s) criado(s).")
    else:
        # Schedules existem mas nenhum evento foi criado (todos sem start_time
        # ou todos falharam com erro na API)
        schedules_with_time = [s for s in task.schedules if s.start_time]
        if not schedules_with_time:
            print("  Google Agenda: sem horario definido — evento nao criado.")
        # Se havia horários mas todos falharam, os avisos já foram impressos acima


def delete_task_events(task: Task) -> None:
    """Remove todos os eventos do Google Calendar associados à tarefa."""
    if not task.gcal_event_id:
        return

    service = get_service()
    event_ids = task.gcal_event_id.split(",")

    for event_id in event_ids:
        event_id = event_id.strip()
        if not event_id:
            continue
        try:
            service.events().delete(
                calendarId="primary", eventId=event_id
            ).execute()
        except HttpError as exc:
            if exc.resp.status == 410:
                pass  # Já foi deletado
            else:
                print(f"  Aviso: erro ao remover evento {event_id}: {exc}")
