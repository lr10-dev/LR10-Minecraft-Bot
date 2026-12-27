"use strict";

const readline = require("node:readline");
const mineflayer = require("mineflayer");

const host = process.env.MC_HOST;
const port = Number(process.env.MC_PORT);
const username = process.env.MC_USERNAME;

function emit(type, message) {
  process.stdout.write(JSON.stringify({ type, message: String(message ?? "") }) + "\n");
}

if (!host || !Number.isInteger(port) || !username) {
  emit("error", "MC_HOST, MC_PORT e MC_USERNAME são obrigatórios.");
  process.exit(2);
}

// Instância única, sem reconexão e sem ações automáticas no mundo.
const bot = mineflayer.createBot({
  host,
  port,
  username,
  auth: "offline",
  version: false,
  hideErrors: false,
});

bot.once("login", () => emit("login", `Login de protocolo iniciado como ${username}.`));
bot.once("spawn", () => emit("spawn", "Bot entrou no mundo."));
bot.on("kicked", (reason) => emit("kicked", reason));
bot.on("error", (error) => emit("error", error?.message ?? error));
bot.once("end", (reason) => {
  emit("end", reason || "Conexão encerrada.");
  process.exitCode = 0;
});

const input = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on("line", (line) => {
  try {
    const command = JSON.parse(line);
    if (command.type === "quit") {
      bot.quit("Fim do teste de conexão.");
      // Mineflayer pode manter timers internos após desconectar; encerra o bridge.
      setTimeout(() => process.exit(0), 1500);
    }
  } catch {
    emit("error", "Comando local inválido; esperado JSON.");
  }
});
