// Вносит в лист «Клиника» организации, найденные поиском по ОКЛ (outputs/okl/found_new.csv, проверено вручную).
//
//   node scripts/sheet-okl-found.mjs            # dry-run
//   node scripts/sheet-okl-found.mjs --apply    # запись
//
// Правила: «Ночные линзы» = Да только при высокой уверенности (источник прямо говорит о подборе/продаже ОКЛ);
// при средней — строка добавляется без отметки, в «Коментарий» пометка «проверить». Существующие значения не
// перезаписываются. Новые строки получают max(Индекс)+1. Источники пишутся на лист «Источники», не в «Коментарий». Идемпотентно.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const TAB = "Клиника";

// existing: обновить существующую строку по индексу (hint — контроль названия)
const EXISTING = [
  { index: "441", hint: "коксумед", price: "230 000 тг", src: "https://www.instagram.com/reel/DA6V6aGiEYE", note: "ортокератологические линзы, диагностика и подбор" },
];
// rows: новые организации. sure=true -> «Ночные линзы» = Да
const NEW = [
  { name: "Көз Жарығы", city: "Семей", type: "Глазная клиника", address: "ул. Сеченова, 1Д", sure: true, src: "https://www.instagram.com/p/DdZNUxoIMZP", note: "филиал; консультация и подбор ортокератологических линз" },
  { name: "Optica Plus", city: "Тараз", type: "Оптика", phones: "8 701 742 99 51", instagram: "https://www.instagram.com/optica.plus.kz", gis: "https://2gis.kz/taraz/geo/70000001063281044", sure: true, src: "https://www.instagram.com/optica.plus.kz", note: "«Ночные линзы» в описании профиля" },
  { name: "GB Linzy", city: "Алматы", type: "", phones: "+7 707 219-47-05", address: "приём только в Алматы; заказ из других городов через WhatsApp", sure: true, src: "https://gb-linzy.kz", note: "подбор и заказ ортокератологических линз; сайт gb-linzy.kz" },
  { name: "ЛОР Центр «Ай-медикус»", city: "Алматы", type: "Медицинский центр", phones: "+7 700 415 8703", address: "ул. Мауленова, 133; мкр Мамыр-7, 19А; ул. Рабат, 46", sure: true, src: "https://ai-medicus.kz/ortokeratologicheskie-linzy", note: "ОК-линзы можно купить в центре (подбор 220 000 тг); филиал в Астане, ул. Конаева 12/2 — по ОКЛ не подтверждён" },
  { name: "ОКО — центр миопии, оптика", city: "Шымкент", type: "Оптика", sure: false, src: "https://www.instagram.com/p/DaxDQtejMw3", note: "в названии профиля «НОЧНЫЕ ЛИНЗЫ»" },
  { name: "Медик Сервис", city: "Тараз", type: "Глазная клиника", address: "Восток, 32", sure: false, src: "https://www.instagram.com/reel/DPvX_jmDJnx", note: "пост о консультации по ночным линзам" },
  { name: "Оптика Народная", city: "Рудный", type: "Медицинская оптика", sure: false, src: "https://www.instagram.com/reel/DYQ8B0fxTfX", note: "филиал сети (@optika_narodnaya.rdn); прямого подтверждения ОКЛ в Рудном нет" },
  { name: "Eye Institute (eyeinst)", city: "Шымкент", type: "", sure: false, src: "https://shymkent.eyeinst.kz/services/nochnyye-linzy-dlya-uluchsheniya-zreniya", note: "страница «Ночные линзы для улучшения зрения»; название организации не подтверждено" },
];

const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const REGION_FALLBACK = { "Семей": "Область Абай", "Тараз": "Жамбылская область", "Алматы": "г. Алматы", "Шымкент": "г. Шымкент", "Рудный": "Костанайская область" };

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
const at = (n) => cols.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();
for (const need of ["Ночные линзы", "Коментарий", "Instagram", "2GIS", "Цена ночных линз"]) if (at(need) < 0) throw new Error(`Нет колонки «${need}»`);

const regionOf = (city) => {
  const c = {};
  for (const r of rows) if (norm(cell(r, "Город")) === norm(city) && cell(r, "Область")) c[cell(r, "Область")] = (c[cell(r, "Область")] ?? 0) + 1;
  return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] ?? REGION_FALLBACK[city] ?? "";
};

