// Записывает результат research/enrich_new.py (outputs/enriched.json) в таблицу: лист «Клиника», «Врачи», «Источники».
//
//   node scripts/sheet-enrich.mjs ../outputs/enriched.json            # dry-run: только отчёт
//   node scripts/sheet-enrich.mjs ../outputs/enriched.json --apply    # запись
//
// Правила (AGENTS.md): существующие значения не перезаписываются (заполняются только пустые ячейки);
// индексы очереди 0–556 не трогаются, новые строки получают max(Индекс)+1; сопоставление по названию и городу;
// Astana Vision / vision.kz пропускаются; врачи добавляются на лист «Врачи» только если у клиники там ещё нет строк.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { loadEnvConfig } = require("@next/env");
const { google } = require("googleapis");
loadEnvConfig(path.resolve(import.meta.dirname, ".."));

const apply = process.argv.includes("--apply");
const recs = JSON.parse(fs.readFileSync(process.argv[2], "utf8")).filter(
  (r) => !/astana\s*vision|vision\.kz/i.test(JSON.stringify(r.org)),
);

const norm = (s) => String(s ?? "").toLowerCase().replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const colLetter = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };
const blank = (v) => !String(v ?? "").trim();
const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
const lines = (xs) => [...new Set((xs ?? []).map((x) => String(x).trim()).filter(Boolean))].join("\n");
const yesNo = (v) => (v === "Да" || v === "Нет" ? v : "");

const auth = new google.auth.JWT({
  email: process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL,
  key: process.env.GOOGLE_PRIVATE_KEY.replace(/\\n/g, "\n"),
  scopes: ["https://www.googleapis.com/auth/spreadsheets"],
});
const sheets = google.sheets({ version: "v4", auth });
const spreadsheetId = process.env.GOOGLE_SHEET_ID;
const read = async (tab) => (await sheets.spreadsheets.values.get({ spreadsheetId, range: `'${tab}'` })).data.values ?? [];

const [clinic, doctors, sources] = await Promise.all([read("Клиника"), read("Врачи"), read("Источники")]);
const [header, ...rows] = clinic;
const col = Object.fromEntries(header.map((h, i) => [String(h).trim(), i]));
const key = (name, city) => `${norm(name)}|${norm(city)}`;
const byKey = new Map(rows.map((r, i) => [key(r[col["Клиника"]], r[col["Город"]]), i]));
const withDoctors = new Set(doctors.slice(1).map((r) => String(r[0])));
const withSources = new Set(sources.slice(1).map((r) => String(r[0])));
let nextIndex = Math.max(-1, ...rows.map((r) => Number(r[col["Индекс"]])).filter(Number.isFinite)) + 1;

const TYPE = { "Оптика": "Оптика", "Клиника": "Клиника", "Медцентр": "Медицинский центр", "Больница": "Больница", "Поликлиника": "Поликлиника" };
function typeOf(org, ex) {
  const t = ex?.org_type || org.type || "";
  if (/клиника/i.test(t) && /глаз|офтальм|зрени/i.test(org.name)) return "Глазная клиника";
  return TYPE[t] ?? t;
}

function fieldsFor(rec) {
  const { org, gis } = rec;
  const ex = rec.extract?.belongs_to_org ? rec.extract : null;
  const phones = [...new Set([...(gis?.phones ?? []), ...(ex?.phones ?? [])].map((p) => p.trim()).filter(Boolean))];
  const contacts = [
    ...phones.map((p) => `Телефоны: ${p}`),
    ex?.website && `Сайт: ${ex.website}`,
    ex?.email && `Email: ${ex.email}`,
    (gis?.whatsapp?.[0] || ex?.whatsapp) && `WhatsApp: ${gis?.whatsapp?.[0] || ex.whatsapp}`,
  ].filter(Boolean).join("\n");
  const addresses = [org.address, ...(ex?.addresses ?? [])].filter((a) => a && a !== "Нет данных");
  const uniqAddr = addresses.filter((a, i) => addresses.findIndex((b) => norm(b).includes(norm(a)) || norm(a).includes(norm(b))) === i);
  const srcLines = [`2GIS: ${gis?.url || org.gis}`, ...(rec.sources ?? []).filter((s) => s.kind !== "directory" || !/2gis/.test(s.url)).map((s) => s.url)].filter(Boolean);
  return {
    "Область": org.region,
    "Адрес": lines(uniqAddr),
    "Тип учреждения": typeOf(org, ex),
    "Контакты": contacts,
    "Врачи": lines(ex?.doctors?.map((d) => d.name)),
    "Услуги": lines(ex?.services),
    "Диагностика": lines(ex?.diagnostics),
    "Лечение": lines(ex?.treatment),
    "Операции": lines(ex?.surgeries),
    "Ночные линзы": yesNo(ex?.night_lenses),
    "Бренд": lines(ex?.night_lens_brands),
    "Цена ночных линз": ex?.night_lens_price ?? "",
    "Instagram": gis?.instagram?.[0] || ex?.instagram || "",
    "2GIS": gis?.url || org.gis || "",
    "ЛКЗ": yesNo(ex?.lkz),
    "Катаракта": yesNo(ex?.cataract),
    "Коментарий": [org.presumed && !(ex?.ophthalmology) && "Офтальмология не подтверждена источниками: учреждение включено как поликлиника/больница, где офтальмолог предусмотрен по профилю (требует проверки).", `Ресерч ${new Date().toISOString().slice(0, 10)} (2GIS, Tavily, Gemini).`, ex?.comment, `Источники:\n${srcLines.join("\n")}`].filter(Boolean).join(" ").slice(0, 4000),
  };
}

