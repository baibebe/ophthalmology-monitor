import "server-only";
import { NextResponse } from "next/server";

/** Оборачивает обработчик: любое исключение превращается в JSON { success:false, error } вместо пустого 500. */
export function safe<A extends unknown[]>(handler: (...args: A) => Promise<Response>) {
  return async (...args: A): Promise<Response> => {
    try {
      return await handler(...args);
    } catch (e) {
      console.error("API error:", e);
      const message = e instanceof Error ? e.message : String(e);
      return NextResponse.json({ success: false, error: `Ошибка сервера: ${message}` }, { status: 500 });
    }
  };
}
