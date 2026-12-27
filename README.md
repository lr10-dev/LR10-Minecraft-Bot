# LR10 Minecraft Bot

Agente de Minecraft Java com controlador em Python e Mineflayer como bridge de protocolo. A execução aceita uma conexão por vez; não há frota de bots nem reconexão automática.

## O que o bot faz nesta versão

Depois de entrar no mundo, o planejador Python tenta, por ordem:

1. Comer alimentos disponíveis quando a barra de fome está baixa.
2. Coletar troncos e transformá-los em tábuas.
3. Criar mesa, gravetos e picareta de madeira.
4. Coletar pedra e criar ferramentas básicas de pedra.
5. Procurar minério de ferro visível nos chunks próximos e explorar uma área curta quando não encontrar recursos.

O agente interrompe ações quando o processo é encerrado. Ele não ataca jogadores nem contorna autenticação, anticheat ou regras do servidor.

## O que falta para zerar o jogo

Esta versão **não completa Minecraft**. Ainda não implementa uma estratégia confiável de comida, mineração profunda, fundição e equipamento de ferro, portal do Nether, busca de fortaleza, blaze rods, pérolas do End, localização do stronghold ou combate ao Ender Dragon. A conclusão completa depende dessas fases e de testes no mundo do servidor.

## Servidor informado

O padrão usa `lr10dev.aternos.me:29648`. O ping de status foi anunciado como Paper `1.21.11`; o cliente detecta a versão automaticamente. O servidor precisa estar ligado e aceitar login offline (`online-mode=false`).

## Requisitos

- Python 3.10 ou mais recente.
- Node.js 18 ou mais recente e npm.
- Um servidor Minecraft Java acessível e administrado por você.

## Instalação

```bash
git clone https://github.com/lr10-dev/LR10-Minecraft-Bot.git
cd LR10-Minecraft-Bot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
npm ci
pip install -r requirements-dev.txt
```

No Termux, instale os requisitos com `pkg install python nodejs git gh`; como o repositório é privado, autentique-se primeiro com `gh auth login`.

## Configuração e execução

Configure o nome do bot e os dados do servidor com variáveis de ambiente. O projeto não lê `.env` automaticamente.

```bash
export MC_HOST=lr10dev.aternos.me
export MC_PORT=29648
export MC_USERNAME=LR10Bot
export MC_RUN_SECONDS=300
python -m src.lr10_minecraft_bot.main
```

O tempo por execução aceita até 900 segundos. Pressione `Ctrl+C` para encerrar. Para parar as ações sem fechar o processo, esta versão ainda não possui modo de pausa.

Não coloque senhas, tokens ou códigos de login no repositório. O bot usa login offline e requer que o servidor aceite esse modo.