// Лист «Источники»: все источники хранятся только там (в «Коментарий» не пишутся)
const srcData = (await sheets.spreadsheets.values.get({ spreadsheetId, range: "'Источники'" })).data.values;
const scols = srcData[0].map((h) => String(h).trim());
const sAt = (n) => scols.indexOf(n);
const haveSrc = new Set(srcData.slice(1).map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));
const newSources = [];
function addSource(idx, name, city, address, url) {
  const k = `${idx}|${url}`;
  if (haveSrc.has(k)) return;
  haveSrc.add(k);
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = idx; row[sAt("Клиника")] = name; row[sAt("Город")] = city; row[sAt("Адрес")] = String(address).replace(/\n/g, "; ");
  row[sAt("URL источника")] = url; row[sAt("Домен")] = new URL(url).hostname.replace(/^www\./, "");
  row[sAt("Происхождение ссылки")] = "Поиск по ОКЛ (пост Instagram / сайт организации)";
  newSources.push(row);
}

const updates = [];
const log ={ yes: [], added: [], review: [], skipped: [], errors: [] };
const put = (i, col, v) => updates.push({ range: `'${TAB}'!${colLetter(at(col))}${i + 2}`, values: [[v]] });

for (const e of EXISTING) {
  const i = rows.findIndex((r) => cell(r, "Индекс") === e.index);
  if (i < 0 || !norm(cell(rows[i], "Клиника")).includes(e.hint)) { log.errors.push(`индекс ${e.index} не совпал с «${e.hint}»`); continue; }
  const r = rows[i];
  // Источник пишется на лист «Источники», в комментарий — нет.
  const isYes = /^да(?![\p{L}\d])/iu.test(cell(r, "Ночные линзы"));
  const hasSrc = haveSrc.has(`${e.index}|${e.src}`);
  if (isYes && hasSrc) { log.skipped.push(`${e.index} уже внесён`); continue; }
  if (!isYes) put(i, "Ночные линзы", "Да");
  if (e.price && !cell(r, "Цена ночных линз")) put(i, "Цена ночных линз", e.price);
  if (!hasSrc) addSource(e.index, cell(r, "Клиника"), cell(r, "Город"), cell(r, "Адрес"), e.src);
  log.yes.push(`${e.index} ${cell(r, "Клиника")} (${cell(r, "Город")})`);
}

let next = Math.max(...rows.map((r) => Number(cell(r, "Индекс"))).filter(Number.isFinite)) + 1;
const appended = [];
for (const n of NEW) {
  if (rows.some((r) => norm(cell(r, "Клиника")) === norm(n.name) && norm(cell(r, "Город")) === norm(n.city))) { log.skipped.push(`${n.name} (${n.city}) уже в таблице`); continue; }
  const row = new Array(cols.length).fill("");
  const set = (c, v) => { if (at(c) >= 0 && v) row[at(c)] = v; };
  set("Индекс", String(next++)); set("Клиника", n.name); set("Область", regionOf(n.city)); set("Город", n.city);
  set("Адрес", n.address); set("Тип учреждения", n.type); set("Контакты", n.phones ? `Телефоны: ${n.phones}` : "");
  set("Instagram", n.instagram); set("2GIS", n.gis);
  if (n.sure) set("Ночные линзы", "Да");
  if (!n.sure) set("Коментарий", "ПРОВЕРИТЬ: возможно, продаёт/подбирает ОКЛ.");
  appended.push(row);
  addSource(row[at("Индекс")], n.name, n.city, n.address ?? "", n.src);
  (n.sure ? log.added : log.review).push(`${row[at("Индекс")]} ${n.name} (${n.city}, ${row[at("Область")]})`);
}

const show = (t, a) => console.log(`${t}: ${a.length}${a.length ? "\n   - " + a.join("\n   - ") : ""}`);
show("Существующие -> «Да»", log.yes);
show("Новые, «Ночные линзы» = Да", log.added);
show("Новые, без отметки (проверить)", log.review);
show("Пропущено", log.skipped);
show("ОШИБКИ", log.errors);
console.log(`Новых строк на листе «Источники»: ${newSources.length}`);
if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }
if (log.errors.length) { console.log("Есть ошибки — запись отменена."); process.exit(1); }
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (appended.length) {
  await sheets.spreadsheets.values.append({ spreadsheetId, range: `'${TAB}'!A:A`, valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: appended } });
}
if (newSources.length) {
  await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSources } });
}
console.log("\nГотово: таблица обновлена.");
