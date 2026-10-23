// Решения по спорным организациям поиска по ОКЛ (после ручной проверки источников).
//
//   node scripts/sheet-okl-review.mjs            # dry-run
//   node scripts/sheet-okl-review.mjs --apply    # запись
//
//  871 ОКО (Шымкент)             -> Ночные линзы = Да (профиль Instagram), пометка «ПРОВЕРИТЬ» снимается
//  872 Медик Сервис              -> город исправлен Тараз -> Шымкент (сайт medserv.kz: мкр. Восток, 32), Да
//  874 Eye Institute (Шымкент)   -> это КазНИИ глазных болезней = запись 537: объединяется, Да; строка 874 удаляется
//  107, 167 Достар Мед           -> Да (по решению владельца базы; в посте город не указан)
//  873 Оптика Народная (Рудный)  -> без изменений, остаётся «ПРОВЕРИТЬ»
// Источники — только на лист «Источники». Идемпотентно.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const CHECK = "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.";
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const digits = (s) => String(s).replace(/\D/g, "").slice(-10);
const lines = (s) => String(s).split("\n").map((x) => x.trim()).filter(Boolean);

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values;

const [h, ...rows] = await read("Клиника");
const cols = h.map((x) => String(x).trim());
const at = (n) => cols.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();
const byIdx = (idx) => { const i = rows.findIndex((r) => cell(r, "Индекс") === idx); if (i < 0) throw new Error(`Индекс ${idx} не найден`); return i; };
const [sh, ...srows] = await read("Источники");
const scols = sh.map((x) => String(x).trim());
const sAt = (n) => scols.indexOf(n);
const sKey = (idx, url) => `${idx}|${url}`;
const haveSrc = new Set(srows.map((r) => sKey(String(r[sAt("Индекс клиники")] ?? "").trim(), String(r[sAt("URL источника")] ?? "").trim())));

const updates = [], srcUpdates = [], newSrc = [], log = [];
const put = (i, col, v) => { if (cell(rows[i], col) !== v) { updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] }); rows[i][at(col)] = v; return true; } return false; };
const addLines = (i, col, items, same) => {
  const have = lines(cell(rows[i], col));
  const add = items.filter((x) => !have.some((y) => same(y, x)));
  if (add.length) put(i, col, [...have, ...add].join("\n"));
  return add.length;
};
const addSource = (idx, i, url, origin) => {
  if (haveSrc.has(sKey(idx, url))) return;
  haveSrc.add(sKey(idx, url));
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = idx; row[sAt("Клиника")] = cell(rows[i], "Клиника"); row[sAt("Город")] = cell(rows[i], "Город");
  row[sAt("Адрес")] = cell(rows[i], "Адрес").replace(/\n/g, "; "); row[sAt("URL источника")] = url;
  row[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, ""); row[sAt("Происхождение ссылки")] = origin;
  newSrc.push(row);
};
const markYes = (i) => put(i, "Ночные линзы", "Да");
const clearCheck = (i) => { if (cell(rows[i], "Коментарий") === CHECK) put(i, "Коментарий", ""); };
const ORIGIN = "Поиск по ОКЛ (пост Instagram / сайт организации)";

// 871 ОКО
{ const i = byIdx("871"); markYes(i); clearCheck(i); log.push("871 ОКО: Да"); }

