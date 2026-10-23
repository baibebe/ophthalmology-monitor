// Приводит названия городов к актуальным (Капчагай -> Конаев и т.п.) и объединяет получившиеся дубли.
//
//   node scripts/sheet-fix-city.mjs            # dry-run
//   node scripts/sheet-fix-city.mjs --apply    # запись
//
// Правила (AGENTS.md): одна организация в одном городе = одна запись; данные дубля переносятся в ПЕРВУЮ запись
// (адреса, телефоны, комментарии и ссылки сохраняются, пустые ячейки заполняются, существующие не перезаписываются);
// в «Источниках» ссылки на индекс дубля перенаправляются на первую запись; индексы не перенумеровываются.
// Дубли ищутся только среди строк, переименованных этим скриптом.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const ALIASES = { "капчагай": "Конаев", "капшагай": "Конаев", "нур султан": "Астана", "нурсултан": "Астана" };
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const baseName = (s) => norm(String(s).split(",")[0]);
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const digits = (s) => String(s).replace(/\D/g, "").slice(-10);

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values;

const [header, ...rows] = await read("Клиника");
const cols = header.map((h) => String(h).trim());
const at = (n) => cols.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();
const data = rows.map((r, i) => ({ i, r: [...r] }));

// 1. Переименование
const renamed = [];
for (const d of data) {
  const canon = ALIASES[norm(cell(d.r, "Город"))];
  if (canon) { renamed.push({ ...d, oldCity: cell(d.r, "Город"), canon }); }
}

// 2. Дубли: переименованная строка + строка уже в целевом городе с тем же названием организации
const updates = [];
const put = (i, col, v) => updates.push({ range: `'${TAB()}'!${colLetter(at(col))}${i + 2}`, values: [[v]] });
function TAB() { return "Клиника"; }
const merges = []; // {dup, first}
for (const m of renamed) {
  const first = data.find((d) => d.i !== m.i && norm(cell(d.r, "Город")) === norm(m.canon) && baseName(cell(d.r, "Клиника")) === baseName(cell(m.r, "Клиника")) && Number(cell(d.r, "Индекс")) < Number(cell(m.r, "Индекс")));
  if (first) merges.push({ dup: m, first });
}
const mergedDupIdx = new Set(merges.map((x) => x.dup.i));

for (const m of renamed) if (!mergedDupIdx.has(m.i)) put(m.i, "Город", m.canon);

const lines = (s) => String(s).split("\n").map((x) => x.trim()).filter(Boolean);
const report = [];
const extraSources = []; // новые строки для листа «Источники»
for (const { dup, first } of merges) {
  const f = first.r, d = dup.r;
  const note = [];
  for (const col of cols) {
    if (["Индекс", "Клиника", "Город", "Коментарий", "2GIS"].includes(col)) continue;
    const dv = cell(d, col), fv = cell(f, col);
    if (!dv) continue;
    if (!fv) { put(first.i, col, dv); f[at(col)] = dv; note.push(`${col}: заполнено`); continue; }
    if (col === "Адрес" || col === "Контакты") {
      const have = lines(fv);
      const add = lines(dv).filter((l) => !have.some((h) => norm(h) === norm(l) || (col === "Контакты" && digits(h) && digits(h) === digits(l)) || norm(h).includes(norm(l))));
      if (add.length) { const v = [...have, ...add].join("\n"); put(first.i, col, v); f[at(col)] = v; note.push(`${col}: +${add.length}`); }
    }
  }
  // Комментарий: только пометка об объединении. Источники (ссылки, комментарий ресерча дубля) в комментарий не пишутся —
  // ссылки уходят на лист «Источники» (extraSources ниже).
  const mark = `Объединено с индексом ${cell(d, "Индекс")} («${cell(d, "Клиника")}», ранее город «${dup.oldCity}»).`;
  if (!cell(f, "Коментарий").includes(`Объединено с индексом ${cell(d, "Индекс")}`)) {
    put(first.i, "Коментарий", [cell(f, "Коментарий"), mark].filter(Boolean).join("\n"));
  }
  if (!cell(f, "2GIS") && cell(d, "2GIS")) put(first.i, "2GIS", cell(d, "2GIS"));
  else if (cell(d, "2GIS") && cell(d, "2GIS") !== cell(f, "2GIS")) {
    extraSources.push({ idx: cell(f, "Индекс"), name: cell(f, "Клиника"), city: dup.canon, address: cell(f, "Адрес").replace(/\n/g, "; "), url: cell(d, "2GIS"), origin: `2GIS, карточка объединённой записи ${cell(d, "Индекс")}` });
  }
  report.push(`${cell(d, "Индекс")} «${cell(d, "Клиника")}» -> ${cell(f, "Индекс")} «${cell(f, "Клиника")}» (${note.join("; ") || "новых полей нет"})`);
}

