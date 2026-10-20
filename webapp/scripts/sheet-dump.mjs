// Выгружает лист «Клиника» в JSON (по заголовкам): node scripts/sheet-dump.mjs ../outputs/sheet_dump.json
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets.readonly"],
});
const sheets = google.sheets({ version: "v4", auth });
const { data } = await sheets.spreadsheets.values.get({ spreadsheetId: process.env.GOOGLE_SHEET_ID, range: `'${process.env.CLINICS_TAB || "Клиника"}'` });
const [h, ...rows] = data.values;
const out = rows.map((r) => Object.fromEntries(h.map((k, i) => [k, r[i] ?? ""])));
fs.mkdirSync(path.dirname(path.resolve(process.argv[2])), { recursive: true });
fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
console.log(`Выгружено строк: ${out.length}`);
