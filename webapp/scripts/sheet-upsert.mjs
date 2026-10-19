// Добавляет/дополняет клиники на листе «Клиника» из outputs/osm_clinics.json (результат research/osm_collect.py).
//
//   node scripts/sheet-upsert.mjs ../outputs/osm_clinics.json            # dry-run: только отчёт
//   node scripts/sheet-upsert.mjs ../outputs/osm_clinics.json --apply    # запись в таблицу
//
// Правила (AGENTS.md): существующие значения не перезаписываются (заполняются только пустые ячейки);
// индексы очереди не меняются, новые строки получают max(Индекс)+1; Astana Vision / vision.kz пропускаются;
// происхождение данных сохраняется в «Коментарий».
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const file = process.argv[2];
const apply = process.argv.includes("--apply");
if (!file) throw new Error("Укажите путь к osm_clinics.json");

const TAB = process.env.CLINICS_TAB || "Клиника";
const NEW_COLUMNS = ["Instagram", "2GIS", "ЛКЗ", "Катаракта"];
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const isBlank = (v) => !String(v ?? "").trim() || /^нет данных$/i.test(String(v).trim());

const records = JSON.parse(fs.readFileSync(file, "utf8")).filter((r) => !/astana\s*vision|vision\.kz/i.test(`${r["Название клиники / оптики"]} ${r["Сайт"]}`));

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;

const { data } = await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${TAB}'` });
const [header, ...rows] = data.values ?? [];
const cols = header.map((h) => String(h).trim());
const missingCols = NEW_COLUMNS.filter((c) => !cols.includes(c));
const allCols = [...cols, ...missingCols];
const at = (name) => allCols.indexOf(name);

const byKey = new Map();
rows.forEach((r, i) => byKey.set(`${norm(r[at("Клиника")])}|${norm(r[at("Город")])}`, i));
const maxIndex = Math.max(-1, ...rows.map((r) => Number(r[at("Индекс")])).filter(Number.isFinite));

const updates = []; // {range, value}
const appended = [];
let nextIndex = maxIndex + 1;
let filled = 0;

const fieldsOf = (r) => ({
  "Область": r["Регион / Область"],
  "Город": r["Город / Населенный пункт"],
  "Адрес": r["Адрес"],
  "Тип учреждения": r["Тип учреждения"],
  "Контакты": r["Контакты / Телефон"] === "Нет данных" ? "" : `Телефоны: ${r["Контакты / Телефон"]}`,
  "Ночные линзы": r["Ночные линзы"] === "Да" ? "Да" : "",
  "ЛКЗ": r["ЛКЗ"] === "Да" ? "Да" : "",
  "Катаракта": r["Катаракта"] === "Да" ? "Да" : "",
  "Instagram": r["Ссылка Instagram"],
  "2GIS": r["Ссылка 2GIS"],
});

for (const r of records) {
  const f = fieldsOf(r);
  const key = `${norm(r["Название клиники / оптики"])}|${norm(r["Город / Населенный пункт"])}`;
  const rowIdx = byKey.get(key);
  if (rowIdx !== undefined) {
    // существующая клиника: заполняем только пустые ячейки
    for (const [name, value] of Object.entries(f)) {
      if (!value || isBlank(value) || name === "Область" || name === "Город") continue;
      const c = at(name);
      if (c < 0 || !isBlank(rows[rowIdx][c])) continue;
      updates.push({ range: `'${TAB}'!${colLetter(c)}${rowIdx + 2}`, values: [[value]] });
      filled++;
    }
  } else {
    const row = new Array(allCols.length).fill("");
    row[at("Индекс")] = String(nextIndex++);
    row[at("Клиника")] = r["Название клиники / оптики"];
    for (const [name, value] of Object.entries(f)) if (at(name) >= 0 && !isBlank(value)) row[at(name)] = value;
    const origin = `Источник: OpenStreetMap ${r["Источник (OSM)"]}`.trim();
    const ci = cols.findIndex((c) => /^ко+м+ентарий$/i.test(c));
    if (ci >= 0) row[ci] = origin;
    appended.push(row);
    byKey.set(key, rows.length + appended.length - 1); // защита от дублей внутри запуска
  }
}

console.log(`Записей OSM: ${records.length}`);
console.log(`Новых колонок на листе: ${missingCols.join(", ") || "нет"}`);
console.log(`Дополнить пустых ячеек у существующих клиник: ${filled}`);
console.log(`Добавить новых клиник: ${appended.length}${appended.length ? ` (индексы ${maxIndex + 1}–${nextIndex - 1})` : ""}`);
if (!apply) {
  console.log("Dry-run: таблица не изменена. Для записи добавьте --apply");
  process.exit(0);
}

if (missingCols.length) {
  await sheets.spreadsheets.values.update({
    spreadsheetId,
    range: `'${TAB}'!${colLetter(cols.length)}1`,
    valueInputOption: "RAW",
    requestBody: { values: [missingCols] },
  });
}
if (updates.length) {
  await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
}
if (appended.length) {
  await sheets.spreadsheets.values.append({
    spreadsheetId,
    range: `'${TAB}'!A:A`,
    valueInputOption: "RAW",
    insertDataOption: "INSERT_ROWS",
    requestBody: { values: appended },
  });
}
console.log("Готово: таблица обновлена.");
