// Отмечает партнёров по ночным линзам (файл «Рынок ОКЛ», лист «Партн кл апр-окт») на листе «Клиника».
//
//   node scripts/sheet-partners.mjs            # dry-run: только отчёт
//   node scripts/sheet-partners.mjs --apply    # запись
//
// Что делает:
//  - «Ночные линзы» = Да у партнёров (если было пусто или «Нет»; прежнее «Нет» сохраняется в «Коментарий»);
//  - колонка «Партнёр ночных линз» = Да (создаётся при отсутствии);
//  - партнёров, которых нет в таблице, добавляет строками с индексом max+1.
// Объёмы заказов в таблицу НЕ пишутся (комментарий виден всем ролям сайта). Astana Vision (AV) не добавляется.
// Идемпотентно: повторный запуск ничего не меняет.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const TAB = "Клиника";
const FLAG = "Партнёр ночных линз";

// Индекс строки в таблице -> фрагмент названия для контроля (защита от смещения индексов)
const MATCHED = {
  149: "ivi", 99: "oscar", 133: "ozat", 15: "ozat", 160: "азиз", 82: "focus", 168: "astana lens",
  383: "дом оптики", 271: "дом оптики", 326: "el optica", 100: "perfect vision", 122: "ботабеков",
  110: "city", 561: "visus", 124: "рахат", 649: "damu", 48: "koz alemi", 64: "народная", 141: "expert vision",
  156: "prime green", 171: "джуматаев", 342: "народная", 86: "lucy", 204: "ozat", 359: "shyraq",
  560: "visiomed", 138: "astramed",
};
const NEW_ROWS = [
  { name: "Окулус", region: "г. Астана", city: "Астана" },
  { name: "Көз жарығы", region: "Актюбинская область", city: "Актобе" },
  { name: "Оптика Народная", region: "г. Астана", city: "Астана" },
  { name: "Медоптика", region: "г. Алматы", city: "Алматы" },
];

const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;

const { data } = await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${TAB}'` });
const [header, ...rows] = data.values;
const cols = header.map((h) => String(h).trim());
const needFlagCol = !cols.includes(FLAG);
const all = needFlagCol ? [...cols, FLAG] : cols;
const at = (n) => all.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();

const byIndex = new Map(rows.map((r, i) => [cell(r, "Индекс"), i]));
const updates = [];
const report = { setYes: [], conflict: [], alreadyYes: [], flagged: 0, errors: [], added: [], existedNew: [] };
const put = (rowIdx, col, value) => updates.push({ range: `'${TAB}'!${colLetter(at(col))}${rowIdx + 2}`, values: [[value]] });

for (const [idx, hint] of Object.entries(MATCHED)) {
  const i = byIndex.get(idx);
  if (i === undefined) { report.errors.push(`индекс ${idx} не найден`); continue; }
  const r = rows[i];
  const name = cell(r, "Клиника");
  if (!norm(name).includes(norm(hint))) { report.errors.push(`индекс ${idx}: «${name}» не содержит «${hint}» — пропуск`); continue; }
  const lens = cell(r, "Ночные линзы");
  if (/^да(?![\p{L}\d])/iu.test(lens)) report.alreadyYes.push(`${idx} ${name}`);
  else {
    put(i, "Ночные линзы", "Да");
    // Источник (партнёрский список) в комментарий не пишется: партнёры отмечены колонкой «Партнёр ночных линз».
    // В комментарии остаётся только след о перезаписанном значении.
    if (lens) {
      const note = `Ночные линзы: было «${lens}», изменено на «Да» — клиника заказывает у нас линзы.`;
      const c = cell(r, "Коментарий");
      if (!c.includes("изменено на «Да»")) put(i, "Коментарий", c ? `${c}\n${note}` : note);
    }
    (lens ? report.conflict : report.setYes).push(`${idx} ${name}${lens ? ` (было «${lens}»)` : ""}`);
  }
  if (cell(r, FLAG) !== "Да") { put(i, FLAG, "Да"); report.flagged++; }
}

// Новые строки
const maxIndex = Math.max(...rows.map((r) => Number(cell(r, "Индекс"))).filter(Number.isFinite));
let next = maxIndex + 1;
const appended = [];
for (const n of NEW_ROWS) {
  const exists = rows.some((r) => norm(cell(r, "Клиника")) === norm(n.name) && norm(cell(r, "Город")) === norm(n.city));
  if (exists) { report.existedNew.push(`${n.name} (${n.city})`); continue; }
  const row = new Array(all.length).fill("");
  row[at("Индекс")] = String(next++);
  row[at("Клиника")] = n.name;
  row[at("Область")] = n.region;
  row[at("Город")] = n.city;
  row[at("Ночные линзы")] = "Да";
  row[at(FLAG)] = "Да";
  row[at("Коментарий")] = "Тип, адрес и контакты не заполнены — требуется ресерч.";
  appended.push(row);
  report.added.push(`${row[at("Индекс")]} ${n.name} (${n.city})`);
}

const show = (t, a) => console.log(`${t}: ${a.length}${a.length ? "\n   - " + a.join("\n   - ") : ""}`);
show("Уже «Да» (без изменений)", report.alreadyYes);
show("Будет «Да» (было пусто)", report.setYes);
show("Конфликт «Нет» → «Да» (старое значение сохраняется в комментарии)", report.conflict);
show("Новые строки", report.added);
show("Уже были добавлены ранее", report.existedNew);
show("ОШИБКИ", report.errors);
console.log(`Пометок «${FLAG}» к проставлению: ${report.flagged}; новая колонка: ${needFlagCol ? "да" : "нет"}`);

if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }
if (report.errors.length) { console.log("\nЕсть ошибки сопоставления — запись отменена."); process.exit(1); }

if (needFlagCol) {
  await sheets.spreadsheets.values.update({
    spreadsheetId, range: `'${TAB}'!${colLetter(cols.length)}1`, valueInputOption: "RAW", requestBody: { values: [[FLAG]] },
  });
}
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (appended.length) {
  await sheets.spreadsheets.values.append({
    spreadsheetId, range: `'${TAB}'!A:A`, valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: appended },
  });
}
console.log("\nГотово: таблица обновлена.");
