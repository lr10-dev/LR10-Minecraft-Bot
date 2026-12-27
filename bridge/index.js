"use strict";

const readline = require("node:readline");
const mineflayer = require("mineflayer");
const { pathfinder, Movements, goals } = require("mineflayer-pathfinder");
const collectBlock = require("mineflayer-collectblock");
const { Vec3 } = require("vec3");

const host = process.env.MC_HOST;
const port = Number(process.env.MC_PORT);
const username = process.env.MC_USERNAME;
let actionBusy = false;
let mcData;

function emit(type, payload = "") {
  const event = { type };
  if (payload && typeof payload === "object") Object.assign(event, payload);
  else if (payload !== "") event.message = String(payload);
  process.stdout.write(JSON.stringify(event) + "\n");
}

if (!host || !Number.isInteger(port) || !username) {
  emit("error", "MC_HOST, MC_PORT e MC_USERNAME são obrigatórios.");
  process.exit(2);
}

const bot = mineflayer.createBot({
  host,
  port,
  username,
  auth: "offline",
  version: false,
  hideErrors: false,
});
bot.loadPlugin(pathfinder);
bot.loadPlugin(collectBlock.plugin);

function inventoryCounts() {
  const result = {};
  for (const item of bot.inventory.items()) {
    result[item.name] = (result[item.name] || 0) + item.count;
  }
  return result;
}

function findTable() {
  return bot.findBlock({
    matching: (block) => block && block.name === "crafting_table",
    maxDistance: 6,
  });
}

