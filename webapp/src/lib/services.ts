/** Статус услуги: «Да» / «Нет» / «» (нет данных). Без дат и без догадок: отсутствие упоминания ≠ «Нет». */
export type ServiceStatus = "Да" | "Нет" | "";

export function parseStatus(raw: string): ServiceStatus {
  const v = raw.trim().toLowerCase();
  if (!v || /нет\s*данн|не\s*указан|^[-—?]+$/.test(v)) return "";
  if (/^(нет|no|-)\b/.test(v) && !/(да|есть)/.test(v)) return "Нет";
  if (/да|есть|yes|\+|оказыва|выполня|провод/.test(v)) return "Да";
  return "";
}

const LKZ_RE = /лкз|лазерн\w*\s+(коррекц|хирург)|lasik|ласик|relex|ри\s?лекс|фемто\s?ласик|femto|смайл|smile|prk|фрк|lasek/i;
const CATARACT_RE = /катаракт|факоэмульс|фако\b|иол\b|интраокулярн|замен\w*\s+хрусталик/i;

/** Значение колонки; если пусто — только положительный вывод из текстовых полей клиники. */
export function resolveStatus(raw: string, kind: "lkz" | "cataract", ...text: string[]): ServiceStatus {
  const explicit = parseStatus(raw);
  if (explicit) return explicit;
  return (kind === "lkz" ? LKZ_RE : CATARACT_RE).test(text.join(" ")) ? "Да" : "";
}

export const statusLabel = (s: ServiceStatus) => s || "Нет данных";

/** Допускает только http(s); @handle и «instagram.com/…» без схемы приводит к ссылке. */
export function safeUrl(raw: string, kind: "instagram" | "2gis"): string {
  let v = raw.trim();
  if (!v) return "";
  if (kind === "instagram" && /^@?[\w.]{2,30}$/.test(v)) v = `https://instagram.com/${v.replace(/^@/, "")}`;
  if (!/^https?:\/\//i.test(v)) v = `https://${v}`;
  try {
    const u = new URL(v);
    if (!/^https?:$/.test(u.protocol)) return "";
    const host = u.hostname.replace(/^www\./, "");
    if (kind === "instagram" && !/(^|\.)instagram\.com$/.test(host)) return "";
    if (kind === "2gis" && !/(^|\.)2gis\.(kz|ru|com)$/.test(host)) return "";
    return u.toString();
  } catch {
    return "";
  }
}

/** Ссылка, упомянутая в произвольном тексте (контакты, комментарий). */
export function findUrl(text: string, kind: "instagram" | "2gis"): string {
  const re = kind === "instagram" ? /(?:https?:\/\/)?(?:www\.)?instagram\.com\/[^\s,;)"]+/i : /(?:https?:\/\/)?(?:[\w-]+\.)?2gis\.(?:kz|ru|com)\/[^\s,;)"]+/i;
  const m = text.match(re);
  return m ? safeUrl(m[0], kind) : "";
}
