"""Resume Gemini using local source inventories before searching. Indices: candidates, 0..556."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from excel_clinic_import import candidate_groups, load_imports, build_registry, write, REGISTRY_FILE
from fulltext_sources import best_text

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'data/ophthalmology_v2_candidates.json'


class Checkpoint:
    """One durable pass per selection and stable candidate/branch identity."""
    def __init__(self, directory, queue, restart=False, readonly=False):
        signature = hashlib.sha256(json.dumps(queue, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]
        self.path = directory / 'progress' / f'{signature}.json'
        self.readonly = readonly
        self.shared_path = directory / 'progress' / 'completed_branches.json'
        self.state = {'queue': queue, 'completed': {}, 'active': None, 'finished': False}
        if self.path.exists() and not restart:
            self.state = json.loads(self.path.read_text(encoding='utf-8'))
            if self.state.get('queue') != queue:
                raise ValueError('Checkpoint queue mismatch')
        if self.shared_path.exists() and not restart:
            self.state['completed'].update(json.loads(self.shared_path.read_text(encoding='utf-8')))

    @staticmethod
    def key(index, branch):
        return f'{index}:{branch["2GIS_ID"]}'

    def completed(self, index, branch):
        return self.key(index, branch) in self.state['completed']

    def save(self):
        if not self.readonly:
            write(self.path, self.state)

    def start(self, index, branch, branch_number):
        self.state['active'] = {'candidate_index': index, 'branch_number': branch_number,
                                '2GIS_ID': str(branch['2GIS_ID']), 'name': branch.get('Название', '')}
        self.save()

    def complete(self, index, branch, status):
        self.state['completed'][self.key(index, branch)] = status
        self.state['active'] = None
        self.save()
        if not self.readonly:
            shared = json.loads(self.shared_path.read_text(encoding='utf-8')) if self.shared_path.exists() else {}
            shared[self.key(index, branch)] = status
            write(self.shared_path, shared)

    def defer_sources(self, index, branch):
        self.state.setdefault('needs_sources', {})[self.key(index, branch)] = 'No sources accepted by extractor'
        self.state['active'] = None
        self.save()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def norm(value):
    return re.sub(r'[^\w]+', ' ', str(value).casefold().replace('ё', 'е')).strip()


def allowed(url):
    p = urlparse(url)
    return p.scheme in ('http', 'https') and not (p.hostname == 'vision.kz' or (p.hostname or '').endswith('.vision.kz'))


def clean_page(page):
    page = dict(page)
    field, text = best_text(page)
    page['selected_text_field'] = field
    page['saved_text_chars'] = len(text)
    if '2gis.' in page.get('url', ''):
        # Advertisements and neighbouring companies must never become clinic facts.
        for marker in ('Похожие организации', 'Также ищут', 'Реклама', 'Лицензионное соглашение'):
            text = text.split(marker, 1)[0]
    page['content'] = text
    page['legacy_cleanup_removed_chars'] = page['saved_text_chars'] - len(text)
    return page


def matches(page, clinic):
    url = page.get('url', '')
    if not allowed(url):
        return False
    text = norm(page.get('title', '') + ' ' + page.get('content', ''))
    if 'astana vision' in text or 'астана вижн' in text:
        return False
    if '2gis.' in (urlparse(url).hostname or ''):
        m = re.search(r'/firm/(\d+)(?:/|$)', urlparse(url).path)
        return bool(m and m[1] == str(clinic.get('2GIS_ID')))
    address = norm(clinic.get('Адрес', ''))
    numbers = re.findall(r'\b\d+\w*\b', address)
    street = [w for w in address.split() if len(w) > 3 and w not in {'улица', 'проспект', 'микрорайон'} and not w[0].isdigit()]
    brand = norm(clinic['Название'].split(',')[0])
    return (brand in text and norm(clinic['Город']) in text
            and bool(numbers) and all(re.search(r'\b' + re.escape(n) + r'\b', text) for n in numbers)
            and (not street or any(w in text for w in street)))


def local_sources(index, clinic):
    found = {}
    def add(source, origin):
        if isinstance(source, str):
            source = {'url': source}
        if not isinstance(source, dict) or not allowed(str(source.get('url', ''))):
            return
        page = clean_page(source)
        page['origin'] = str(origin.relative_to(BASE))
        url = page['url']
        old = found.get(url)
        if old is None or len(page['content']) > len(old['content']):
            found[url] = page
    # Read every saved index cache, even when coverage.json contains only the last batch.
    for folder in ('verified_source_discovery', 'manual_web_sources', 'unique_source_discovery', 'source_discovery', 'own_engine'):
        directory = BASE / 'data/v2' / folder
        for path in sorted(directory.glob('raw/*.json')):
            if re.match(rf'0*{index}(?:_|\.)', path.name):
                obj = read(path)
                for page in obj if isinstance(obj, list) else obj.get('results', obj.get('pages', [])):
                    add(page, path)
        for path in sorted(directory.glob('*coverage*.json')):
            obj = read(path)
            for record in obj if isinstance(obj, list) else obj.get('records', []):
                if record.get('candidate_index') == index:
                    for source in record.get('sources', []):
                        add(source, path)
    # Previous manual conclusions are not evidence; reuse only their URLs.
    for path in sorted((BASE / 'data/v2/manual_research').glob('*.json')):
        obj = read(path)
        for record in obj.get('records', []):
            if record.get('candidate_index') == index:
                for source in record.get('Источники', []):
                    add(source, path)
    for path in sorted((BASE / 'data/v2/branches').glob('*_sources.json')):
        obj = read(path)
        if str(obj.get('clinic', {}).get('2GIS_ID')) == str(clinic.get('2GIS_ID')):
            for source in obj.get('pages', []):
                add(source, path)
    contact_file = BASE / 'data/v2/verified_contacts_2gis.json'
    if contact_file.exists():
        for record in read(contact_file):
            if record.get('candidate_index') != index:
                continue
            for contact in record.get('Контакты_по_филиалам', []):
                if str(contact.get('2GIS_ID')) == str(clinic.get('2GIS_ID')):
                    fields = {k: contact.get(k, []) for k in ('Телефоны', 'Email', 'Сайт', 'Instagram', 'WhatsApp')}
                    if any(fields.values()):
                        add({'url': contact.get('2GIS_URL') or f"https://2gis.kz/firm/{clinic['2GIS_ID']}",
                             'content': json.dumps(fields, ensure_ascii=False), 'title': clinic['Название']}, contact_file)
    return list(found.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--indices', default='0-556')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--restart-pass', action='store_true', help='Start a new pass; retain all research data.')
    parser.add_argument('--dry-run', action='store_true', help='Read-only local inventory; no API calls or writes.')
    parser.add_argument('--max-pages', type=int, default=12)
    parser.add_argument('--max-fetch', type=int, default=12, help='Maximum saved URL downloads per branch per run.')
    parser.add_argument('--saved-only', action='store_true', help='Use cached texts only; no Firecrawl or new search. Missing sources remain pending.')
    args = parser.parse_args()
    if not 3 <= args.max_pages <= 30 or args.max_fetch < 3:
        parser.error('--max-pages must be 3..30; --max-fetch must be at least 3')
    from run_ophthalmology_v2 import parse_indices
    candidates = read(INPUT)
    imports = load_imports()
    registry = build_registry(candidates, imports)
    by_index = {i: record for record in registry for i in record['candidate_indices']}
    groups = candidate_groups(candidates)
    group_by_index = {i: g for g in groups for i in g['candidate_indices']}
    selected_indices = parse_indices(args.indices, len(candidates))
    visited = set()
    if not args.dry_run:
        write(REGISTRY_FILE, registry)
    output = BASE / 'data/v2/gemini_saved_sources'
    queue = []
    for requested_index in selected_indices:
        group = group_by_index.get(requested_index)
        if group and group['candidate_index'] not in [item['candidate_index'] for item in queue]:
            queue.append({'candidate_index': group['candidate_index'],
                          'name': group['candidate']['Название'], 'city': group['candidate']['Город'],
                          'branches': [str(b['2GIS_ID']) for b in group['branches']]})
    checkpoint = Checkpoint(output, queue, args.restart_pass, args.dry_run)
    print(f'Контрольная точка: {checkpoint.path}', flush=True)
    if checkpoint.state['finished']:
        print('Этот проход завершён. Для повторной проверки неполных записей: --restart-pass.', flush=True)
        return
    if checkpoint.state['active']:
        active = checkpoint.state['active']
        print(f"Продолжение: индекс {active['candidate_index']}/{len(candidates)-1}, филиал {active['branch_number']}.", flush=True)
    elif not checkpoint.state['completed']:
        print('Новый проход: сохранённой позиции нет. Старые результаты сохраняются; полные записи пропускаются.', flush=True)
    for requested_index in selected_indices:
        group = group_by_index.get(requested_index)
        if group is None:
            continue
        index = group['candidate_index']
        if index in visited:
            print(f'[Индекс {requested_index}/{len(candidates) - 1}] Та же организация в том же городе — объединена с индексом {index}.', flush=True)
            continue
        visited.add(index)
        candidate = candidates[index]
        branches = group['branches']
        if all(checkpoint.completed(index, branch) for branch in branches):
            continue
        if 'astana vision' in norm(candidate['Название']) or 'астана вижн' in norm(candidate['Название']):
            for branch in branches:
                checkpoint.complete(index, branch, 'excluded')
            continue
        organization = by_index[index]
        if organization['research_complete']:
            print(f"[Индекс {index}/{len(candidates) - 1}] {candidate['Название']} | {candidate['Город']}: достаточно данных — пропуск поиска и Gemini; врачей {organization['Количество_врачей']}, услуг {len(organization['Услуги'])}.", flush=True)
            for branch in branches:
                checkpoint.complete(index, branch, 'complete_data')
            continue
        print(f"[Индекс {index}/{len(candidates) - 1}] Дополнить: {', '.join(organization['source_gaps'])}", flush=True)
        # Source matching remains branch-specific; the result is one organisation per city.
        branches = group['branches']
        for branch_number, branch in enumerate(branches, 1):
            if checkpoint.completed(index, branch):
                continue
            checkpoint.start(index, branch, branch_number)
            clinic = {**candidate, **branch, 'Режим_извлечения': 'только офтальмология'}
            progress = f"[Индекс {index}/{len(candidates) - 1}]"
            if len(branches) > 1:
                progress += f" [Филиал {branch_number}/{len(branches)}]"
            print(f"{progress} {clinic['Название']} | {clinic['Город']} | {clinic.get('Адрес', '')}", flush=True)
            stem = f"{index:04d}_{clinic['2GIS_ID']}"
            research = output / f'{stem}_research.json'
            done = output / f'{stem}_done.json'
            # A former QA success alone does not satisfy the user's completeness rule.
            inventory = [p for source_index in group['candidate_indices'] for p in local_sources(source_index, clinic)]
            # Imported source URLs remain available for enriching incomplete organisations.
            inventory += [{'url': u, 'content': '', 'title': '', 'origin': 'Excel import'} for u in organization.get('Источники', []) + organization.get('Сайт', []) if allowed(u)]
            source_file = output / f'{stem}_sources.json'
            downloaded = {}
            if source_file.exists():
                saved = read(source_file)
                downloaded = {p['url']: p for p in saved.get('downloaded_pages', [])}
                inventory = saved.get('pages', []) + list(downloaded.values()) + inventory
            pages = [p for p in inventory if matches(p, clinic) and len(p['content']) >= 150]
            pages = list({p['url']: p for p in pages}.values())
            print(f"{progress} Сохранённых URL: {len(inventory)}; подходящих текстов: {len(pages)}", flush=True)
            if args.dry_run:
                continue
            output.mkdir(parents=True, exist_ok=True)
            # Fetch saved URLs where text was missing or identity could not be established.
            if not args.saved_only:
                from scraper.firecrawl_search import scrape_page, is_rate_limit_error
            known_gis = next((p['url'].split('/tab/')[0] for p in pages if '2gis.' in p['url']), None)
            gis_url = known_gis or f"https://2gis.kz/firm/{clinic['2GIS_ID']}"
            urls = [p['url'] for p in inventory if not matches(p, clinic) or len(p['content']) < 150]
            urls = [gis_url, gis_url + '/tab/info', gis_url + '/tab/prices'] + urls
            if args.saved_only:
                urls = []
            errors = []
            existing = {p['url'] for p in pages}
            attempts = 0
            pending = []
            deferred = False
            for url in dict.fromkeys(urls):
                if url in existing or url in downloaded or not allowed(url):
                    continue
                # Search/category pages do not identify a single clinic.
                if any(x in urlparse(url).path for x in ('/search', '/gallery/', '/tab/reviews', '/tab/photos')):
                    continue
                if deferred or attempts >= args.max_fetch:
                    pending.append(url)
                    continue
                attempts += 1
                try:
                    result = scrape_page(url)
                    page = clean_page({'url': url, 'title': '', 'content': getattr(result, 'markdown', '') or '', 'origin': 'saved URL / direct scrape'})
                    downloaded[url] = page
                    if matches(page, clinic) and len(page['content']) >= 150:
                        pages.append(page)
                        existing.add(url)
                except Exception as error:
                    errors.append({'url': url, 'error_type': type(error).__name__})
                    if is_rate_limit_error(error):
                        deferred = True
            if not args.saved_only and not pages and not pending and not errors:
                # Search only after local material and saved links proved unusable.
                queue = output / f'{stem}_input.json'
                queue.write_text(json.dumps([clinic], ensure_ascii=False), encoding='utf-8')
                search_file = output / f'{stem}_search.json'
                code = subprocess.call([sys.executable, str(BASE / 'scraper/firecrawl_search.py'), '--input', str(queue), '--clinic-index', '0', '--output', str(search_file)], cwd=BASE)
                if code == 0 and search_file.exists():
                    pages = [p for raw in read(search_file).get('pages', []) if matches(p := clean_page(raw), clinic) and len(p['content']) >= 150]
                else:
                    print(f'{progress} Поиск не завершён; позиция сохранена.', flush=True)
                    return
            # Include direct 2GIS information alongside other sources within the text budget.
            gis = [p for p in pages if '2gis.' in p['url']]
            other = [p for p in pages if '2gis.' not in p['url']]
            selected = other[:max(0, args.max_pages - min(3, len(gis)))] + gis[:3]
            source_file.write_text(json.dumps({'clinic': clinic, 'pages': selected, 'max_sources': args.max_pages,
                'research_missing_fields': organization['source_gaps'],
                'source_gaps': ['No usable matching source'] if not selected else [], 'fetch_errors': errors,
                'pending_urls': pending,
                'downloaded_pages': list(downloaded.values()),
                'unselected_urls': [p['url'] for p in pages if p not in selected]}, ensure_ascii=False, indent=2), encoding='utf-8')
            if not selected:
                print(f'{progress} Нет подходящих источников — извлечение пропущено.', flush=True)
                if args.saved_only:
                    checkpoint.defer_sources(index, branch)
                    print(f'{progress} Нужна подготовка источников; клиника НЕ отмечена завершённой.', flush=True)
                    continue
                if pending or errors:
                    print(f'{progress} Загрузки не завершены; повторный запуск продолжит этот филиал.', flush=True)
                    return
                checkpoint.complete(index, branch, 'no_matching_sources')
                continue
            if research.exists():
                fingerprint = hashlib.sha256(research.read_bytes()).hexdigest()[:16]
                write(output / 'history' / f'{stem}_{fingerprint}_research.json', read(research))
            code = subprocess.call([sys.executable, str(BASE / 'scraper/llm_extract.py'), '--input', str(source_file), '--output', str(research)], cwd=BASE)
            if code == 76:
                checkpoint.defer_sources(index, branch)
                saved = read(source_file)
                saved['source_gaps'] = ['All sources rejected by extractor; needs source preparation']
                write(source_file, saved)
                print(f'{progress} Экстрактор исключил все источники. Нужна подготовка источников; переходим дальше без Gemini.', flush=True)
                continue
            if code == 75:
                print(f'{progress} Лимит Gemini; позиция сохранена для продолжения.', flush=True)
                return
            if code != 0 or not research.exists():
                print(f'{progress} Извлечение не завершено; позиция сохранена.', flush=True)
                return
            if code == 0 and research.exists():
                qa = output / f'{stem}_qa.json'
                code = subprocess.call([sys.executable, str(BASE / 'quality_checks.py'), '--input', str(research), '--report', str(qa)], cwd=BASE)
                if code != 0:
                    print(f'{progress} Проверка качества не пройдена; позиция сохранена.', flush=True)
                    return
                if code == 0 and not pending and not errors:
                    done.write_text(json.dumps({'candidate_index': index, '2GIS_ID': clinic['2GIS_ID'], 'status': 'ok'}), encoding='utf-8')
                registry = build_registry(candidates, imports)
                by_index = {i: record for record in registry for i in record['candidate_indices']}
                organization = by_index[index]
                write(REGISTRY_FILE, registry)
                if organization['research_complete']:
                    print(f'{progress} Данные объединены по организации и городу; имена, количество врачей и услуги заполнены.', flush=True)
                    for remaining in branches:
                        checkpoint.complete(index, remaining, 'complete_data')
                    break
                if pending or errors:
                    print(f'{progress} Есть незавершённые загрузки; продолжение с этого филиала.', flush=True)
                    return
                checkpoint.complete(index, branch, 'attempt_finished_incomplete')
    if not args.dry_run:
        checkpoint.state['finished'] = all(
            checkpoint.completed(g['candidate_index'], b)
            for g in groups if g['candidate_index'] in visited for b in g['branches'])
        checkpoint.state['active'] = None
        checkpoint.save()
        print('Обход закончен. Неполные результаты сохранены. Есть неподготовленные источники.' if not checkpoint.state['finished'] else 'Проход завершён. Повторная проверка: --restart-pass.', flush=True)


if __name__ == '__main__':
    main()
