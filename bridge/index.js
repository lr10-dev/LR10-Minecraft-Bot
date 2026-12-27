"use strict";

const readline = require("node:readline");
const mineflayer = require("mineflayer");
const { pathfinder, Movements, goals } = require("mineflayer-pathfinder");
const collectBlock = require("mineflayer-collectblock");
const { Vec3 } = require("vec3");

const PASSIVE_MOBS = new Set(["cow", "sheep", "pig", "chicken", "rabbit"]);
const host = process.env.MC_HOST;
const port = Number(process.env.MC_PORT);
const username = process.env.MC_USERNAME;
let actionBusy = false;
let cancelCurrentAction = false;
let currentActionName = "";
let exploreIndex = 0;
let lastChatAt = 0;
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

const bot = mineflayer.createBot({ host, port, username, auth: "offline", version: false, hideErrors: false });
bot.loadPlugin(pathfinder);
bot.loadPlugin(collectBlock.plugin);

function inventoryCounts() {
  const result = {};
  for (const item of bot.inventory.items()) result[item.name] = (result[item.name] || 0) + item.count;
  return result;
}

function blockMatchesTarget(block, target) {
  if (!block) return false;
  if (target === "wood") return block.name.endsWith("_log") || block.name.endsWith("_stem");
  if (target === "stone") return ["stone", "deepslate"].includes(block.name);
  if (target === "iron") return ["iron_ore", "deepslate_iron_ore"].includes(block.name);
  if (target === "coal") return ["coal_ore", "deepslate_coal_ore"].includes(block.name);
  return block.name === target;
}

function findTarget(target, maxDistance = 48) {
  return bot.findBlock({ matching: (block) => blockMatchesTarget(block, target), maxDistance });
}

function findStation(name) {
  return bot.findBlock({ matching: (block) => block && block.name === name, maxDistance: 6 });
}

function findPassiveAnimal() {
  if (!bot.entity) return null;
  return bot.nearestEntity((entity) => {
    if (!entity || !PASSIVE_MOBS.has(entity.name) || !entity.position) return false;
    if (entity.isValid === false) return false;
    return entity.position.distanceTo(bot.entity.position) <= 32;
  });
}

