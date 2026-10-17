# Astana Vision — каталог офтальмологии (веб)

Next.js 14 (App Router) + TypeScript. Данные читаются из Google Sheets через серверные роуты; ключ сервис-аккаунта лежит только в переменных окружения.

## Структура

```
webapp/
  middleware.ts            # JWT-проверка, роли для /admin, /doctors, /api/admin
  src/lib/                 # sheets, data, auth, users, audit, quality, normalize
  src/app/api/             # auth/login, auth/logout, data, export, admin/quality, admin/logs
  src/app/login            # страница входа
  src/app/(app)/           # каталог (/), врачи (/doctors), Data Quality (/admin)
  src/components/          # StatCards, FilterBar, RegionsTable, ClinicsTable, NavBar
```

## Запуск

1. `npm install`
2. Скопировать `.env.example` → `.env.local`, заполнить.
3. Хеш пароля: `npm run hash -- "пароль"`.
4. Таблицу расшарить на email сервис-аккаунта (Editor). Лист «Логи» с заголовками `Время, Логин, Событие, IP, Детали` создать вручную.
5. `npm run dev`; деплой: `vercel` (Root Directory = `webapp`, переменные — в настройках проекта).

## Роли

| Роль | Доступ |
|---|---|
| user | поиск и фильтры по клиникам |
| executive | + покрытие регионов, реестр врачей, экспорт CSV |
| admin | + `/admin` (Data Quality, журнал входов и экспорта) |

## Правила данных (см. ../AGENTS.md)

- Индексы очереди не пересчитываются; врачи связываются с клиниками по «Индексу клиники».
- Astana Vision / vision.kz исключаются при чтении.
- Врачи сопоставляются по нормализованному ФИО; филиалы одной организации в одном городе считаются одной организацией (правило «3+ клиник»).
