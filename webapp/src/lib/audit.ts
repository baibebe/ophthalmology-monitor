import "server-only";
import { appendRow, auditSheetId, readSheet } from "./sheets";
import type { AuditEntry } from "./types";

const TAB = "Логи";

/** Журнал активности: лист «Логи» [Время, Логин, Событие, IP, Детали]. Сбой журнала не ломает запрос. */
export async function logEvent(login: string, event: string, ip: string, details = "") {
  try {
    await appendRow(TAB, [new Date().toISOString(), login, event, ip, details]);
  } catch (e) {
    console.error("audit log failed", event, e);
  }
}

export async function readLogs(limit = 500): Promise<AuditEntry[]> {
  const rows = await readSheet(TAB, auditSheetId());
  return rows
    .map((r) => ({
      ts: r["Время"] ?? "",
      login: r["Логин"] ?? "",
      event: r["Событие"] ?? "",
      ip: r["IP"] ?? "",
      details: r["Детали"] ?? "",
    }))
    .reverse()
    .slice(0, limit);
}
