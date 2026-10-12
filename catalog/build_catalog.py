"""Собирает catalog/web/data.js из единственного Excel-файла в new_source (исходный файл не меняется)."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from excel_clinic_import import read_xlsx  # noqa: E402  (существующий читатель XLSX без зависимостей)

SRC_DIR = ROOT / 'new_source'
OUT = Path(__file__).resolve().parent / 'web' / 'data.js'
EMPTY = {'', '-', '—', 'нет данных', 'не найдено', 'не указаны', 'не указано', 'не отмечен в базе'}


def find_excel():
    files = sorted(p for p in SRC_DIR.glob('*.xlsx') if not p.name.startswith('~$'))
    if len(files) != 1:
        raise SystemExit(f'В {SRC_DIR} должен быть ровно один .xlsx, найдено: {[p.name for p in files]}')
    return files[0]


def text(v):
    v = str(v or '').replace('\r', '').strip()
    return '' if v.casefold() in EMPTY else v


def lines(v):
    out = []
    for part in str(v or '').replace('\r', '').split('\n'):
        part = part.strip()
        if part and part.casefold() not in EMPTY and part not in out:
            out.append(part)
    return out


def idx(v):
    v = str(v or '').strip()
    if not v:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def name_key(v):
    return re.sub(r'[^\w]', '', str(v).casefold().replace('ё', 'е'))


def main():
    path = find_excel()
    sheets = read_xlsx(path)
    clinics, by_id = [], {}
    for r in sheets['Клиника']:
        i = idx(r['Индекс'])
        if i is None or not r['Клиника'].strip():
            continue  # пустые строки листа — не клиники
        if i in by_id:
            raise SystemExit(f'Повторяющийся индекс клиники {i} (строка {r["_row"]})')
        c = {
            'id': i, 'name': r['Клиника'].strip(), 'region': text(r['Область']), 'city': text(r['Город']),
            'address': text(r['Адрес']), 'type': text(r['Тип учреждения']),
            'status': text(r['Статус ресерча']), 'conflict': text(r['Конфликт данных']),
            'contacts': lines(r['Контакты']), 'services': lines(r['Услуги']),
            'diagnostics': lines(r['Диагностика']), 'treatment': lines(r['Лечение']),
            'operations': lines(r['Операции']), 'ortho': text(r['Ночные линзы']),
            'brand': text(r['Бренд']), 'price': text(r['Цена ночных линз']),  # цена — только текст
            'delivery': text(r['Срок доставки']), 'gaps': lines(r['Пробелы источников']),
            'ophthalmic': text(r['Есть офтальмологические сведения']),
            'doctors': [], 'sources': [],
        }
        clinics.append(c)
        by_id[i] = c

    skipped = {'doctors': {}, 'sources': {}}
    seen = set()
    for r in sheets['Врачи']:
        name = r['Врач'].strip()
        i = idx(r['Индекс клиники'])
        if not name or i is None:
            continue
        if i not in by_id:
            skipped['doctors'][i] = skipped['doctors'].get(i, 0) + 1
            continue
        k = (i, name_key(name))
        if k in seen:
            continue
        seen.add(k)
        by_id[i]['doctors'].append({
            'name': name, 'spec': ', '.join(lines(r['Специальность'])), 'exp': text(r['Стаж']),
            'status': text(r['Статус подтверждения']), 'source': text(r['Источник'])})

    seen = set()
    for r in sheets['Источники']:
        url = r['URL источника'].strip()
        i = idx(r['Индекс клиники'])
        if not url or i is None:
            continue
        if i not in by_id:
            skipped['sources'][i] = skipped['sources'].get(i, 0) + 1
            continue
        if (i, url) in seen:
            continue
        seen.add((i, url))
        by_id[i]['sources'].append({'url': url, 'domain': text(r['Домен'])})

    meta = {'file': path.name, 'clinics': len(clinics), 'doctors': sum(len(c['doctors']) for c in clinics),
            'skipped': skipped}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text('window.CATALOG = ' + json.dumps({'meta': meta, 'clinics': clinics}, ensure_ascii=False) + ';\n',
                   encoding='utf-8')
    print(f'Файл: {path.name}\nКлиник: {len(clinics)}, врачей: {meta["doctors"]}')
    print(f'Пропущено (индекс клиники отсутствует в листе «Клиника»): врачи {skipped["doctors"]}, источники {skipped["sources"]}')


if __name__ == '__main__':
    main()