function makeState() {
  if (!bot.entity || !mcData) return;
  const pos = bot.entity.position;
  emit("state", {
    state: {
      health: Number(bot.health ?? 20),
      food: Number(bot.food ?? 20),
      position: { x: Math.round(pos.x), y: Math.round(pos.y), z: Math.round(pos.z) },
      dimension: String(bot.game?.dimension ?? "unknown"),
      inventory: inventoryCounts(),
      has_crafting_table_nearby: Boolean(findStation("crafting_table")),
      has_furnace_nearby: Boolean(findStation("furnace")),
      nearby_wood: Boolean(findTarget("wood", 48)),
      nearby_stone: Boolean(findTarget("stone", 40)),
      nearby_iron_ore: Boolean(findTarget("iron", 32)),
      nearby_coal_ore: Boolean(findTarget("coal", 32)),
      nearby_passive_animal: Boolean(findPassiveAnimal()),
    },
  });
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function placeStation(blockName, itemName) {
  let station = findStation(blockName);
  if (station) return station;
  const item = bot.inventory.items().find((candidate) => candidate.name === itemName);
  if (!item) throw new Error(`Não tenho ${itemName} para colocar.`);

  const feet = bot.entity.position.floored();
  const offsets = [];
  for (let dx = -3; dx <= 3; dx++) {
    for (let dy = -2; dy <= 2; dy++) {
      for (let dz = -3; dz <= 3; dz++) offsets.push([dx, dy, dz]);
    }
  }
  offsets.sort((a, b) => (a[0] ** 2 + a[1] ** 2 + a[2] ** 2) - (b[0] ** 2 + b[1] ** 2 + b[2] ** 2));

  for (const [dx, dy, dz] of offsets) {
    const support = bot.blockAt(feet.offset(dx, dy, dz));
    if (!support || support.boundingBox !== "block") continue;
    const target = support.position.offset(0, 1, 0);
    const air = bot.blockAt(target);
    if (!air || air.name !== "air") continue;
    if (target.distanceTo(feet) < 1.1) continue;
    if (bot.entity.position.distanceTo(support.position.offset(0.5, 0.5, 0.5)) > 4.3) continue;

    await bot.equip(item, "hand");
    await bot.placeBlock(support, new Vec3(0, 1, 0));
    await wait(250);
    station = findStation(blockName);
    if (station) return station;
  }
  throw new Error(`Não encontrei lugar seguro para colocar ${blockName}.`);
}

async function ensureCraftingTable() {
  return placeStation("crafting_table", "crafting_table");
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

  let table = findStation("crafting_table");
  let recipes = bot.recipesFor(item.id, null, 1, table);
  if (!recipes.length && name !== "crafting_table") {
    table = await ensureCraftingTable();
    recipes = bot.recipesFor(item.id, null, 1, table);
  }
  if (!recipes.length) throw new Error(`Receita indisponível ou materiais insuficientes: ${name}`);
  await bot.craft(recipes[0], 1, table || null);
}

async function collectTarget(target) {
  const block = findTarget(target, target === "iron" || target === "coal" ? 32 : 48);
  if (!block) throw new Error(`Não encontrei ${target} nos chunks próximos.`);
  await bot.collectBlock.collect(block);
}

async function huntFood() {
  let animal = findPassiveAnimal();
  if (!animal) throw new Error("Não há animal passivo próximo para obter alimento.");
  const firstPosition = animal.position.floored();
  await bot.pathfinder.goto(new goals.GoalNear(firstPosition.x, firstPosition.y, firstPosition.z, 2));

  let hits = 0;
  while (!cancelCurrentAction && hits < 14) {
    if (!bot.entities[animal.id]) break;
    if (animal.position.distanceTo(bot.entity.position) > 4) {
      animal = findPassiveAnimal();
      if (!animal) break;
      await bot.pathfinder.goto(new goals.GoalNear(animal.position.x, animal.position.y, animal.position.z, 2));
    }
    await bot.lookAt(animal.position.offset(0, 0.5, 0), true);
    bot.attack(animal);
    hits++;
    await wait(700);
    if (!bot.entities[animal.id]) break;
  }

  if (cancelCurrentAction) throw new Error("Caça cancelada pelo limite da ação.");
  await wait(700);
  const drops = Object.values(bot.entities).filter((entity) =>
    entity && entity.name === "item" && entity.position && entity.position.distanceTo(bot.entity.position) <= 8,
  );
  if (drops.length) await bot.collectBlock.collect(drops, { ignoreNoPath: true });
  if (!drops.length && hits >= 14 && bot.entities[animal.id]) throw new Error("Não consegui abater o animal com segurança.");
}

async function smeltIron(requestedCount = 3) {
  const rawItem = mcData.itemsByName.raw_iron;
  const ironIngot = mcData.itemsByName.iron_ingot;
  const availableRaw = bot.inventory.items().filter((item) => item.name === "raw_iron").reduce((sum, item) => sum + item.count, 0);
  const requested = Math.max(1, Math.min(3, Number(requestedCount) || 3));
  const rawCount = Math.min(availableRaw, requested);
  if (!rawItem || !ironIngot || rawCount < 1) throw new Error("Não tenho ferro bruto para fundir.");

  let furnaceBlock = findStation("furnace");
  if (!furnaceBlock) furnaceBlock = await placeStation("furnace", "furnace");
  const inventoryItems = bot.inventory.items();
  const fuelItem = [
    inventoryItems.find((item) => item.name === "coal"),
    inventoryItems.find((item) => item.name === "charcoal"),
    inventoryItems.find((item) => item.name === "coal_block"),
    inventoryItems.find((item) => item.name.endsWith("_log") || item.name.endsWith("_stem")),
    inventoryItems.find((item) => item.name.endsWith("_planks")),
    inventoryItems.find((item) => item.name === "stick"),
  ].find(Boolean);
  if (!fuelItem) throw new Error("Falta combustível (carvão, tronco, tábua ou graveto) para o forno.");
  const fuelPerItem = fuelItem.name === "coal_block" ? 80 : (fuelItem.name === "coal" || fuelItem.name === "charcoal") ? 8 : fuelItem.name === "stick" ? 0.5 : 1.5;
  const fuelCount = Math.min(fuelItem.count, Math.ceil(rawCount / fuelPerItem));

  const furnace = await bot.openFurnace(furnaceBlock);
  let collected = 0;
  const deadline = Date.now() + 90000;
  try {
    if (!furnace.fuelItem()) await furnace.putFuel(fuelItem.type, null, fuelCount);
    if (!furnace.inputItem()) await furnace.putInput(rawItem.id, null, rawCount);
    while (Date.now() < deadline && !cancelCurrentAction) {
      const output = furnace.outputItem();
      if (output) {
        collected += output.count;
        await furnace.takeOutput();
        if (collected >= rawCount) break;
      } else {
        await wait(800);
      }
    }
  } finally {
    if (bot.currentWindow) bot.closeWindow(bot.currentWindow);
  }
  if (cancelCurrentAction) throw new Error("Fundição cancelada pelo limite da ação.");
  if (collected < rawCount) throw new Error(`Fundição incompleta: ${collected}/${rawCount} lingotes coletados.`);
}

async function explore() {
  const position = bot.entity.position.floored();
  const directions = [
    [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1],
  ];
  const ring = Math.floor(exploreIndex / directions.length);
  const [dx, dz] = directions[exploreIndex % directions.length];
  exploreIndex++;
  const radius = 8 + Math.min(ring, 4) * 6;
  const goal = new goals.GoalXZ(position.x + dx * radius, position.z + dz * radius);
  await bot.pathfinder.goto(goal);
}

async function executeAction(action) {
  switch (action.name) {
    case "collect_wood": return collectTarget("wood");
    case "collect_stone": return collectTarget("stone");
    case "collect_iron": return collectTarget("iron");
    case "collect_coal": return collectTarget("coal");
    case "craft": return craftItem(String(action.item || ""));
    case "smelt_iron": return smeltIron(action.count);
    case "hunt_food": return huntFood();
    case "explore": return explore();
    case "eat": {
      const item = bot.inventory.items().find((candidate) => candidate.name === action.item);
      if (!item) throw new Error(`Alimento não encontrado: ${action.item}`);
      await bot.equip(item, "hand");
      await bot.consume();
      return;
    }
    default: throw new Error(`Ação não reconhecida: ${action.name}`);
  }
}

function timeoutFor(actionName) {
  if (actionName === "smelt_iron") return 100000;
  if (actionName === "collect_wood" || actionName === "collect_stone" || actionName === "collect_iron" || actionName === "collect_coal") return 60000;
  if (actionName === "hunt_food") return 25000;
  if (actionName === "explore") return 45000;
  return 20000;
}

async function cancelAction(actionName) {
  cancelCurrentAction = true;
  bot.pathfinder.setGoal(null);
  if (actionName.startsWith("collect_") || actionName === "hunt_food") {
    try { await bot.collectBlock.cancelTask(); } catch { /* cancellation is best effort */ }
  }
}

async function runAction(action) {
  if (actionBusy) {
    emit("action_busy", { action: action.name });
    return;
  }
  actionBusy = true;
  cancelCurrentAction = false;
  currentActionName = action.name;
  emit("action_start", { action: action.name, item: action.item || "" });
  const work = executeAction(action).then(
    () => ({ status: "done" }),
    (error) => ({ status: "error", error }),
  );
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(() => resolve({ status: "timeout" }), timeoutFor(action.name));
  });
  const result = await Promise.race([work, timeout]);
  clearTimeout(timer);

  if (result.status === "timeout") {
    await cancelAction(action.name);
    const settled = await Promise.race([work.then(() => true), wait(2500).then(() => false)]);
    emit("action_failed", { action: action.name, item: action.item || "", message: "Tempo limite da ação; ela foi cancelada." });
    if (!settled) {
      emit("error", "A ação não parou após o cancelamento; encerrando para impedir sobreposição.");
      bot.quit("Ação não cancelável após timeout.");
      setTimeout(() => process.exit(1), 2000);
      return;
    }
  } else if (result.status === "error") {
    emit("action_failed", { action: action.name, item: action.item || "", message: result.error?.message ?? String(result.error) });
  } else {
    emit("action_done", { action: action.name, item: action.item || "" });
  }
  actionBusy = false;
  currentActionName = "";
}