// 3. Ссылки в «Источники» (Индекс клиники): дубль -> первая запись
const remap = new Map(merges.map((x) => [cell(x.dup.r, "Индекс"), x.first]));
const renamedIdx = new Map(renamed.filter((m) => !mergedDupIdx.has(m.i)).map((m) => [cell(m.r, "Индекс"), m.canon]));
const [sh, ...srows] = await read("Источники");
const scols = sh.map((h) => String(h).trim());
const sAt = (n) => scols.indexOf(n);
const sIdx = sAt("Индекс клиники");
const srcUpdates = [];
const sput = (i, col, v) => srcUpdates.push({ range: `'Источники'!${colLetter(sAt(col))}${i + 2}`, values: [[v]] });
srows.forEach((r, i) => {
  const id = String(r[sIdx] ?? "").trim();
  const f = remap.get(id);
  if (f) { // строка дубля -> первая запись
    sput(i, "Индекс клиники", cell(f.r, "Индекс")); sput(i, "Клиника", cell(f.r, "Клиника")); sput(i, "Город", cell(f.r, "Город"));
  } else if (renamedIdx.has(id)) sput(i, "Город", renamedIdx.get(id));
});
// новые источники (без дублей по индексу+URL)
const haveSrc = new Set(srows.map((r) => {
  const id = String(r[sIdx] ?? "").trim();
  return `${remap.has(id) ? cell(remap.get(id).r, "Индекс") : id}|${String(r[sAt("URL источника")] ?? "").trim()}`; // с учётом перенаправления
}));
const newSrcRows = extraSources.filter((s) => !haveSrc.has(`${s.idx}|${s.url}`)).map((s) => {
  const row = new Array(scols.length).fill("");
  row[sIdx] = s.idx; row[sAt("Клиника")] = s.name; row[sAt("Город")] = s.city; row[sAt("Адрес")] = s.address;
  row[sAt("URL источника")] = s.url; row[sAt("Домен")] = new URL(s.url).hostname.replace(/^www\./, ""); row[sAt("Происхождение ссылки")] = s.origin;
  return row;
});

// 4. Врачи: проверка ссылок на дубли
const [dh, ...drows] = await read("Врачи");
const dIdx = dh.map((h) => String(h).trim()).indexOf("Индекс клиники");
const docRefs = drows.filter((r) => remap.has(String(r[dIdx] ?? "").trim())).length;

console.log(`Переименовать город: ${renamed.length - merges.length} (${renamed.filter((m) => !mergedDupIdx.has(m.i)).map((m) => `${cell(m.r, "Индекс")} ${cell(m.r, "Клиника")}: ${m.oldCity} -> ${m.canon}`).join("; ")})`);
console.log(`Объединить дубли: ${merges.length}\n   - ${report.join("\n   - ")}`);
console.log(`Правок на листе «Источники» (индекс/клиника/город): ${srcUpdates.length}; новых строк источников: ${newSrcRows.length}${newSrcRows.length ? " (" + newSrcRows.map((r) => r[sAt("URL источника")]).join(", ") + ")" : ""}; ссылок в «Врачи» на дубли: ${docRefs}`);
if (docRefs) { console.log("Есть врачи, привязанные к дублю — остановка (перенос не реализован)."); process.exit(1); }
if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }

await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: [...updates, ...srcUpdates] } });
if (newSrcRows.length) {
  await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrcRows } });
}
// удаление строк-дублей (снизу вверх)
const meta = await sheets.spreadsheets.get({ spreadsheetId, fields: "sheets.properties(sheetId,title)" });
const sheetId = meta.data.sheets.find((s) => s.properties.title === "Клиника").properties.sheetId;
const requests = [...mergedDupIdx].sort((a, b) => b - a).map((i) => ({ deleteDimension: { range: { sheetId, dimension: "ROWS", startIndex: i + 1, endIndex: i + 2 } } }));
if (requests.length) await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });
console.log("\nГотово: города исправлены, дубли объединены.");