function makeState() {
  if (!bot.entity || !mcData) return;
  const pos = bot.entity.position;
  const nearbyIron = bot.findBlock({
    matching: (block) => block && ["iron_ore", "deepslate_iron_ore"].includes(block.name),
    maxDistance: 24,
  });
  emit("state", {
    state: {
      health: Number(bot.health ?? 20),
      food: Number(bot.food ?? 20),
      position: { x: Math.round(pos.x), y: Math.round(pos.y), z: Math.round(pos.z) },
      dimension: String(bot.game?.dimension ?? "unknown"),
      inventory: inventoryCounts(),
      has_crafting_table_nearby: Boolean(findTable()),
      nearby_iron_ore: Boolean(nearbyIron),
    },
  });
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function ensureCraftingTable() {
  let table = findTable();
  if (table) return table;

  const tableItem = bot.inventory.items().find((item) => item.name === "crafting_table");
  if (!tableItem) throw new Error("Preciso criar uma crafting_table antes desta receita.");

  const center = bot.entity.position.floored();
  const offsets = [];
  for (let dx = -3; dx <= 3; dx++) {
    for (let dy = -2; dy <= 2; dy++) {
      for (let dz = -3; dz <= 3; dz++) offsets.push([dx, dy, dz]);
    }
  }
  offsets.sort((a, b) => (a[0] ** 2 + a[1] ** 2 + a[2] ** 2) - (b[0] ** 2 + b[1] ** 2 + b[2] ** 2));

  for (const [dx, dy, dz] of offsets) {
    const support = bot.blockAt(center.offset(dx, dy, dz));
    if (!support || support.boundingBox !== "block") continue;
    const air = bot.blockAt(support.position.offset(0, 1, 0));
    if (!air || air.name !== "air") continue;
    if (bot.entity.position.distanceTo(support.position.offset(0.5, 0.5, 0.5)) > 4.3) continue;

    await bot.equip(tableItem, "hand");
    await bot.placeBlock(support, new Vec3(0, 1, 0));
    await wait(300);
    table = findTable();
    if (table) return table;
  }
  throw new Error("Não achei um bloco seguro e próximo para colocar a mesa.");
}

function blockMatchesTarget(block, target) {
  if (!block) return false;
  if (target === "wood") return block.name.endsWith("_log") || block.name.endsWith("_stem");
  if (target === "stone") return block.name === "stone" || block.name === "deepslate";
  if (target === "iron") return block.name === "iron_ore" || block.name === "deepslate_iron_ore";
  return block.name === target;
}

async function collectTarget(target) {
  const block = bot.findBlock({
    matching: (candidate) => blockMatchesTarget(candidate, target),
    maxDistance: target === "iron" ? 24 : 48,
  });
  if (!block) throw new Error(`Não encontrei bloco de ${target} nos chunks próximos.`);
  await bot.collectBlock.collect(block);
}

async function craftItem(itemName) {
  let name = itemName;
  if (name === "planks") {
    const log = bot.inventory.items().find((item) => item.name.endsWith("_log") || item.name.endsWith("_stem"));
    if (!log) throw new Error("Não tenho troncos para fazer tábuas.");
    name = log.name.replace(/_(log|stem)$/, "_planks");
  }

  const item = mcData.itemsByName[name];
  if (!item) throw new Error(`Item desconhecido para crafting: ${name}`);

  let table = findTable();
  let recipes = bot.recipesFor(item.id, null, 1, table);
  if (recipes.length === 0 && name !== "crafting_table") {
    table = await ensureCraftingTable();
    recipes = bot.recipesFor(item.id, null, 1, table);
  }
  if (recipes.length === 0) throw new Error(`Receita indisponível ou materiais insuficientes: ${name}`);
  await bot.craft(recipes[0], 1, table || null);
}

async function executeAction(action) {
  switch (action.name) {
    case "collect_wood":
      return collectTarget("wood");
    case "collect_stone":
      return collectTarget("stone");
    case "collect_iron":
      return collectTarget("iron");
    case "craft":
      return craftItem(String(action.item || ""));
    case "eat": {
      const item = bot.inventory.items().find((candidate) => candidate.name === action.item);
      if (!item) throw new Error(`Alimento não encontrado: ${action.item}`);
      await bot.equip(item, "hand");
      await bot.consume();
      return;
    }
    case "explore": {
      const pos = bot.entity.position.floored();
      const dx = Math.floor(Math.random() * 17) - 8;
      const dz = Math.floor(Math.random() * 17) - 8;
      await bot.pathfinder.goto(new goals.GoalNear(pos.x + dx, pos.y, pos.z + dz, 3));
      return;
    }
    default:
      throw new Error(`Ação não reconhecida: ${action.name}`);
  }
}

async function runAction(action) {
  if (actionBusy) {
    emit("action_busy", { action: action.name });
    return;
  }
  actionBusy = true;
  emit("action_start", { action: action.name, item: action.item || "" });
  try {
    await executeAction(action);
    emit("action_done", { action: action.name, item: action.item || "" });
  } catch (error) {
    emit("action_failed", { action: action.name, item: action.item || "", message: error?.message ?? String(error) });
  } finally {
    actionBusy = false;
  }
}

bot.once("login", () => emit("login", `Conectado como ${username}.`));
bot.once("spawn", () => {
  mcData = require("minecraft-data")(bot.version);
  const movements = new Movements(bot, mcData);
  movements.allowParkour = false;
  movements.allowSprinting = true;
  bot.pathfinder.setMovements(movements);
  bot.collectBlock.movements = movements;
  emit("spawn", "Bot entrou no mundo; agente de sobrevivência iniciado.");
  makeState();
  setInterval(makeState, 2000).unref();
});
bot.on("kicked", (reason) => emit("kicked", String(reason)));
bot.on("error", (error) => emit("error", error?.message ?? error));
bot.once("end", (reason) => emit("end", reason || "Conexão encerrada."));

const input = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on("line", (line) => {
  try {
    const command = JSON.parse(line);
    if (command.type === "quit") {
      bot.pathfinder.setGoal(null);
      bot.quit("Fim da sessão do agente.");
      setTimeout(() => process.exit(0), 1500);
      return;
    }
    if (command.type === "action" && command.action && typeof command.action.name === "string") {
      void runAction(command.action);
    }
  } catch (error) {
    emit("error", `Comando local inválido: ${error?.message ?? error}`);
  }
});
