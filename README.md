# J.A.R.V.I.S.

Assistente de desktop para Windows, em português, que conversa por texto e voz, cuida do seu cofre do Obsidian e ajuda no dia a dia de desenvolvimento. O raciocínio fica com o Google Gemini; as ações rodam na sua máquina, e as arriscadas só acontecem depois da sua autorização.

![Tela principal durante uma sessão de foco](assets/screenshots/hud-preview.png)

| Autorização de uma ação crítica | Revisão de uma alteração de arquivo |
| :---: | :---: |
| ![Pedido de autorização](assets/screenshots/governance-preview.png) | ![Diff antes de gravar](assets/screenshots/diff-preview.png) |

## Instalação

Você precisa de Windows 10 ou 11, [Python 3.12+](https://www.python.org/downloads), [Node.js 22.12+](https://nodejs.org) e uma chave gratuita do [Google AI Studio](https://aistudio.google.com/apikey).

```powershell
git clone https://github.com/ViktorGabriel/Jarvis.git
cd Jarvis
.\start.bat
```

Na primeira vez, o `start.bat` cria o ambiente Python, instala as dependências e abre o `.env` para você colar a `GEMINI_API_KEY`. Nas seguintes, ele só compila a interface e abre o Jarvis.

O HUD inicia o núcleo Python, religa o núcleo se ele cair e o encerra ao sair. Fechar a janela só a esconde: para sair de vez, use **Sair** no ícone da bandeja.

## Como usar

- **Por texto:** escreva no campo da conversa. `Enter` envia e `Shift+Enter` quebra a linha.
- **Por voz:** diga "Jarvis" e o pedido. Por 15 segundos depois de cada resposta, dá para continuar sem repetir o nome.
- **Interromper:** `Esc`, o botão Interromper, ou falar por cima da resposta.

O reator mostra o que está acontecendo. As 60 marcas externas contam a sessão de foco, as bobinas acompanham o volume do microfone, o ouro indica trabalho em andamento, e o vermelho indica que ele espera uma decisão sua.

| Atalho | Ação |
| :--- | :--- |
| `Ctrl+Shift+J` | Mostra ou esconde a janela, de qualquer programa |
| `Esc` | Interrompe a tarefa em andamento; parado, esconde a janela; num diálogo, recusa |
| `F11` | Tela cheia |

### O que dá para pedir

| Área | Exemplos |
| :--- | :--- |
| Ambiente de trabalho | "Ativar modo estudo", "Sessão de foco de 50 minutos", "Volume em 30", "Pausar música", "Abrir o VS Code", "Abrir o site do g1", "Entrar no youtube.com" |
| Obsidian | "Anote na inbox: revisar a API", "Me ajude a planejar o dia", "O que eu escrevi sobre Docker?", "Fechar o dia" |
| Código | "O que foi alterado?", "Rode os testes", "Mude o título do README", "Faça o commit", "Faça o push" |
| Infraestrutura | "Status dos containers", "O Postgres está respondendo?", "Reinicie o Redis" |
| Rotinas | "Quais procedimentos você conhece?", "Simular procedimento limpeza-ambiente" |
| Computador | "Como está o computador?", "O que está consumindo memória?", "Explique o erro que eu copiei" |
| Clima e pesquisa | "Como está o clima em Contagem?", "Vai chover em BH amanhã?", "Qual a cotação do dólar?", "Quem ganhou o jogo do Galo?" |

Os pedidos frequentes são resolvidos por atalhos locais, sem chamar o Gemini. Os modos de trabalho ficam em [`core/system/workspaces.json`](core/system/workspaces.json).

O clima vem do [Open-Meteo](https://open-meteo.com/). A pesquisa usa os feeds do Google Notícias e do Bing, e o Gemini resume os resultados. Nenhum dos dois pede chave.

## O que precisa de autorização

| Sem perguntar | Com autorização no HUD ou por voz |
| :--- | :--- |
| Ler arquivos, Git, containers e telemetria | `git commit` e `git push` |
| Rodar a suíte de testes | Gravar qualquer arquivo do projeto (você vê o diff antes) |
| Criar e atualizar notas no cofre | Apagar arquivos, volumes ou containers |
| Abrir programas e controlar mídia | Comandos de administrador ou código baixado da internet |

- Sem resposta em 2 minutos, o pedido é recusado.
- `Enter` não aprova nada por acidente: é preciso clicar em **Autorizar** ou levar o foco até o botão.
- Por voz, só vale a frase inteira ("autorizado", "pode executar"). "Não autorizado" recusa.
- `.env`, `.git` e arquivos de chave nunca são lidos nem alterados.
- O núcleo só aceita conexões locais vindas do próprio HUD. Uma página aberta no navegador não consegue comandá-lo.

## Configuração (`.env`)

Cidade padrão, palavra de ativação, pré-filtro local, voz e agenda também mudam pela engrenagem no topo do HUD. Essas escolhas ficam em `data/settings.json` e valem por cima do `.env`; a chave da API fica só no `.env`.

| Variável | Padrão | Para que serve |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | | Chave do Google AI Studio. Sem ela, só os atalhos locais funcionam |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo principal; se falhar, os de reserva são tentados |
| `GEMINI_FALLBACK_MODELS` | 4 modelos Flash | Modelos de reserva, separados por vírgula, na ordem de tentativa |
| `GEMINI_COMPLEX_MODEL` | `gemini-3.6-flash` | Usado antes nos pedidos complexos (planejar, analisar, comparar, escrever textos, pedidos longos). Leva uns 10 s; fora do ar ou lento, o principal responde. `off` desliga |
| `GEMINI_TIMEOUT` | `25` | Limite em segundos por chamada |
| `OBSIDIAN_VAULT_PATH` | `./vault` | Pasta do seu cofre |
| `MIC_ENABLED` | `1` | Microfone ligado ao abrir |
| `SPEECH_ENABLED` | `1` | Respostas em voz alta ao abrir |
| `SPEECH_VOICE` | `Daniel` | Parte do nome de uma voz instalada no Windows |
| `WAKE_WORD` | `jarvis` | Palavra de ativação; `off` atende a qualquer frase |
| `SPEECH_ENGINE` | `auto` | `piper` usa a voz neural offline pt_BR faber (modelo e `.onnx.json` em `models/piper/`, [download](https://huggingface.co/rhasspy/piper-voices/tree/main/pt/pt_BR/faber/medium), 60 MB); `sapi` usa a voz do Windows; `auto` escolhe o Piper quando o modelo existe |
| `LOCAL_WAKE_WORD` | `on` | Pré-filtro offline com Vosk: frases claramente sem a palavra de ativação não vão ao Gemini. Precisa do modelo em `models/vosk-model-small-pt-0.3` ([download](https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip), 31 MB) |
| `SPEECH_THRESHOLD` | automático | Volume (0-100) que conta como fala; vazio calibra pelo ruído da sala |
| `HOME_CITY` | | Cidade do clima quando a pergunta não diz qual, como `Contagem, MG` |
| `GOOGLE_CALENDAR_ICS_URL` | | Endereço secreto iCal do Google Agenda, para "o que eu tenho hoje?" (só leitura) |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Modelo da busca nas notas pelo sentido; os vetores ficam em `data/embeddings.json` |
| `WS_HOST`, `WS_PORT` | `127.0.0.1`, `8765` | Endereço do núcleo |

**Privacidade e cota:** com o microfone ligado, cada frase captada é enviada ao Gemini para transcrição, inclusive as que não eram para o Jarvis. É a transcrição que revela se a palavra de ativação foi dita. Isso também consome a cota gratuita. Se preferir, use `MIC_ENABLED=0` e ligue o microfone pelo botão quando precisar.

## Como funciona

```mermaid
graph LR
    HUD["HUD<br/>Electron, React, TypeScript"] <-->|WebSocket local| Core["Núcleo<br/>Python, asyncio"]
    Core --> Brain["Atalhos locais e Gemini"]
    Core --> Voice["Microfone e voz do Windows"]
    Brain --> Tools["Ferramentas"]
    Tools --> Vault["Cofre do Obsidian"]
    Tools --> System["Git, Docker, testes, Windows"]
    Tools -->|ação crítica| Gate["Autorização"]
    Gate --> HUD
```

| Pasta | Conteúdo |
| :--- | :--- |
| `core/api` | Servidor WebSocket e protocolo de eventos |
| `core/brain` | Atalhos (`intents.py`), ferramentas (`tools.py`), Gemini (`live_client.py`) e voz |
| `core/governance` | Regras de risco e pedidos de autorização |
| `core/engineering` | Git, Docker, testes e alterações de arquivo |
| `core/obsidian` | Cofre, diário, busca e procedimentos |
| `core/system` | Programas, volume, foco e telemetria |
| `hud` | Interface e janela |

No cofre, `Human/` guarda as suas notas (Inbox, Journal, Projects) e `Machine/` guarda os procedimentos executáveis (SOPs, Workflows) e os registros de cada execução (Logs).

## Desenvolvimento

```powershell
# Testes do núcleo: não abrem programas nem tocam no seu cofre
.\venv\Scripts\python -m pytest tests

# Lint e tipos do núcleo (pip install -r requirements-dev.txt)
.\venv\Scripts\python -m ruff check core tests
.\venv\Scripts\python -m mypy

# Interface com recarregamento automático (também inicia o núcleo)
cd hud
npm run dev

# Checagem de tipos e build de produção
npm run build

# Testes da interface (vitest + Testing Library)
npm test
```

### Instalador do Windows

```powershell
cd hud
npm run dist
```

Gera `hud/release/Jarvis Setup 1.0.0.exe`, com atalho no menu Iniciar. O instalador leva só a interface:
o núcleo continua nesta pasta (com o `venv` e o `.env`), e o caminho dela fica gravado no instalador.
Se mover o projeto, gere o instalador de novo ou defina a variável `JARVIS_HOME` com a pasta nova.

Se algo não responder, veja `logs/jarvis.log`.

### O Jarvis não me ouve?

Com o Jarvis fechado (o microfone precisa estar livre), rode o diagnóstico de voz. Ele mede o
ruído da sala, grava uma frase de teste, mostra o que o pré-filtro local entendeu e testa a fala:

```powershell
.\venv\Scripts\python -m core.diagnostics.voice
```
