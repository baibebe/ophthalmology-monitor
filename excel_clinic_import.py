"""Import clinic data from XLSX; merge one organisation per city, preserving provenance."""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
import posixpath
import re
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
from zipfile import ZipFile

BASE = Path(__file__).resolve().parent
IMPORT_FILE = BASE / 'data/v2/excel_import/records.json'
REGISTRY_FILE = BASE / 'data/v2/gemini_organizations/registry.json'
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
LIST_FIELDS = ('Телефоны', 'Email', 'Сайт', 'Instagram', 'WhatsApp', 'Услуги', 'Операции',
               'Диагностика', 'Лечение', 'Хирургия', 'Лазерные_процедуры', 'Оборудование', 'Источники')
EMPTY = {'', 'нет данных', 'не найдено', 'не указано', 'неизвестно', 'null', 'none', 'n/a', '-', '—'}


def key(value):
    return re.sub(r'[^\w]', '', str(value or '').casefold().replace('ё', 'е'))


def name_key(value):
    # Remove directory rubrics, not the identifying number/brand of an institution.
    value = str(value or '').split(',')[0].casefold().replace('ё', 'е')
    value = re.sub(r'научно[ -]исследовательский\s+институт', 'нии', value)
    value = re.sub(r'\b(тоо|клиника|клиники|глазная|глазной|глаза|глаз|медицинский|медицинская|центр|центра|микрохирургии|офтальмологический|офтальмологии|салон|сеть|салонов)\b', ' ', value)
    value = re.sub(r'\w+', lambda m: m[0].translate(str.maketrans('аесорух', 'aecopyx')) if re.search('[a-z]', m[0]) else m[0], value)
    return key(value) or key(str(value or ''))


def org_key(name, city):
    return key(city) + ':' + (name_key(name) or key(name))


def excluded(name):
    return any(x in key(name) for x in ('astanavision', 'астанавижн', 'астанавизион'))


def valid_url(url):
    p = urlparse(str(url))
    h = p.hostname or ''
    return p.scheme in ('http', 'https') and h != 'vision.kz' and not h.endswith('.vision.kz')


def unique(values):
    found = {}
    for value in values:
        marker = str(value).strip() if str(value).startswith(('http://', 'https://')) else key(value)
        if marker and str(value).strip().casefold() not in EMPTY:
            found.setdefault(marker, value)
    return list(found.values())


def split(value):
    return unique([s.strip() for s in re.split(r'[;\n]+', str(value or ''))])


def write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique files avoid collisions; close the handle before Windows replace.
    payload = json.dumps(obj, ensure_ascii=False, indent=2)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    for attempt in range(8):
        try:
            temp.replace(path)
            return
        except PermissionError as error:
            if attempt == 7:
                raise PermissionError(f'Не удалось сохранить {path}. Новые данные сохранены в {temp}; старый JSON не изменён.') from error
            time.sleep(min(0.1 * 2 ** attempt, 1.0))