bot.once("login", () => emit("login", `Conectado como ${username}.`));
bot.once("spawn", () => {
  mcData = require("minecraft-data")(bot.version);
  const movements = new Movements(bot, mcData);
  movements.allowParkour = false;
  movements.allowSprinting = true;
  bot.pathfinder.setMovements(movements);
  bot.collectBlock.movements = movements;
  emit("spawn", "Bot entrou no mundo; planejador de sobrevivência iniciado.");
  makeState();
  setInterval(makeState, 2500).unref();
});
bot.on("kicked", (reason) => emit("kicked", String(reason)));
bot.on("error", (error) => emit("error", error?.message ?? error));
bot.once("end", (reason) => emit("end", reason || "Conexão encerrada."));

const input = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on("line", (line) => {
  try {
    const command = JSON.parse(line);
    if (command.type === "say") {
      const text = typeof command.text === "string" ? command.text.trim() : "";
      if (!text || text.startsWith("/") || text.length > 200 || /[\u0000-\u001f\u007f]/.test(text)) {
        emit("chat_rejected", { message: "Mensagem vazia, longa, com controle ou iniciada por / foi bloqueada." });
      } else if (Date.now() - lastChatAt < 1400) {
        emit("chat_rejected", { message: "Aguarde antes de enviar outra mensagem." });
      } else {
        try {
          bot.chat(text);
          lastChatAt = Date.now();
          emit("chat_sent", { text });
        } catch (error) {
          emit("chat_rejected", { message: error?.message ?? String(error) });
        }
      }
      return;
    }
    if (command.type === "cancel") {
      if (!actionBusy || !currentActionName) {
        emit("action_cancel_ignored", { message: "Não há ação ativa para cancelar." });
      } else {
        void cancelAction(currentActionName).catch((error) => emit("error", error?.message ?? error));
      }
      return;
    }
    if (command.type === "quit") {
      input.close();
      try {
        bot.pathfinder.setGoal(null);
      } catch { /* o bot pode ainda não ter concluído o spawn */ }
      try {
        const cancellation = bot.collectBlock.cancelTask();
        if (cancellation && typeof cancellation.catch === "function") cancellation.catch(() => {});
      } catch { /* encerramento é best effort */ }
      try {
        bot.quit("Fim da sessão do agente.");
      } finally {
        setTimeout(() => process.exit(0), 500);
      }
      return;
    }
    if (command.type === "action" && command.action && typeof command.action.name === "string") {
      void runAction(command.action);
    }
  } catch (error) {
    emit("error", `Comando local inválido: ${error?.message ?? error}`);
  }
});
