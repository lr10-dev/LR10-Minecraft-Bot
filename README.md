# LR10 Minecraft Bot

Protótipo de bot controlado por Python para Minecraft Java. O Python supervisiona o processo e interpreta eventos; o Mineflayer cuida da conexão de rede com o protocolo do Minecraft.

## Escopo desta versão

- Uma conexão por execução, sem modo de frota e sem reconexão automática.
- Login offline, somente para servidor administrado que permita `online-mode=false`.
- Conexão e observação dos eventos de entrada. Ainda não há lógica para zerar o jogo.
- Duração padrão de teste: 90 segundos; limite configurável de 15 minutos.
- O bot não tenta contornar autenticação, anticheat, fila ou regras do servidor.

## Servidor informado

O padrão está configurado para `lr10dev.aternos.me:29648`. O ping de status respondeu como Paper `1.21.11` e anunciou protocolo `765`. O cliente tentará detectar a versão automaticamente; servidores Aternos precisam estar ligados para aceitar conexões.

## Requisitos

- Python 3.10 ou mais recente.
- Node.js 18 ou mais recente e npm.
- Servidor Minecraft Java acessível e autorizado, configurado para modo offline.

## Instalação

```bash
git clone https://github.com/lr10-dev/LR10-Minecraft-Bot.git
cd LR10-Minecraft-Bot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
npm ci
```

## Configuração e execução

Copie `.env.example` para `.env` e ajuste `MC_USERNAME` para o nome de jogador de teste. Exporte as variáveis antes de executar ou carregue-as com seu gerenciador de ambiente. O projeto não lê `.env` automaticamente.

```bash
export MC_HOST=lr10dev.aternos.me
export MC_PORT=29648
export MC_USERNAME=LR10Bot
export MC_RUN_SECONDS=90
python -m src.lr10_minecraft_bot.main
```

No PowerShell, use `$env:MC_HOST="lr10dev.aternos.me"` e equivalentes antes do comando Python.

Para encerrar antes do prazo, pressione `Ctrl+C`. O bot envia um pedido de saída normal. Não coloque senhas, tokens ou códigos de login no repositório.

## Próximo passo

Depois de validar a conexão, a lógica de jogo deve ser adicionada em Python em pequenas etapas, começando por ações explícitas e testadas. Completar Minecraft requer navegação, inventário, coleta, crafting, combate e acesso ao Nether/End; o primeiro protótipo não faz essas tarefas.
