// Переносит ВСЕ ссылки из колонки «Коментарий» (листа «Клиника») на лист «Источники» и убирает из комментариев
// всё, что относится к источникам («Ресерч … Источники: 2GIS: …», «Источник: OpenStreetMap …»).
//
//   node scripts/sheet-comment-links-to-sources.mjs            # dry-run
//   node scripts/sheet-comment-links-to-sources.mjs --apply    # запись
//
// Ручные пометки (текст без ссылок и без шаблонов источников) остаются в комментарии как есть.
// Источник добавляется на «Источники» (индекс, клиника, город, адрес, URL, домен, происхождение), без дублей по индексу+URL.
// Идемпотентно.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };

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
const [sh, ...srows] = await read("Источники");
const scols = sh.map((x) => String(x).trim());
const sAt = (n) => scols.indexOf(n);
const have = new Set(srows.map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));

const URL_RE = /https?:\/\/[^\s)<>"]+/g;
const trimUrl = (u) => u.replace(/[.,;:!?»]+$/, "");

function originOf(text) {
  const m = text.match(/Ресерч (\d{4}-\d{2}-\d{2}) \(([^)]*)\)/);
  if (m) return `Ресерч ${m[1]} (${m[2]})`;
  if (/OpenStreetMap/i.test(text)) return "OpenStreetMap";
  return "Из комментария таблицы";
}
function clean(text) {
  let t = text
    .replace(/Ресерч \d{4}-\d{2}-\d{2} \([^)]*\)\.?/g, "")
    .replace(URL_RE, "")
    .replace(/(?:Источники?|2GIS|Instagram|Сайт|OpenStreetMap)\s*:/giu, "") // подписи перед ссылками
    .replace(/OpenStreetMap/giu, "");
  return t.split("\n").map((l) => l.replace(/\s+/g, " ").trim()).filter((l) => l && !/^[\s.,;:\-–—]+$/.test(l)).join("\n");
}

const updates = [], newSrc = [], leftovers = [], byOrigin = {};
let linksTotal = 0, linksDup = 0;
rows.forEach((r, i) => {
  const old = cell(r, "Коментарий");
  if (!old) return;
  const urls = [...new Set((old.match(URL_RE) ?? []).map(trimUrl))];
  const isTemplate = /Ресерч \d{4}-\d{2}-\d{2}|Источники?:|OpenStreetMap/i.test(old);
  if (!urls.length && !isTemplate) return;
  const text = clean(old);
  if (text === old) return;
  updates.push({ range: `'Клиника'!${colLetter(at("Коментарий"))}${i + 2}`, values: [[text]] });
  if (text) leftovers.push(`${cell(r, "Индекс")}: «${text.slice(0, 90).replace(/\n/g, " ⏎ ")}»`);
  const origin = originOf(old);
  for (const url of urls) {
    linksTotal++;
    const k = `${cell(r, "Индекс")}|${url}`;
    if (have.has(k)) { linksDup++; continue; }
    have.add(k);
    let domain = "";
    try { domain = new URL(url).hostname.replace(/^www\./, ""); } catch { continue; }
    const row = new Array(scols.length).fill("");
    row[sAt("Индекс клиники")] = cell(r, "Индекс"); row[sAt("Клиника")] = cell(r, "Клиника"); row[sAt("Город")] = cell(r, "Город");
    row[sAt("Адрес")] = cell(r, "Адрес").replace(/\n/g, "; "); row[sAt("URL источника")] = url; row[sAt("Домен")] = domain;
    row[sAt("Происхождение ссылки")] = origin;
    newSrc.push(row);
    byOrigin[origin] = (byOrigin[origin] ?? 0) + 1;
  }
});

console.log(`Комментариев изменить: ${updates.length} (полностью очистятся: ${updates.length - leftovers.length}, останется текст: ${leftovers.length})`);
console.log(`Ссылок найдено: ${linksTotal}; уже были на листе «Источники»: ${linksDup}; добавить строк: ${newSrc.length}`);
console.log("По происхождению:", JSON.stringify(byOrigin));
if (leftovers.length) console.log(`Остаётся в комментариях:\n   - ${leftovers.slice(0, 15).join("\n   - ")}${leftovers.length > 15 ? `\n   … и ещё ${leftovers.length - 15}` : ""}`);
if (!apply) { console.log("\nDry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }

// Сначала источники (если запись комментариев прервётся, ссылки не потеряются), затем очистка комментариев
if (newSrc.length) {
  for (let i = 0; i < newSrc.length; i += 500) {
    await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc.slice(i, i + 500) } });
  }
}
for (let i = 0; i < updates.length; i += 200) {
  await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates.slice(i, i + 200) } });
}
console.log("\nГотово.");
