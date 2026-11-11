// Второй раунд ОКЛ (11.11.2026): адресный поиск по 289 клиникам дал подтверждения строкам, оставленным на «ПРОВЕРИТЬ».
//
//   node scripts/sheet-okl-round2.mjs            # dry-run
//   node scripts/sheet-okl-round2.mjs --apply    # запись
//
// Только ячейки, которые сейчас пусты; «Да» — только при пустом статусе. Строка 885 (Ortolinza) — аккаунт ASTRAMED
// Астана (тот же телефон 8 702 361 90 49): источники переносятся на 138, строка удаляется (AGENTS.md: одна организация — одна строка).
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const CHECK = "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.";
const ORIGIN = "Поиск ОКЛ, адресный проход по клинике (11.11.2026), цитата проверена";
const YES = {
  "876": { hint: "New Eye", set: { "Адрес": "ул. Райымбека, 217" }, src: ["https://new-eye.103.kz", "https://www.instagram.com/new_eye_kz"] },
  "879": { hint: "Института Миопии", set: { "Адрес": "ул. Курмангазы, 141", "Бренд": "OK Vision" }, src: ["https://www.instagram.com/p/DT9igrNiG2-", "https://www.instagram.com/reel/DcJWwSXs-jq"] },
  "881": { hint: "Центр охраны зрения #1", set: {}, src: ["https://www.instagram.com/reel/DeL2GNesFEP"] },
  "887": { hint: "Шурбаева", set: {}, src: ["https://www.instagram.com/p/CFECe3_IQsJ"] },
  "880": { hint: "Мекенбаева", set: {}, src: ["https://www.instagram.com/reel/DNdEeEHsyBp"] },
  "891": { hint: "Interteach", set: { "Адрес": "ул. Абая, 279а/1" }, src: ["https://www.instagram.com/reel/DU-D-rPjAG_"] },
  "893": { hint: "VR Vision", set: {}, src: ["https://www.instagram.com/p/DKzacBIoDzR"] },
};
const MERGE = { from: "885", fromHint: "Ortolinza", to: "138", toHint: "ASTRAMED", note: "Объединено с индексом 885 (Instagram @ortolinza — аккаунт ночных линз ASTRAMED, тот же телефон)." };
const NEW = [{ name: "Врач-офтальмолог @dr.anel_alimzhanovna", city: "Алматы", type: "Частный врач", instagram: "https://www.instagram.com/dr.anel_alimzhanovna",
  src: "https://www.instagram.com/reel/C1KZb5XC-lz" }];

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
const have = new Set(srows.map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));

const updates = [], srcUpdates = [], newSrc = [], appended = [], log = [], errors = [];
const put = (i, col, v) => { updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] }); rows[i][at(col)] = v; };
const find = (idx, hint) => {
  const i = rows.findIndex((r) => cell(r, "Индекс") === idx);
  if (i < 0 || !cell(rows[i], "Клиника").includes(hint)) { errors.push(`${idx}: не совпало с «${hint}»`); return -1; }
  return i;
};
const addSource = (idx, i, url) => {
  if (have.has(`${idx}|${url}`)) return;
  have.add(`${idx}|${url}`);
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = idx; row[sAt("Клиника")] = cell(rows[i], "Клиника"); row[sAt("Город")] = cell(rows[i], "Город");
  row[sAt("Адрес")] = cell(rows[i], "Адрес").replace(/\n/g, "; "); row[sAt("URL источника")] = url;
  row[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, ""); row[sAt("Происхождение ссылки")] = ORIGIN;
  newSrc.push(row);
};

