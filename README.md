# RadTask

Gerenciador de tarefas via linha de comando com interpretação por IA (Google Gemini).

## Instalacao

```bash
# Clone ou entre na pasta do projeto
cd radtask

# Instale em modo desenvolvimento (cria o comando 'task' globalmente)
pip install -e .
```

## Configuracao inicial

```bash
# Configure a chave do Gemini e demais opcoes
task --config
```

Crie sua chave em: https://aistudio.google.com/

As configuracoes sao salvas em `~/.radtask/.env`.

## Uso rapido

```bash
# Criar nova tarefa (a IA interpreta tudo)
task --new "Programar playbook ansible das 09h as 10h, segunda a sexta, ate 20/04/2026, me avisa 5 min antes"

# Tarefa simples sem horario
task --new "Estudar Python assincrono"

# Listar tarefas pendentes
task --list

# Ver so as de hoje
task --list --today

# Ver todas (incluindo concluidas)
task --list --all

# Ver detalhes
task --show 1

# Marcar como concluida
task --done 1

# Editar
task --edit 1

# Deletar
task --delete 1
```

## Fluxo de criacao de tarefa

```
task --new "descricao..."
         |
         v
  [IA analisa o texto]
         |
         v
  Exibe resultado:
    Titulo, Prioridade, Categoria,
    Tags, Prazo, Horarios, Alerta
         |
         +--> [a] Aprovar e salvar
         |         -> salva no SQLite
         |         -> sincroniza Google Agenda (se configurado)
         |
         +--> [r] Re-analisar
         |         -> voce fornece mais contexto
         |         -> IA re-analisa tudo
         |
         +--> [e] Editar manualmente
         |         -> campo a campo
         |
         +--> [d] Descartar
```

## Google Calendar (opcional)

```bash
# Configurar autenticacao OAuth2
task --config --setup-calendar
```

Pre-requisitos:
1. Criar projeto no Google Cloud Console
2. Ativar a API "Google Calendar API"
3. Criar credencial OAuth2 (tipo: Desktop App)
4. Baixar o `credentials.json`
5. Executar `task --config --setup-calendar`

## Alertas desktop

```bash
# Instalar daemon de alertas (systemd user service)
task --config --install-daemon

# Verificar status
systemctl --user status radtaskd.service

# Ver logs
journalctl --user -u radtaskd.service -f
```

Para receber alertas, inclua na descricao da tarefa:
- "me avisa 5 minutos antes"
- "alerta 10 min antes de iniciar"

Requer `notify-send` (pacote `libnotify-bin`):
```bash
sudo apt install libnotify-bin
```

## Provedores de IA

| Provedor | Configuracao |
|----------|-------------|
| Google Gemini (padrao) | `GEMINI_API_KEY` em `~/.radtask/.env` |
| Ollama (local, futuro) | `AI_PROVIDER=ollama` + `OLLAMA_HOST` |

## Estrutura de dados

- `~/.radtask/db.sqlite` — banco de dados SQLite
- `~/.radtask/.env` — configuracoes
- `~/.radtask/credentials.json` — credenciais Google Calendar
- `~/.radtask/token.json` — token OAuth2 (gerado automaticamente)

## Comandos completos

| Comando | Descricao |
|---------|-----------|
| `task --new "..."` | Criar tarefa via IA |
| `task --list` | Listar pendentes |
| `task --list --today` | Tarefas de hoje |
| `task --list --all` | Todas as tarefas |
| `task --show <id>` | Detalhes |
| `task --done <id>` | Marcar concluida |
| `task --edit <id>` | Editar |
| `task --delete <id>` | Remover |
| `task --config` | Configuracoes |
| `task --config --setup-calendar` | Configurar Google Agenda |
| `task --config --install-daemon` | Instalar daemon de alertas |