def read_xlsx(path):
    """Read values and cached formula values without executing workbook content."""
    with ZipFile(path) as z:
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = [''.join(e.itertext()) for e in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        rels = {r.attrib['Id']: r.attrib['Target'] for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        sheets = {}
        for sheet in ET.fromstring(z.read('xl/workbook.xml')).find('m:sheets', NS):
            target = rels[sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']]
            filename = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
            rows = []
            headers = None
            for row in ET.fromstring(z.read(filename)).findall('.//m:sheetData/m:row', NS):
                cells = {}
                for cell in row:
                    col = re.sub(r'\d+', '', cell.attrib['r'])
                    v = cell.find('m:v', NS)
                    t = cell.attrib.get('t')
                    value = v.text if v is not None and v.text is not None else ''
                    if t == 's':
                        value = shared[int(value)]
                    elif t == 'inlineStr':
                        value = ''.join(cell.find('m:is', NS).itertext())
                    cells[col] = value
                if headers is None:
                    headers = cells
                else:
                    rows.append({'_row': int(row.attrib['r']), **{label: cells.get(col, '') for col, label in headers.items() if label}})
            sheets[sheet.attrib['name']] = rows
        return sheets


def candidate_groups(candidates):
    groups = {}
    for i, candidate in enumerate(candidates):
        if excluded(candidate['Название']):
            continue
        k = org_key(candidate['Название'], candidate['Город'])
        if k not in groups:
            groups[k] = {'key': k, 'candidate_index': i, 'candidate_indices': [], 'candidate': deepcopy(candidate), 'branches': []}
        g = groups[k]
        g['candidate_indices'].append(i)
        ids = {str(b.get('2GIS_ID')) for b in g['branches']}
        for branch in candidate.get('Филиалы') or [candidate]:
            b = {**branch, 'Город': branch.get('Город') or candidate['Город']}
            if key(b['Город']) != key(candidate['Город']):
                raise ValueError(f'Cross-city branch in candidate {i}')
            if str(b.get('2GIS_ID')) not in ids:
                g['branches'].append(b)
                ids.add(str(b.get('2GIS_ID')))
    return list(groups.values())


def positive_int(value):
    try:
        n = float(value)
        return int(n) if n > 0 and n.is_integer() else None
    except (ValueError, TypeError):
        return None


def profile_from_row(row, doctors, urls, path):
    profile = {'Название': row['Клиника'], 'Город': row['Город'], 'Адрес': row['Адрес'],
               '2GIS_ID': str(row.get('2GIS ID', '')).removeprefix('2GIS-'),
               'Врачи': [], 'excel_rows': [{ 'file': str(path.resolve()), 'sheet': 'Клиники', 'row': row['_row'], 'values': deepcopy(row)}]}
    for field in LIST_FIELDS:
        profile[field] = split(row.get(field.replace('_', ' '), '')) if field != 'Источники' else [u for u in urls if valid_url(u)]
    for doctor in doctors:
        if str(doctor.get('Врач', '')).strip().casefold() in EMPTY:
            continue
        profile['Врачи'].append({'Имя': doctor['Врач'], 'Специальность': doctor.get('Специальность', ''),
            'Стаж': doctor.get('Стаж') or None, 'Источник': doctor.get('Источник') if valid_url(doctor.get('Источник', '')) else None,
            'Статус_подтверждения': doctor.get('Статус подтверждения', ''),
            'excel_row': doctor['_row']})
    existing = {key(d['Имя']) for d in profile['Врачи']}
    for name in split(row.get('Врачи', '')):
        if key(name) not in existing:
            profile['Врачи'].append({'Имя': name, 'Специальность': '', 'Стаж': None, 'Источник': None, 'Статус_подтверждения': 'импорт Excel'})
            existing.add(key(name))
    count = positive_int(row.get('Врачей'))
    profile['Количество_врачей'] = len({key(d['Имя']) for d in profile['Врачи']})
    profile['excel_count_check'] = {'declared': count, 'named': profile['Количество_врачей'], 'matches': count == profile['Количество_врачей'] and count is not None}
    profile['excel_extra'] = {k: v for k, v in row.items() if k not in {'_row'}}
    def evidence(column):
        value = {'да': True, 'нет': False}.get(str(row.get(column, '')).strip().casefold())
        return {'Значение': value, 'Уверенность': 'не найдено' if value is None else 'импорт Excel',
                'Источник': None, 'Excel': f"{path.name}:Клиники:{row['_row']}:{column}"}
    profile['Ночные_линзы'] = evidence('Ночные линзы')
    profile['Бренды_ночных_линз'] = {'Значения': split(row.get('Бренды ночных линз', '')), 'Источники': [], 'Уверенность': 'импорт Excel'}
    profile['Ключевые_признаки'] = {f: evidence(f.replace('_', ' ')) for f in ('Лазерная_коррекция', 'Катаракта', 'Глаукома', 'Детская_офтальмология', 'ОКТ')}
    profile['Детская_офтальмология'] = profile['Ключевые_признаки']['Детская_офтальмология']['Значение']
    return profile


def merge_profiles(records, candidate=None):
    result = deepcopy(candidate if candidate is not None else records[0] if records else {})
    for field in LIST_FIELDS:
        result[field] = unique([v for r in records for v in r.get(field, [])])
        if field in ('Источники', 'Сайт'):
            result[field] = [u for u in result[field] if valid_url(u)]
    by_name = {}
    for r in records:
        for d in r.get('Врачи', []):
            if not isinstance(d, dict) or not key(d.get('Имя')) or str(d.get('Имя')).strip().casefold() in EMPTY:
                continue
            k = key(d['Имя'])
            if k not in by_name:
                by_name[k] = deepcopy(d)
            else:
                for field, value in d.items():
                    if value and not by_name[k].get(field):
                        by_name[k][field] = deepcopy(value)
    result['Врачи'] = list(by_name.values())
    result['Количество_врачей'] = len(by_name)
    result['excel_rows'] = list({(r['file'], r['sheet'], r['row']): r for p in records for r in p.get('excel_rows', [])}.values())
    result['Данные_по_источникам'] = [deepcopy(r) for r in records]
    for field in ('Ночные_линзы',):
        evidences = [r[field] for r in records if isinstance(r.get(field), dict)]
        result[field] = next((deepcopy(e) for e in evidences if e.get('Значение') is True), next((deepcopy(e) for e in evidences if e.get('Значение') is False), {'Значение': None, 'Уверенность': 'не найдено', 'Источник': None}))
    result['Ключевые_признаки'] = {}
    for field in ('Лазерная_коррекция', 'Катаракта', 'Глаукома', 'Детская_офтальмология', 'Хирургия', 'ОКТ'):
        evidences = [r.get('Ключевые_признаки', {}).get(field, {}) for r in records]
        result['Ключевые_признаки'][field] = next((deepcopy(e) for e in evidences if e.get('Значение') is True), next((deepcopy(e) for e in evidences if e.get('Значение') is False), {'Значение': None, 'Уверенность': 'не найдено', 'Источник': None}))
    result['Детская_офтальмология'] = result['Ключевые_признаки']['Детская_офтальмология']['Значение']
    result['Бренды_ночных_линз'] = {'Значения': unique([v for r in records for v in r.get('Бренды_ночных_линз', {}).get('Значения', [])]), 'Источники': unique([v for r in records for v in r.get('Бренды_ночных_линз', {}).get('Источники', [])])}
    result['Адреса_филиалов'] = unique([a for r in records for a in ([r.get('Адрес', '')] + r.get('Адреса_филиалов', []))] + (candidate or {}).get('Адреса_филиалов', []))
    # Declared counts are not added across branches: the same doctors may work in several.
    result['source_gaps'] = []
    if not result['Врачи']:
        result['source_gaps'].append('Нет имён врачей')
    if not result['Услуги']:
        result['source_gaps'].append('Нет услуг')
    count_known = any(positive_int(r.get('Количество_врачей')) == len({key(d.get('Имя')) for d in r.get('Врачи', []) if key(d.get('Имя'))}) and bool(r.get('Врачи')) and 'excel_count_check' not in r for r in records)
    count_known = count_known or any(r.get('excel_count_check', {}).get('matches') for r in records)
    if not count_known:
        result['source_gaps'].append('Количество врачей не подтверждено согласованным списком')
    declared_max = max([r.get('excel_count_check', {}).get('declared') or 0 for r in records] + [0])
    if declared_max > result['Количество_врачей']:
        result['source_gaps'].append('В Excel заявлено больше врачей, чем перечислено поимённо')
    result['research_complete'] = not result['source_gaps']
    result['Уровень_данных'] = 'Организация в одном городе; основной адрес — представитель, услуги могут относиться к другим филиалам'
    return result


def match_import(profile, groups):
    same_city = [g for g in groups if key(g['candidate']['Город']) == key(profile['Город'])]
    gis = profile.get('2GIS_ID')
    exact_ids = [g for g in same_city if gis and any(str(b.get('2GIS_ID')) == gis for b in g['branches'])]
    if len(exact_ids) == 1:
        return exact_ids[0], '2GIS_ID + город'
    # This exact card has the same name, ID and address in both datasets;
    # V2 labels its city Жамбыл, whereas the supplied Excel labels it Тараз.
    if gis == '70000001054453826' and key(profile['Город']) == key('Тараз'):
        corrected = [g for g in groups if key(g['candidate']['Город']) == key('Жамбыл')
                     and name_key(g['candidate']['Название']) == name_key(profile['Название'])
                     and any(str(b.get('2GIS_ID')) == gis and key(b.get('Адрес')) == key(profile.get('Адрес')) for b in g['branches'])]
        if len(corrected) == 1:
            return corrected[0], 'точные ID, название и адрес; метка города в V2 Жамбыл, в Excel Тараз'
    exact = [g for g in same_city if name_key(g['candidate']['Название']) == name_key(profile['Название'])]
    if len(exact) == 1:
        return exact[0], 'название + город'
    return None, 'нет однозначного совпадения'


def import_workbook(path, candidates):
    sheets = read_xlsx(path)
    groups = candidate_groups(candidates)
    imported = []
    unmatched = []
    for row in sheets['Клиники']:
        if not row.get('Клиника') or excluded(row['Клиника']):
            continue
        original_id = row['Индекс']
        doctors = [d for d in sheets['Врачи'] if d['Индекс клиники'] == original_id and key(d['Город']) == key(row['Город'])]
        urls = [s['URL источника'] for s in sheets['Источники'] if s['Индекс клиники'] == original_id]
        profile = profile_from_row(row, doctors, urls, path)
        # Preserve every original column, including notes not mapped to the schema.
        profile['excel_doctor_rows'] = deepcopy(doctors)
        profile['excel_source_rows'] = deepcopy([s for s in sheets['Источники'] if s['Индекс клиники'] == original_id])
        group, reason = match_import(profile, groups)
        profile['organization_key'] = group['key'] if group else org_key(profile['Название'], profile['Город'])
        profile['candidate_index'] = group['candidate_index'] if group else None
        profile['match_method'] = reason
        imported.append(profile)
        if group is None:
            unmatched.append({'excel_index': original_id, 'Название': profile['Название'], 'Город': profile['Город']})
    return {'file': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'imported_at': datetime.now().isoformat(), 'records': imported, 'unmatched': unmatched,
            'workbook_sheets': sheets}


def load_imports():
    return json.loads(IMPORT_FILE.read_text(encoding='utf-8')) if IMPORT_FILE.exists() else {'records': []}


def build_registry(candidates, imported):
    groups = candidate_groups(candidates)
    stored = []
    for folder in ('gemini_saved_sources', 'gemini_saved_sources/history', 'branches', 'fulltext_refresh/research'):
        for p in sorted((BASE / 'data/v2' / folder).glob('*_research.json')):
            r = json.loads(p.read_text(encoding='utf-8-sig'))
            r['_source_file'] = str(p.relative_to(BASE))
            stored.append(r)
    by_key = defaultdict(list)
    for p in imported.get('records', []):
        by_key[p['organization_key']].append(p)
    results = []
    for g in groups:
        records = list(by_key.pop(g['key'], []))
        ids = {str(b.get('2GIS_ID')) for b in g['branches']}
        records.extend(r for r in stored if str(r.get('2GIS_ID')) in ids and key(r.get('Город')) == key(g['candidate']['Город']))
        result = merge_profiles(records, g['candidate'])
        result.update({'organization_key': g['key'], 'candidate_index': g['candidate_index'],
                       'candidate_indices': g['candidate_indices'], 'Филиалы': g['branches']})
        results.append(result)
    for k, records in by_key.items():
        result = merge_profiles(records)
        result.update({'organization_key': k, 'candidate_index': None, 'candidate_indices': []})
        results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--excel', type=Path, required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    candidates = json.loads((BASE / 'data/ophthalmology_v2_candidates.json').read_text(encoding='utf-8'))
    imported = import_workbook(args.excel, candidates)
    registry = build_registry(candidates, imported)
    complete = [r['candidate_index'] for r in registry if r['candidate_index'] is not None and r['research_complete']]
    print(json.dumps({'excel_rows': len(imported['records']), 'matched_rows': sum(r['candidate_index'] is not None for r in imported['records']),
        'complete_candidate_indices': complete, 'unmatched': imported['unmatched'], 'organization_count': len(registry)}, ensure_ascii=False, indent=2))
    if not args.dry_run:
        write(IMPORT_FILE, imported)
        write(REGISTRY_FILE, registry)


if __name__ == '__main__':
    main()
