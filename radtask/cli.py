"""
RadTask — Ponto de entrada da CLI.

Uso:
  task --new "Descrição da tarefa"
  task --list [--all] [--today]
  task --show <id>
  task --done <id>
  task --edit <id>
  task --delete <id>
  task --config [--install-daemon] [--setup-calendar]
  task --version
"""

import argparse
import sys


def _get_version() -> str:
    """Lê a versão definida em radtask/__init__.py via importlib.metadata."""
    try:
        from importlib.metadata import version
        return version("radtask")
    except Exception:
        from radtask import __version__
        return __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="task",
        description="RadTask — Gerenciador de tarefas com IA",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  task --new "Realizar prova acadêmica hoje às 19h30. Me avisa com 30 minutos de antecedencia"
  task --list
  task --list --today
  task --list --all
  task --show 1
  task --done 1
  task --edit 1
  task --delete 1
  task --config
  task --config --setup-calendar
  task --config --install-daemon
        """,
    )

    # Grupo principal — ações mutuamente exclusivas
    action = parser.add_mutually_exclusive_group()

    action.add_argument(
        "--new", metavar="DESCRICAO",
        help="Criar nova tarefa via interpretação por IA"
    )
    action.add_argument(
        "--list", action="store_true",
        help="Listar tarefas (pendentes por padrão)"
    )
    action.add_argument(
        "--show", metavar="ID", type=int,
        help="Exibir detalhes de uma tarefa"
    )
    action.add_argument(
        "--done", metavar="ID", type=int,
        help="Marcar tarefa como concluída"
    )
    action.add_argument(
        "--edit", metavar="ID", type=int,
        help="Editar tarefa (manualmente ou via IA)"
    )
    action.add_argument(
        "--delete", metavar="ID", type=int,
        help="Remover tarefa"
    )
    action.add_argument(
        "--config", action="store_true",
        help="Gerenciar configurações do RadTask"
    )
    action.add_argument(
        "--version", action="store_true",
        help="Exibir a versão do RadTask"
    )

    # Flags complementares
    parser.add_argument(
        "--all", action="store_true",
        help="Incluir todas as tarefas (usar com --list)"
    )
    parser.add_argument(
        "--today", action="store_true",
        help="Mostrar apenas tarefas de hoje (usar com --list)"
    )
    parser.add_argument(
        "--install-daemon", action="store_true",
        help="Instalar daemon de alertas via systemd (usar com --config)"
    )
    parser.add_argument(
        "--setup-calendar", action="store_true",
        help="Configurar OAuth do Google Calendar (usar com --config)"
    )

    return parser


def main() -> None:
    parser = _build_parser()

    # Exibe ajuda se nenhum argumento for passado
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    args = parser.parse_args()

    # Despacha para o comando correto
    try:
        if args.version:
            print(f"RadTask v{_get_version()}")
            sys.exit(0)

        elif args.new:
            from radtask.commands.new import run_new
            run_new(args.new)

        elif args.list:
            from radtask.commands.list import run_list
            run_list(show_all=args.all, today_only=args.today)

        elif args.show is not None:
            from radtask.commands.show import run_show
            run_show(args.show)

        elif args.done is not None:
            from radtask.commands.done import run_done
            run_done(args.done)

        elif args.edit is not None:
            from radtask.commands.edit import run_edit
            run_edit(args.edit)

        elif args.delete is not None:
            from radtask.commands.delete import run_delete
            run_delete(args.delete)

        elif args.config:
            from radtask.commands.config_cmd import run_config
            run_config(
                install_daemon=args.install_daemon,
                setup_calendar=args.setup_calendar,
            )

    except KeyboardInterrupt:
        print("\nOperacao cancelada.")
        sys.exit(0)


if __name__ == "__main__":
    main()
