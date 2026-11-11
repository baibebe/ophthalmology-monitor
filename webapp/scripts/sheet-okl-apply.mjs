// Применяет план правок ОКЛ из JSON (составляется вручную после проверки цитат).
//
//   node scripts/sheet-okl-apply.mjs ../outputs/okl_discover/plan_round3.json            # dry-run
//   node scripts/sheet-okl-apply.mjs ../outputs/okl_discover/plan_round3.json --apply    # запись
//
// План: { "origin": "...", "yes": [{idx, hint, set?, src?}], "check": [{idx, hint, src?}],
//         "new": [{name, city, region?, type, address?, phones?, instagram?, sure, set?, src}] }
// yes: «Да» только при пустом статусе (снимает «ПРОВЕРИТЬ»); check: пометка «ПРОВЕРИТЬ» при пустом статусе;
// set: только пустые ячейки; new: индекс max+1, пропуск при совпадении названия+города или Instagram. Идемпотентно.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const planPath = process.argv.find((a) => a.endsWith(".json"));
if (!planPath) throw new Error("Укажите путь к плану .json");
const plan = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), planPath), "utf8"));
const apply = process.argv.includes("--apply");
const CHECK = "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.";
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();

const auth = new google.auth.JWT({ email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL, key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"), scopes: ["https://www.googleapis.com/auth/spreadsheets"] });
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values;
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };

const [h, ...rows] = await read("Клиника");
const cols = h.map((x) => String(x).trim());
const at = (n) => { const i = cols.indexOf(n); if (i < 0) throw new Error(`Нет колонки «${n}»`); return i; };
const cell = (r, n) => String(r[at(n)] ?? "").trim();
const [sh, ...srows] = await read("Источники");
const scols = sh.map((x) => String(x).trim());
const sAt = (n) => scols.indexOf(n);
const have = new Set(srows.map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));

const updates = [], newSrc = [], appended = [], log = [], errors = [];
const put = (i, col, v) => { updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] }); rows[i][at(col)] = v; };
const find = (idx, hint) => {
  const i = rows.findIndex((r) => cell(r, "Индекс") === String(idx));
  if (i < 0 || !cell(rows[i], "Клиника").includes(hint)) { errors.push(`${idx}: не совпало с «${hint}»`); return -1; }
  return i;
};
const addSource = (idx, row, url) => {
  if (!url || have.has(`${idx}|${url}`)) return;
  have.add(`${idx}|${url}`);
  const s = new Array(scols.length).fill("");
  s[sAt("Индекс клиники")] = idx; s[sAt("Клиника")] = cell(row, "Клиника"); s[sAt("Город")] = cell(row, "Город");
  s[sAt("Адрес")] = cell(row, "Адрес").replace(/\n/g, "; "); s[sAt("URL источника")] = url;
  s[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, ""); s[sAt("Происхождение ссылки")] = plan.origin;
  newSrc.push(s);
};
const fill = (i, set = {}) => { for (const [c, v] of Object.entries(set)) if (v && !cell(rows[i], c)) put(i, c, v); };

for (const y of plan.yes ?? []) {
  const i = find(y.idx, y.hint);
  if (i < 0) continue;
  const st = cell(rows[i], "Ночные линзы");
  if (st && st !== "Да") { log.push(`${y.idx}: статус «${st}», не трогаю`); continue; }
  if (!st) put(i, "Ночные линзы", "Да");
  if (cell(rows[i], "Коментарий").includes(CHECK)) put(i, "Коментарий", cell(rows[i], "Коментарий").replace(CHECK, "").trim());
  fill(i, y.set);
  for (const u of y.src ?? []) addSource(String(y.idx), rows[i], u);
  log.push(`Да: ${y.idx} ${cell(rows[i], "Клиника")} (${cell(rows[i], "Город")})`);
}
for (const c of plan.check ?? []) {
  const i = find(c.idx, c.hint);
  if (i < 0) continue;
  if (cell(rows[i], "Ночные линзы")) { log.push(`${c.idx}: статус уже «${cell(rows[i], "Ночные линзы")}»`); continue; }
  if (!cell(rows[i], "Коментарий").includes(CHECK)) put(i, "Коментарий", [cell(rows[i], "Коментарий"), CHECK].filter(Boolean).join("\n"));
  for (const u of c.src ?? []) addSource(String(c.idx), rows[i], u);
  log.push(`ПРОВЕРИТЬ: ${c.idx} ${cell(rows[i], "Клиника")} (${cell(rows[i], "Город")})`);
}
const regionOf = (city) => {
  const c = {};
  for (const r of rows) if (norm(cell(r, "Город")) === norm(city) && cell(r, "Область")) c[cell(r, "Область")] = (c[cell(r, "Область")] ?? 0) + 1;
  return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
};
let next = Math.max(...rows.map((r) => Number(cell(r, "Индекс"))).filter(Number.isFinite)) + 1;
for (const n of plan.new ?? []) {
  if (rows.some((r) => (norm(cell(r, "Клиника")) === norm(n.name) && norm(cell(r, "Город")) === norm(n.city)) || (n.instagram && cell(r, "Instagram") === n.instagram))) { log.push(`уже в таблице: ${n.name} (${n.city})`); continue; }
  const row = new Array(cols.length).fill("");
  const idx = String(next++);
  const set = { "Индекс": idx, "Клиника": n.name, "Область": n.region || regionOf(n.city), "Город": n.city, "Адрес": n.address, "Тип учреждения": n.type,
    "Контакты": n.phones ? `Телефоны: ${n.phones}` : "", "Instagram": n.instagram, "Ночные линзы": n.sure ? "Да" : "", "Коментарий": n.sure ? "" : CHECK, ...(n.set ?? {}) };
  for (const [c, v] of Object.entries(set)) if (v) row[at(c)] = v;
  rows.push(row); appended.push(row);
  for (const u of n.src ?? []) addSource(idx, row, u);
  log.push(`новая (${n.sure ? "Да" : "ПРОВЕРИТЬ"}): ${idx} ${n.name} (${n.city}, ${row[at("Область")] || "область?"})`);
}

console.log(log.map((x) => " - " + x).join("\n"));
console.log(`Правок ячеек: ${updates.length}; новых строк: ${appended.length}; новых источников: ${newSrc.length}`);
if (errors.length) console.log("ОШИБКИ:\n - " + errors.join("\n - "));
if (!apply) { console.log("\nDry-run: таблица не изменена."); process.exit(0); }
if (errors.length) process.exit(1);
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (appended.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Клиника'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: appended } });
if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
console.log("\nГотово.");
