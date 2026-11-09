// Снимок листов «Клиника» и «Источники» для дообогащения ОКЛ (только чтение).
//   node scripts/sheet-okl-snapshot.mjs
// Пишет outputs/okl_enrich/snapshot.json (рабочий) и outputs/okl_enrich/backups/<время>.json (резервная копия).
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
const webapp = path.resolve(import.meta.dirname, "..");
loadEnvConfig(webapp);

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets.readonly"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values;
const objects = ([h, ...rows]) => rows.map((r) => Object.fromEntries(h.map((k, i) => [String(k).trim(), r[i] ?? ""])));

const raw = { clinics: await read("Клиника"), sources: await read("Источники") };
const dir = path.resolve(webapp, "../outputs/okl_enrich");
fs.mkdirSync(path.join(dir, "backups"), { recursive: true });
const stamp = new Date().toISOString().replace(/[:.]/g, "-");
fs.writeFileSync(path.join(dir, "backups", `${stamp}.json`), JSON.stringify(raw));
fs.writeFileSync(path.join(dir, "snapshot.json"), JSON.stringify({ clinics: objects(raw.clinics), sources: objects(raw.sources) }, null, 1));
console.log(`Клиника: ${raw.clinics.length - 1}, Источники: ${raw.sources.length - 1}, копия: ${stamp}.json`);
