"""Sessão SQLite para o RadTask.

Usa scoped_session para garantir que a mesma sessão é reutilizada
durante todo o ciclo de vida de um processo CLI, evitando
DetachedInstanceError ao acessar relacionamentos lazy após commit.
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, scoped_session, Session

from radtask import config
from radtask.db.models import Base

_engine = None
_ScopedSession = None


def get_engine():
    """Retorna (criando se necessário) o engine SQLAlchemy."""
    global _engine
    if _engine is None:
        db_url = f"sqlite:///{config.DB_PATH}"
        _engine = create_engine(
            db_url,
            echo=False,
            connect_args={"check_same_thread": False},
        )

        # Habilita WAL mode e foreign keys no SQLite
        @event.listens_for(_engine, "connect")
        def _on_connect(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")

        # Cria todas as tabelas (idempotente)
        Base.metadata.create_all(_engine)

    return _engine


def get_session() -> Session:
    """
    Retorna a sessão de banco de dados do thread atual.

    scoped_session garante que a MESMA sessão é reutilizada em todas as
    chamadas dentro do mesmo thread/processo, mantendo objetos SQLAlchemy
    attachados e evitando DetachedInstanceError.
    """
    global _ScopedSession
    if _ScopedSession is None:
        factory = sessionmaker(
            bind=get_engine(),
            expire_on_commit=False,  # objetos mantêm dados após commit
        )
        _ScopedSession = scoped_session(factory)
    return _ScopedSession()