// 872 Медик Сервис: Тараз -> Шымкент
{
  const i = byIdx("872");
  const shymkentRegion = rows.find((r) => cell(r, "Город") === "Шымкент" && cell(r, "Область"))?.[at("Область")] ?? "г. Шымкент";
  put(i, "Город", "Шымкент"); put(i, "Область", shymkentRegion);
  put(i, "Адрес", "мкр. Восток, 32");
  addLines(i, "Контакты", ["Телефоны: +7 701 914 88 95", "Телефоны: 8 (7252) 49-90-82", "Телефоны: 8 (7252) 39-25-71"], (a, b) => digits(a) === digits(b));
  markYes(i); clearCheck(i);
  addSource("872", i, "https://medserv.kz/%d0%b3%d0%bb%d0%b0%d0%b2%d0%bd%d0%b0%d1%8f/%d0%be%d1%80%d1%82%d0%be%d0%ba%d0%b5%d1%80%d0%b0%d1%82%d0%be%d0%bb%d0%be%d0%b3%d0%b8%d1%87%d0%b5%d1%81%d0%ba%d0%b8%d0%b5-%d0%bb%d0%b8%d0%bd%d0%b7%d1%8b/", "Сайт организации (medserv.kz), услуга «Ортокератологические линзы»");
  srows.forEach((r, k) => { if (String(r[sAt("Индекс клиники")] ?? "").trim() === "872" && String(r[sAt("Город")] ?? "").trim() !== "Шымкент") srcUpdates.push({ range: `'Источники'!${colLetter(sAt("Город"))}${k + 2}`, values: [["Шымкент"]] }); });
  log.push("872 Медик Сервис: город Тараз -> Шымкент, Да");
}

// 874 -> 537 (КазНИИ глазных болезней, Шымкент)
let deleteRow = null;
{
  const first = byIdx("537"), dup = rows.findIndex((r) => cell(r, "Индекс") === "874");
  if (dup >= 0) {
    markYes(first);
    addLines(first, "Адрес", ["улица Аргынбекова, 54"], (a, b) => a.toLowerCase().includes(b.toLowerCase()));
    addLines(first, "Контакты", ["Телефоны: +7 (7252) 60 67 71", "Телефоны: +7 (700) 075 07 75"], (a, b) => digits(a) === digits(b));
    srows.forEach((r, k) => {
      if (String(r[sAt("Индекс клиники")] ?? "").trim() === "874") {
        for (const [c, v] of [["Индекс клиники", "537"], ["Клиника", cell(rows[first], "Клиника")], ["Город", "Шымкент"]]) srcUpdates.push({ range: `'Источники'!${colLetter(sAt(c))}${k + 2}`, values: [[v]] });
        haveSrc.add(sKey("537", String(r[sAt("URL источника")] ?? "").trim()));
      }
    });
    addSource("537", first, "https://shymkent.eyeinst.kz/services/nochnyye-linzy-dlya-uluchsheniya-zreniya", "Сайт организации (shymkent.eyeinst.kz), услуга «Ночные линзы для улучшения зрения»");
    if (!cell(rows[first], "Коментарий").includes("Объединено с индексом 874")) put(first, "Коментарий", [cell(rows[first], "Коментарий"), "Объединено с индексом 874 («Eye Institute», тот же КазНИИ глазных болезней, Шымкент)."].filter(Boolean).join("\n"));
    deleteRow = dup;
    log.push("874 Eye Institute -> объединено в 537 КазНИИ глазных болезней (Шымкент), Да");
  }
}

// Достар Мед: обе записи
for (const idx of ["107", "167"]) {
  const i = byIdx(idx);
  markYes(i);
  addSource(idx, i, "https://www.instagram.com/reel/DVP8z0ACPVa", "Поиск по ОКЛ (пост Instagram без указания города; решение владельца базы)");
  log.push(`${idx} Достар Мед (${cell(rows[i], "Город")}): Да`);
}

console.log(`Правок в «Клиника»: ${updates.length}; правок в «Источники»: ${srcUpdates.length}; новых строк источников: ${newSrc.length}; удалить строку: ${deleteRow !== null ? "874" : "нет"}`);
console.log("   - " + log.join("\n   - "));
if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }

if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
const data = [...updates, ...srcUpdates];
if (data.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data } });
if (deleteRow !== null) {
  const meta = await sheets.spreadsheets.get({ spreadsheetId, fields: "sheets.properties(sheetId,title)" });
  const sheetId = meta.data.sheets.find((s) => s.properties.title === "Клиника").properties.sheetId;
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests: [{ deleteDimension: { range: { sheetId, dimension: "ROWS", startIndex: deleteRow + 1, endIndex: deleteRow + 2 } } }] } });
}
console.log("\nГотово.");
