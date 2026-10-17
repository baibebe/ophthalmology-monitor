/** Безопасный fetch+JSON для браузера: проверяет статус и тело, всегда бросает понятную ошибку. */
export async function fetchJson<T = unknown>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      /* не JSON — обработаем ниже */
    }
  }
  if (!res.ok) {
    const apiError = (body as { error?: string } | null)?.error;
    throw new Error(apiError ?? `Сервер вернул ошибку ${res.status}${text ? "" : " (пустой ответ)"}`);
  }
  if (body === null) throw new Error("Сервер вернул пустой или некорректный ответ");
  return body as T;
}
