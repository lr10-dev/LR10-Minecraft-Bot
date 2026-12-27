# LR10 Minecraft Bot

Agente de Minecraft Java com planejamento em Python e Mineflayer como bridge do protocolo. Funciona com uma única conexão por execução. Não cria frota nem reconecta automaticamente.

## Ações implementadas

- observa vida, fome, posição, inventário e recursos próximos;
- come alimentos já carregados e, quando a fome está baixa, pode caçar apenas vaca, porco, ovelha, galinha ou coelho próximos;
- procura madeira; explora em alvos curtos se não houver troncos nos chunks carregados;
- fabrica tábuas, mesa, gravetos e picareta de madeira;
- coleta pedra ou deepslate e conta corretamente o drop `cobbled_deepslate`;
- cria picareta de pedra, coleta minério de ferro visível, cria forno e tenta fundir ferro com combustível carregado;
- aplica limites e cancelamento para ações de navegação, coleta e fundição, com cooldown por ação que falha.

A lista de ações é uma base de sobrevivência; pathfinding e coleta ainda dependem do terreno, dos itens e das regras do servidor.

## Ainda não completa o jogo

O agente ainda não implementa estratégia confiável de comida de longo prazo, mineração profunda, armadura e encantamentos, portal do Nether, fortaleza, blaze rods, pérolas do End, stronghold ou combate ao Ender Dragon. Portanto, não promete zerar Minecraft nesta versão.

## Servidor informado

O padrão usa `lr10dev.aternos.me:29648`. O ping informou Paper `1.21.11`; Mineflayer detecta a versão do servidor. O servidor precisa estar ligado e aceitar login offline (`online-mode=false`).

## Instalação

### Termux

Como o repositório está público, não é necessário instalar GitHub CLI para cloná-lo. Use `-y` para evitar que o Termux fique esperando confirmação no meio da instalação:

```bash
pkg update -y
pkg install -y python nodejs-lts git
git clone https://github.com/lr10-dev/LR10-Minecraft-Bot.git
cd LR10-Minecraft-Bot
npm ci
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Se o projeto já existir, entre nele com `cd ~/LR10-Minecraft-Bot` e atualize com `git pull` antes de executar `npm ci`.

### Linux/macOS

```bash
git clone https://github.com/lr10-dev/LR10-Minecraft-Bot.git
cd LR10-Minecraft-Bot
python -m venv .venv
source .venv/bin/activate
npm ci
pip install -r requirements-dev.txt
```

## Configuração e execução

O projeto não lê `.env` automaticamente. Configure as variáveis no mesmo terminal:

```bash
export MC_HOST=lr10dev.aternos.me
export MC_PORT=29648
export MC_USERNAME=LR10Bot
export MC_RUN_SECONDS=300
python -m src.lr10_minecraft_bot.main
```

O limite máximo por execução é 900 segundos. Pressione `Ctrl+C` para encerrar. No Android, o sistema pode suspender processos em segundo plano; mantenha o Termux aberto durante o teste.

## Painel local para Termux

O painel usa somente a biblioteca padrão do Python, inicia junto com o bot e fica acessível apenas no próprio aparelho. Depois de instalar o projeto e ativar o ambiente virtual:

```bash
export MC_HOST=lr10dev.aternos.me
export MC_PORT=29648
export MC_USERNAME=LR10Bot
export MC_RUN_SECONDS=900
export MC_WEB_PORT=8765
python -m src.lr10_minecraft_bot.main --web
```

No navegador do mesmo Android, abra `http://127.0.0.1:8765`. O painel mostra conexão, vida, fome, posição e inventário; permite enviar uma mensagem de chat simples, pausar/reativar o modo automático, pedir ações manuais, cancelar a ação atual e encerrar a sessão. Uma ação manual pausa o planejador automático; o botão de automação o reativa. O bot inicia quando o comando acima é executado, e o botão de encerramento fecha o bot e o painel. Fechar apenas a aba do navegador não encerra o bot.

O servidor web escuta somente em `127.0.0.1`; ele não é um site público nem acessível pela internet ou por outros aparelhos na rede. O chat bloqueia mensagens iniciadas por `/` e limita o tamanho e a frequência para evitar comandos acidentais ou spam. O painel funciona durante a sessão do processo; ao atingir `MC_RUN_SECONDS`, o bot e o site encerram juntos.

Não coloque senha, token ou código de autenticação no repositório. O bot usa modo offline e só deve entrar em servidor que você administra e configurou para aceitar esse modo.
