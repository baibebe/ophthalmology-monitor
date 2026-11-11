// Исправления после проверки оригиналов источников (10.11.2026, outputs/okl_discover/verify*.txt).
//
//   node scripts/sheet-okl-verify-fix.mjs            # dry-run
//   node scripts/sheet-okl-verify-fix.mjs --apply    # запись
//
// «Да», поставленные sheet-okl-enrich.mjs и не подтверждённые полным текстом оригинала, -> пусто + «ПРОВЕРИТЬ».
// Удаляет ошибочно вписанную цену и битую ссылку на листе «Источники». Идемпотентно.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const CHECK = "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.";
const DOWNGRADE = {
  "709": "Актобе Оптика", "74": "Astra med", "827": "Оптик А", "341": "Медионика", "517": "KOZIM", "419": "Жан-ер",
  "270": "Диацент", "783": "Niko", "876": "New Eye", "885": "Ortolinza", "887": "Шурбаева", "890": "VISUSA", "893": "VR Vision",
};
const CLEAR = { "74": ["Цена ночных линз", "Ортокератология (ночные линзы) от 180 000 ₸/год"] };
const ADD_SOURCE = { "557": "https://actualoptic.kz/podbor-ortokeratologicheskih-linz", "601": "https://alexoptika.kz/uslugi/kontaktnye-linzy" };
const ORIGIN = "Поиск ОКЛ: проверено по оригиналу страницы, 10.11.2026";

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
const at = (n) => cols.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();
const [sh, ...srows] = await read("Источники");
const scols = sh.map((x) => String(x).trim());
const sAt = (n) => scols.indexOf(n);

const updates = [], log = [], errors = [], newSrc = [];
const put = (i, col, v) => updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] });
const find = (idx, hint) => {
  const i = rows.findIndex((r) => cell(r, "Индекс") === idx);
  if (i < 0 || !cell(rows[i], "Клиника").includes(hint)) { errors.push(`${idx}: не совпало с «${hint}»`); return -1; }
  return i;
};

for (const [idx, hint] of Object.entries(DOWNGRADE)) {
  const i = find(idx, hint);
  if (i < 0) continue;
  if (cell(rows[i], "Ночные линзы") === "Да") put(i, "Ночные линзы", "");
  if (!cell(rows[i], "Коментарий").includes(CHECK)) put(i, "Коментарий", [cell(rows[i], "Коментарий"), CHECK].filter(Boolean).join("\n"));
  log.push(`${idx} ${cell(rows[i], "Клиника")} (${cell(rows[i], "Город")}): Да -> ПРОВЕРИТЬ`);
}
for (const [idx, [col, val]] of Object.entries(CLEAR)) {
  const i = rows.findIndex((r) => cell(r, "Индекс") === idx);
  if (i >= 0 && cell(rows[i], col) === val) { put(i, col, ""); log.push(`${idx}: очищено «${col}»`); }
}
const have = new Set(srows.map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));
for (const [idx, url] of Object.entries(ADD_SOURCE)) {
  const i = rows.findIndex((r) => cell(r, "Индекс") === idx);
  if (i < 0 || have.has(`${idx}|${url}`)) continue;
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = idx; row[sAt("Клиника")] = cell(rows[i], "Клиника"); row[sAt("Город")] = cell(rows[i], "Город");
  row[sAt("Адрес")] = cell(rows[i], "Адрес").replace(/\n/g, "; "); row[sAt("URL источника")] = url;
  row[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, ""); row[sAt("Происхождение ссылки")] = ORIGIN;
  newSrc.push(row); log.push(`${idx}: источник ${url}`);
}
// битые (обрезанные) ссылки, добавленные 10.11.2026
const bad = srows.map((r, k) => ({ k, url: String(r[sAt("URL источника")] ?? "").trim(), origin: String(r[sAt("Происхождение ссылки")] ?? "") }))
  .filter((x) => x.origin.includes("10.11.2026") && /^https?:\/\/[^/.]*$/.test(x.url));
for (const b of bad) log.push(`удалить битую ссылку «${b.url}» (строка ${b.k + 2} листа «Источники»)`);

console.log(log.map((x) => " - " + x).join("\n"));
if (errors.length) console.log("ОШИБКИ:\n - " + errors.join("\n - "));
if (!apply) { console.log("\nDry-run: таблица не изменена."); process.exit(0); }
if (errors.length) process.exit(1);
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
if (bad.length) {
  const meta = await sheets.spreadsheets.get({ spreadsheetId, fields: "sheets.properties(sheetId,title)" });
  const sheetId = meta.data.sheets.find((s) => s.properties.title === "Источники").properties.sheetId;
  const requests = bad.sort((a, b) => b.k - a.k).map((b) => ({ deleteDimension: { range: { sheetId, dimension: "ROWS", startIndex: b.k + 1, endIndex: b.k + 2 } } }));
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });
}
console.log("\nГотово.");