const updates = [], appendClinic = [], appendDoctors = [], appendSources = [];
let filled = 0;
const stat = { updated: 0, added: 0, doctors: 0 };

for (const rec of recs) {
  const { org } = rec;
  const f = fieldsFor(rec);
  const k = key(org.name, org.city);
  let idx;
  const i = byKey.get(k);
  if (i !== undefined) {
    stat.updated++;
    idx = String(rows[i][col["Индекс"]]);
    for (const [name, value] of Object.entries(f)) {
      if (blank(value) || !(name in col) || !blank(rows[i][col[name]])) continue;
      updates.push({ range: `'Клиника'!${colLetter(col[name])}${i + 2}`, values: [[value]] });
      filled++;
    }
  } else {
    stat.added++;
    idx = String(nextIndex++);
    const row = new Array(header.length).fill("");
    row[col["Индекс"]] = idx;
    row[col["Клиника"]] = org.name;
    row[col["Город"]] = org.city;
    for (const [name, value] of Object.entries(f)) if (name in col && !blank(value)) row[col[name]] = value;
    appendClinic.push(row);
    byKey.set(k, rows.length + appendClinic.length - 1);
  }
  const ex = rec.extract?.belongs_to_org ? rec.extract : null;
  const address = f["Адрес"].split("\n")[0] ?? "";
  if (ex && !withDoctors.has(idx)) {
    for (const d of ex.doctors ?? []) {
      const h = host(d.source_url);
      const status = !d.source_url ? "Требует проверки" : /instagram/.test(h) ? "инстаграм" : ex.website && h === host(ex.website) ? "официальный_сайт" : "вторичный_источник";
      appendDoctors.push([idx, org.name, org.city, address, d.name, d.specialty, d.experience, status, d.source_url]);
      stat.doctors++;
    }
  }
  if (!withSources.has(idx)) {
    const urls = [...new Set([f["2GIS"], ...(rec.sources ?? []).map((s) => s.url)].filter(Boolean))];
    for (const u of urls) appendSources.push([idx, org.name, org.city, address, u, host(u), "Ресерч новых населённых пунктов (enrich_new.py)", "outputs/enrich"]);
  }
}

console.log(`Организаций: ${recs.length}; обновить существующих: ${stat.updated} (пустых ячеек: ${filled}); добавить новых: ${stat.added}`);
console.log(`Строк «Врачи»: ${appendDoctors.length}; строк «Источники»: ${appendSources.length}`);
if (!apply) { console.log("Dry-run: таблица не изменена. Для записи добавьте --apply"); process.exit(0); }

for (let k = 0; k < updates.length; k += 400)
  await sheets.spreadsheets.values.batchUpdate({ spreadsheetId, requestBody: { valueInputOption: "RAW", data: updates.slice(k, k + 400) } });
const append = async (tab, values) => {
  for (let k = 0; k < values.length; k += 500)
    await sheets.spreadsheets.values.append({ spreadsheetId, range: `'${tab}'!A:A`, valueInputOption: "RAW", insertDataOption: "INSERT_ROWS", requestBody: { values: values.slice(k, k + 500) } });
};
if (appendClinic.length) await append("Клиника", appendClinic);
if (appendDoctors.length) await append("Врачи", appendDoctors);
if (appendSources.length) await append("Источники", appendSources);
console.log("Готово: таблица обновлена.");