for (const [idx, y] of Object.entries(YES)) {
  const i = find(idx, y.hint);
  if (i < 0) continue;
  if (!cell(rows[i], "Ночные линзы")) put(i, "Ночные линзы", "Да");
  else if (cell(rows[i], "Ночные линзы") !== "Да") { log.push(`${idx}: статус «${cell(rows[i], "Ночные линзы")}», не трогаю`); continue; }
  if (cell(rows[i], "Коментарий").includes(CHECK)) put(i, "Коментарий", cell(rows[i], "Коментарий").replace(CHECK, "").trim());
  for (const [c, v] of Object.entries(y.set)) if (!cell(rows[i], c)) put(i, c, v);
  for (const u of y.src) addSource(idx, i, u);
  log.push(`${idx} ${cell(rows[i], "Клиника")} (${cell(rows[i], "Город")}): Да ${Object.keys(y.set).length ? "+ " + Object.keys(y.set).join(", ") : ""}`);
}

let deleteRow = null;
{
  const from = rows.findIndex((r) => cell(r, "Индекс") === MERGE.from);
  const to = find(MERGE.to, MERGE.toHint);
  if (from >= 0 && to >= 0) {
    if (!cell(rows[from], "Клиника").includes(MERGE.fromHint)) errors.push(`${MERGE.from}: не Ortolinza`);
    else {
      srows.forEach((r, k) => {
        if (String(r[sAt("Индекс клиники")] ?? "").trim() !== MERGE.from) return;
        const url = String(r[sAt("URL источника")] ?? "").trim();
        if (have.has(`${MERGE.to}|${url}`)) return;
        have.add(`${MERGE.to}|${url}`);
        for (const [c, v] of [["Индекс клиники", MERGE.to], ["Клиника", cell(rows[to], "Клиника")], ["Город", cell(rows[to], "Город")], ["Адрес", cell(rows[to], "Адрес").replace(/\n/g, "; ")]])
          srcUpdates.push({ range: `'Источники'!${colLetter(sAt(c))}${k + 2}`, values: [[v]] });
      });
      if (!cell(rows[to], "Коментарий").includes(MERGE.note)) put(to, "Коментарий", [cell(rows[to], "Коментарий"), MERGE.note].filter(Boolean).join("\n"));
      deleteRow = from;
      log.push(`885 Ortolinza -> объединено в 138 ASTRAMED (Астана), строка 885 удаляется`);
    }
  }
}

let next = Math.max(...rows.map((r) => Number(cell(r, "Индекс"))).filter(Number.isFinite)) + 1;
for (const n of NEW) {
  if (rows.some((r) => cell(r, "Instagram") === n.instagram)) { log.push(`${n.name}: уже в таблице`); continue; }
  const row = new Array(cols.length).fill("");
  const idx = String(next++);
  for (const [c, v] of [["Индекс", idx], ["Клиника", n.name], ["Область", "г. Алматы"], ["Город", n.city], ["Тип учреждения", n.type], ["Instagram", n.instagram], ["Ночные линзы", "Да"]]) row[at(c)] = v;
  rows.push(row); appended.push(row);
  addSource(idx, rows.length - 1, n.src);
  log.push(`${idx} ${n.name} (${n.city}): новая строка, Да`);
}

console.log(log.map((x) => " - " + x).join("\n"));
console.log(`Правок: ${updates.length}; правок источников: ${srcUpdates.length}; новых источников: ${newSrc.length}; новых строк: ${appended.length}`);
if (errors.length) console.log("ОШИБКИ:\n - " + errors.join("\n - "));
if (!apply) { console.log("\nDry-run: таблица не изменена."); process.exit(0); }
if (errors.length) process.exit(1);
const data = [...updates, ...srcUpdates];
if (data.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data } });
if (appended.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Клиника'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: appended } });
if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
if (deleteRow !== null) {
  const meta = await sheets.spreadsheets.get({ spreadsheetId, fields: "sheets.properties(sheetId,title)" });
  const sheetId = meta.data.sheets.find((s) => s.properties.title === "Клиника").properties.sheetId;
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests: [{ deleteDimension: { range: { sheetId, dimension: "ROWS", startIndex: deleteRow + 1, endIndex: deleteRow + 2 } } }] } });
}
console.log("\nГотово.");
