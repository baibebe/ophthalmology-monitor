// Заполняет ПУСТЫЕ ячейки «2GIS» и «Instagram» на листе «Клиника» из outputs/links_backfill.json
// (результат research/link_backfill.py). Сопоставление по названию и городу (индексы Excel могут быть от старой базы).
//   node scripts/sheet-links.mjs ../outputs/links_backfill.json            # dry-run
//   node scripts/sheet-links.mjs ../outputs/links_backfill.json --apply
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const records = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const TAB = process.env.CLINICS_TAB || "Клиника";
const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const { data } = await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${TAB}'` });
const [header, ...rows] = data.values;
const col = Object.fromEntries(header.map((h, i) => [String(h).trim(), i]));
const byKey = new Map(rows.map((r, i) => [`${norm(r[col["Клиника"]])}|${norm(r[col["Город"]])}`, i]));

const updates = [];
let matched = 0, unmatched = [];
for (const r of records) {
  const i = byKey.get(`${norm(r["Название"])}|${norm(r["Город"])}`);
  if (i === undefined) { unmatched.push(`${r["Индекс"]} ${r["Название"]} (${r["Город"]})`); continue; }
  matched++;
  const put = (name, value) => {
    const c = col[name];
    if (!value || String(rows[i][c] ?? "").trim()) return;
    updates.push({ range: `'${TAB}'!${colLetter(c)}${i + 2}`, values: [[value]] });
  };
  put("2GIS", r["2GIS"]);
  put("Instagram", (r["Instagram"] ?? []).join(" "));
}
console.log(`сопоставлено ${matched}/${records.length}; ячеек к заполнению: ${updates.length}; без пары: ${unmatched.length}`);
if (!apply) { console.log(unmatched.slice(0, 15).join("\n")); process.exit(0); }
for (let k = 0; k < updates.length; k += 400)
  await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates.slice(k, k + 400) } });
console.log("Готово.");
