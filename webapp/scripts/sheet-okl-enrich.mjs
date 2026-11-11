// Записывает проверенные решения по ОКЛ (outputs/okl_discover/final.json, см. research/okl_curate.py) в таблицу.
//
//   node scripts/sheet-okl-enrich.mjs            # dry-run
//   node scripts/sheet-okl-enrich.mjs --apply    # запись
//
// Правила: только клиники с пустым статусом ОКЛ; заполняются только пустые ячейки; «Нет» не ставится.
// yes -> «Ночные линзы» = Да; check -> строка «ПРОВЕРИТЬ» в «Коментарий»; new -> новая строка (индекс max+1).
// Строка ищется по «Индексу» и сверяется по названию и городу. Источники — на лист «Источники». Идемпотентно.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
const webapp = path.resolve(import.meta.dirname, "..");
loadEnvConfig(webapp);

const apply = process.argv.includes("--apply");
const CHECK = "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.";
const ORIGIN = "Поиск ОКЛ «сначала услуга» (Tavily + Gemini, цитата проверена), 10.11.2026";
const decisions = JSON.parse(fs.readFileSync(path.resolve(webapp, "../outputs/okl_discover/final.json"), "utf8"));
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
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

const updates = [], newSrc = [], appended = [], errors = [], log = { yes: [], check: [], details: [], newYes: [], newCheck: [], skipped: [] };
const put = (i, col, v) => { updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] }); rows[i][at(col)] = v; };
const addComment = (row, text, i) => {
  const cur = String(row[at("Коментарий")] ?? "").trim();
  if (cur.includes(text)) return false;
  const v = [cur, text].filter(Boolean).join("\n");
  if (i === undefined) row[at("Коментарий")] = v; else put(i, "Коментарий", v);
  return true;
};
const addSource = (idx, name, city, address, url) => {
  if (have.has(`${idx}|${url}`)) return;
  have.add(`${idx}|${url}`);
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = idx; row[sAt("Клиника")] = name; row[sAt("Город")] = city;
  row[sAt("Адрес")] = String(address ?? "").replace(/\n/g, "; "); row[sAt("URL источника")] = url;
  try { row[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, ""); } catch { /* оставить пустым */ }
  row[sAt("Происхождение ссылки")] = ORIGIN;
  newSrc.push(row);
};
const regionOf = (city) => {
  const c = {};
  for (const r of rows) if (norm(cell(r, "Город")) === norm(city) && cell(r, "Область")) c[cell(r, "Область")] = (c[cell(r, "Область")] ?? 0) + 1;
  return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
};

for (const d of decisions.filter((x) => x.action !== "new")) {
  const i = rows.findIndex((r) => cell(r, "Индекс") === d.idx);
  if (i < 0 || cell(rows[i], "Клиника") !== d.clinic || cell(rows[i], "Город") !== d.city) { errors.push(`${d.idx}: строка не совпала с «${d.clinic}», ${d.city}`); continue; }
  if (cell(rows[i], "Ночные линзы")) { log.skipped.push(`${d.idx} ${d.clinic}: статус уже «${cell(rows[i], "Ночные линзы")}»`); continue; }
  const label = `${d.idx} ${d.clinic} (${d.city})`;
  if (d.action === "yes") {
    put(i, "Ночные линзы", "Да");
    if (cell(rows[i], "Коментарий").includes(CHECK)) put(i, "Коментарий", cell(rows[i], "Коментарий").replace(CHECK, "").trim());
    log.yes.push(label);
    for (const [col, v] of Object.entries(d.set ?? {})) if (!cell(rows[i], col)) { put(i, col, v); log.details.push(`${d.idx} ${col}`); }
  } else if (addComment(rows[i], CHECK, i)) log.check.push(label);
  else log.skipped.push(`${label}: пометка уже есть`);
  for (const url of d.sources) addSource(d.idx, cell(rows[i], "Клиника"), cell(rows[i], "Город"), cell(rows[i], "Адрес"), url);
}

let next = Math.max(...rows.map((r) => Number(cell(r, "Индекс"))).filter(Number.isFinite)) + 1;
for (const n of decisions.filter((x) => x.action === "new")) {
  if (rows.some((r) => norm(cell(r, "Клиника")) === norm(n.name) && norm(cell(r, "Город")) === norm(n.city))) { log.skipped.push(`${n.name} (${n.city}) уже в таблице`); continue; }
  const row = new Array(cols.length).fill("");
  const set = (c, v) => { if (v) row[at(c)] = v; };
  const idx = String(next++);
  set("Индекс", idx); set("Клиника", n.name); set("Область", n.region || regionOf(n.city)); set("Город", n.city); set("Адрес", n.address);
  set("Тип учреждения", n.type); set("Контакты", n.phones ? `Телефоны: ${n.phones}` : "");
  const ig = String(n.instagram ?? "").replace(/^@/, "");
  set("Instagram", ig ? (ig.includes("instagram.com") ? ig : `https://www.instagram.com/${ig}`) : "");
  if (n.sure) set("Ночные линзы", "Да"); else addComment(row, CHECK);
  rows.push(row); appended.push(row);
  for (const url of n.sources) addSource(idx, n.name, n.city, n.address, url);
  (n.sure ? log.newYes : log.newCheck).push(`${idx} ${n.name} (${n.city}, ${row[at("Область")] || "область?"})`);
}

const show = (t, a) => console.log(`${t}: ${a.length}${a.length ? "\n   - " + a.join("\n   - ") : ""}`);
show("Существующие -> «Да»", log.yes);
show("Существующие -> «ПРОВЕРИТЬ»", log.check);
show("Заполнено деталей", log.details);
show("Новые строки, «Да»", log.newYes);
show("Новые строки, «ПРОВЕРИТЬ»", log.newCheck);
show("Пропущено", log.skipped);
show("ОШИБКИ", errors);
console.log(`Правок ячеек: ${updates.length}; новых строк: ${appended.length}; новых источников: ${newSrc.length}`);
if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }
if (errors.length) { console.log("Есть ошибки — запись отменена."); process.exit(1); }
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (appended.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Клиника'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: appended } });
if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
console.log("\nГотово: таблица обновлена.");
