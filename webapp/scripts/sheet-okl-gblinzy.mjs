// GB Linzy (индекс 869, Алматы): адрес, второй телефон, Instagram, бренд, цена и источники (11.11.2026, по решению владельца базы).
//   node scripts/sheet-okl-gblinzy.mjs [--apply]
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const IDX = "869";
const SET = {
  "Адрес": "ул. Гагарина, 66б, офис 122; приём только в Алматы, заказ из других городов через WhatsApp",
  "Instagram": "https://www.instagram.com/g.b.linzy",
  "Бренд": "GBLinzy (собственная марка)",
  "Цена ночных линз": "111 000 ₸ — ночные ортокератологические линзы на год (iDoctor)",
};
const PHONE = "Телефоны: +7 707 219-45-82";
const SOURCES = ["https://gblinzy.kz", "https://idoctor.kz/almaty/medcenter/139186-linzy-nochnye-gblinzy-optika",
  "https://2gis.kz/almaty/firm/70000001047204094/tab/reviews", "https://www.instagram.com/reel/C5lgxIjiIeE", "https://www.instagram.com/g.b.linzy"];

const auth = new google.auth.JWT({ email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL, key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"), scopes: ["https://www.googleapis.com/auth/spreadsheets"] });
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values;
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };

const [h, ...rows] = await read("Клиника");
const cols = h.map((x) => String(x).trim());
const at = (n) => cols.indexOf(n);
const cell = (r, n) => String(r[at(n)] ?? "").trim();
const i = rows.findIndex((r) => cell(r, "Индекс") === IDX);
if (i < 0 || !/gb\s*linzy/i.test(cell(rows[i], "Клиника"))) throw new Error("Строка 869 не GB Linzy");
const updates = [];
const put = (col, v) => { updates.push({ range: `'Клиника'!${colLetter(at(col))}${i + 2}`, values: [[v]] }); console.log(` - ${col}: «${cell(rows[i], col)}» -> «${v}»`); };
for (const [c, v] of Object.entries(SET)) {
  const cur = cell(rows[i], c);
  if (cur === v) continue;
  if (c === "Адрес" ? cur && !v.includes(cur.replace(/;\s*/g, ", ").slice(0, 15)) && !cur.startsWith("приём") : cur) { console.log(` - ${c}: уже заполнено «${cur}», не трогаю`); continue; }
  put(c, v);
}
if (!cell(rows[i], "Контакты").replace(/\D/g, "").includes("7072194582")) put("Контакты", [cell(rows[i], "Контакты"), PHONE].filter(Boolean).join("\n"));

const [sh, ...srows] = await read("Источники");
const scols = sh.map((x) => String(x).trim());
const sAt = (n) => scols.indexOf(n);
const have = new Set(srows.map((r) => `${String(r[sAt("Индекс клиники")] ?? "").trim()}|${String(r[sAt("URL источника")] ?? "").trim()}`));
const newSrc = SOURCES.filter((u) => !have.has(`${IDX}|${u}`)).map((u) => {
  const row = new Array(scols.length).fill("");
  row[sAt("Индекс клиники")] = IDX; row[sAt("Клиника")] = cell(rows[i], "Клиника"); row[sAt("Город")] = "Алматы"; row[sAt("Адрес")] = SET["Адрес"];
  row[sAt("URL источника")] = u; row[sAt("Домен")] = new URL(u).hostname.replace(/^www\./, ""); row[sAt("Происхождение ссылки")] = "Поиск ОКЛ (11.11.2026), сведения о GB Linzy";
  return row;
});
console.log(`Правок: ${updates.length}; новых источников: ${newSrc.length}`);
if (!apply) process.exit(0);
if (updates.length) await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates } });
if (newSrc.length) await sheets.spreadsheets.values.append({ spreadsheetId, range: "'Источники'!A:A", valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: newSrc } });
console.log("Готово.");
