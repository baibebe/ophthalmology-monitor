import "server-only";
import { google } from "googleapis";

function client() {
  const email = process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL;
  const key = process.env.GOOGLE_PRIVATE_KEY?.replace(/\\n/g, "\n");
  if (!email || !key) throw new Error("Не заданы GOOGLE_SERVICE_ACCOUNT_EMAIL / GOOGLE_PRIVATE_KEY");
  const auth = new google.auth.JWT({
    email,
    key,
    scopes: ["https://www.googleapis.com/auth/spreadsheets"],
  });
  return google.sheets({ version: "v4", auth });
}

export function mainSheetId(): string {
  const id = process.env.GOOGLE_SHEET_ID;
  if (!id) throw new Error("Не задан GOOGLE_SHEET_ID");
  return id;
}

export function auditSheetId(): string {
  return process.env.AUDIT_SHEET_ID || mainSheetId();
}

/** Читает лист и возвращает строки как объекты по заголовкам первой строки. */
export async function readSheet(
  tab: string,
  spreadsheetId = mainSheetId(),
): Promise<Record<string, string>[]> {
  const res = await client().spreadsheets.values.get({
    spreadsheetId,
    range: `'${tab}'`,
    valueRenderOption: "FORMATTED_VALUE",
  });
  const [header = [], ...rows] = res.data.values ?? [];
  const keys = header.map((h) => String(h).trim());
  return rows
    .filter((r) => r.some((c) => String(c ?? "").trim() !== ""))
    .map((r) => Object.fromEntries(keys.map((k, i) => [k, String(r[i] ?? "").trim()])));
}

export async function appendRow(tab: string, values: string[], spreadsheetId = auditSheetId()) {
  await client().spreadsheets.values.append({
    spreadsheetId,
    range: `'${tab}'!A:E`,
    valueInputOption: "RAW",
    insertDataOption: "INSERT_ROWS",
    requestBody: { values: [values] },
  });
}
