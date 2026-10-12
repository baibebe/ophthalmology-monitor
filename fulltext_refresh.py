"""Recollect complete source pages. No Gemini calls; resumable by URL."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlparse, urljoin

from excel_clinic_import import candidate_groups, write, load_imports
from run_ophthalmology_v2 import parse_indices
from fulltext_sources import best_text, canonical_url, url_issue, identity, page_from_capture, lossless_batches, digest

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'data/ophthalmology_v2_candidates.json'
OUT = BASE / 'data/v2/fulltext_refresh'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def inventory_all():
    """Read each discovery file once; preserve full variants, not just snippets."""
    indexed, branches = defaultdict(list), defaultdict(list)
    def add(target, values, origin):
        for value in values:
            p = {'url': value} if isinstance(value, str) else dict(value) if isinstance(value, dict) else {}
            if p.get('url'):
                field, content = best_text(p)
                target.append({**p, 'content': content, 'text_field': field, 'origin': str(origin.relative_to(BASE))})
    for folder in ('verified_source_discovery', 'manual_web_sources', 'unique_source_discovery', 'source_discovery', 'own_engine'):
        directory = BASE / 'data/v2' / folder
        for path in sorted(directory.glob('raw/*.json')):
            match = re.match(r'(\d+)(?:_|\.)', path.name)
            if not match:
                continue
            obj = read(path)
            add(indexed[int(match[1])], obj if isinstance(obj, list) else obj.get('results', obj.get('pages', [])), path)
        for path in sorted(directory.glob('*coverage*.json')):
            obj = read(path)
            for r in obj if isinstance(obj, list) else obj.get('records', []):
                if isinstance(r.get('candidate_index'), int):
                    add(indexed[r['candidate_index']], r.get('sources', []), path)
    for path in sorted((BASE / 'data/v2/manual_research').glob('*.json')):
        obj = read(path)
        for r in obj.get('records', []) if isinstance(obj, dict) else []:
            if isinstance(r.get('candidate_index'), int):
                add(indexed[r['candidate_index']], r.get('Источники', []), path)
    for folder in ('branches', 'gemini_saved_sources'):
        for path in sorted((BASE / 'data/v2' / folder).glob('*_sources.json')):
            obj = read(path)
            branch_id = str(obj.get('clinic', {}).get('2GIS_ID', ''))
            if branch_id:
                add(branches[branch_id], obj.get('pages', []) + obj.get('downloaded_pages', []), path)
    return indexed, branches


def build_manifest(group, branch, indexed, by_branch, imports):
    index = group['candidate_index']
    clinic = {**group['candidate'], **branch, 'Режим_извлечения': 'только офтальмология'}
    inventory = [p for i in group['candidate_indices'] for p in indexed[i]] + by_branch[str(clinic['2GIS_ID'])]
    for p in imports.get('records', []):
        if p['organization_key'] == group['key']:
            inventory += [{'url': u, 'content': '', 'origin': 'excel_import'} for u in p.get('Источники', []) + p.get('Сайт', [])]
    found, rejected = {}, {}
    for p in inventory:
        url = canonical_url(p.get('url', ''))
        decision = identity({**p, 'url': url}, clinic)
        if decision.startswith('matched_'):
            item = {'url': url, 'old_chars': len(best_text(p)[1]), 'identity': decision, 'origin': p.get('origin', '')}
            if url not in found or item['old_chars'] > found[url]['old_chars']:
                found[url] = item
            rejected.pop(url, None)
        elif url not in found:
            rejected[url] = {'url': url, 'reason': decision, 'old_chars': len(best_text(p)[1])}
    direct = next((p['url'].split('/tab/')[0] for p in found.values() if '2gis.' in (urlparse(p['url']).hostname or '')), f"https://2gis.kz/firm/{clinic['2GIS_ID']}")
    for url in (direct, direct + '/tab/info', direct + '/tab/prices'):
        found.setdefault(url, {'url': url, 'old_chars': 0, 'identity': 'matched_2gis_id', 'origin': 'candidate_2gis_id'})
    path = OUT / 'manifests' / f"{index:04d}_{clinic['2GIS_ID']}.json"
    previous = read(path) if path.exists() else {}
    for item in previous.get('sources', []):
        if item.get('origin') == 'internal_link' and not url_issue(item['url']):
            found.setdefault(item['url'], item)
    return path, {'candidate_index': index, 'clinic': clinic, 'sources': list(found.values()),
                  'needs_identity_review': list(rejected.values()), 'source_gaps': [],
                  'candidate_data_conflict': [], 'prepared_batches': []}


def capture_path(url):
    return OUT / 'pages' / f'{digest(url)}.json'


def useful_links(capture, manifest):
    """Only same-host doctor/service links of an identified non-directory site."""
    page = page_from_capture(capture)
    host = urlparse(page['url']).hostname or ''
    if not identity(page, manifest['clinic']).startswith('matched_') or any(x in host for x in ('2gis.', '103.', 'ydoc.', 'idoctor.', 'yandex.', 'instagram.', 'facebook.', 'sprav', 'adata.', 'medelement.')):
        return []
    words = ('doctor', 'staff', 'team', 'service', 'price', 'contact', 'equipment', 'diagnos', 'врач', 'специал', 'услуг', 'прайс', 'контакт', 'оборуд', 'лечен', 'операц', 'детск', 'лазер')
    result = []
    for label, href in re.findall(r'\[([^\]]+)\]\(([^)]+)\)', page['content']):
        url = canonical_url(urljoin(page['url'], href))
        if urlparse(url).hostname == host and not url_issue(url) and any(w in (label + ' ' + url).casefold() for w in words):
            result.append({'url': url, 'old_chars': 0, 'origin': 'internal_link', 'parent_url': page['url'], 'identity': 'verify_after_capture'})
    return list({p['url']: p for p in result}.values())


def prepare(manifest):
    accepted, gaps, conflicts = [], [], []
    for item in manifest['sources']:
        target = capture_path(item['url'])
        if not target.exists():
            item['capture_status'] = 'pending'
            gaps.append({'url': item['url'], 'reason': 'not_captured'})
            continue
        cap = read(target)
        page = page_from_capture(cap)
        decision = identity(page, manifest['clinic'])
        item.update({'capture_status': cap['status'], 'new_chars': len(page['content']), 'identity_after_capture': decision})
        if cap['status'] != 'captured' or not decision.startswith('matched_'):
            gaps.append({'url': item['url'], 'reason': cap['status'] if cap['status'] != 'captured' else decision})
            if decision == 'other_branch':
                conflicts.append({'url': item['url'], 'reason': decision})
            continue
        if len(page['content']) < 500:
            gaps.append({'url': item['url'], 'reason': 'short_full_page_capture', 'chars': len(page['content'])})
        page['identity_verified'] = True
        page['identity_method'] = decision
        page['capture_file'] = str(target.relative_to(BASE))
        accepted.append(page)
    batches = lossless_batches(manifest['clinic'], accepted)
    refs = []
    for batch in batches:
        batch['candidate_index'] = manifest['candidate_index']
        fingerprint = digest(json.dumps(batch, ensure_ascii=False, sort_keys=True))
        stem = f"{manifest['candidate_index']:04d}_{manifest['clinic']['2GIS_ID']}_{fingerprint[:20]}"
        path = OUT / 'batches' / f'{stem}_sources.json'
        write(path, batch)
        refs.append(str(path.relative_to(BASE)))
    manifest.update({'source_gaps': gaps, 'candidate_data_conflict': conflicts,
                     'accepted_sources': len(accepted), 'captured_accepted_chars': sum(len(p['content']) for p in accepted),
                     'prepared_chars': sum(b['source_chars'] for b in batches), 'prepared_batches': refs,
                     'updated_at': datetime.now(timezone.utc).isoformat()})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--indices', default='0-556')
    ap.add_argument('--max-fetch', type=int, default=100, help='Total network attempts per run; subsequent runs resume')
    ap.add_argument('--prepare-only', action='store_true', help='Build inventories and inputs, without network')
    ap.add_argument('--dry-run', action='store_true', help='Read-only inventory summary')
    ap.add_argument('--retry-errors', action='store_true')
    args = ap.parse_args()
    if args.max_fetch < 1:
        ap.error('--max-fetch must be positive')
    candidates = read(INPUT)
    selected = set(parse_indices(args.indices, len(candidates)))
    indexed, by_branch = inventory_all()
    imports = load_imports()
    manifests = []
    for group in candidate_groups(candidates):
        if selected.intersection(group['candidate_indices']):
            for branch in group['branches']:
                manifests.append(build_manifest(group, branch, indexed, by_branch, imports))
    print(f'Организаций: {len({m["candidate_index"] for _, m in manifests})}; филиалов: {len(manifests)}; URL для загрузки: {len({s["url"] for _, m in manifests for s in m["sources"]})}.', flush=True)
    if args.dry_run:
        return
    for path, manifest in manifests:
        prepare(manifest)
        write(path, manifest)
    attempts, halted = 0, False
    if not args.prepare_only:
        from scraper.firecrawl_search import firecrawl, wait_for_firecrawl_slot, mark_firecrawl_call
        for path, manifest in manifests:
            if halted or attempts >= args.max_fetch:
                break
            for item in manifest['sources']:
                url = item['url']
                target = capture_path(url)
                error_path = OUT / 'errors' / f'{digest(url)}.json'
                if target.exists() and (read(target).get('status') == 'captured' or not args.retry_errors):
                    continue
                if error_path.exists() and not args.retry_errors:
                    continue
                if attempts >= args.max_fetch:
                    break
                write(OUT / 'progress.json', {'active_index': manifest['candidate_index'], 'branch_id': manifest['clinic']['2GIS_ID'], 'url': url})
                print(f"[Индекс {manifest['candidate_index']}/{len(candidates)-1}] {manifest['clinic']['Название']} | {url}", flush=True)
                wait_for_firecrawl_slot()
                attempts += 1
                try:
                    doc = firecrawl.scrape(url, formats=['markdown', 'rawHtml', 'links'], only_main_content=False, max_age=0, timeout=45000)
                    response = doc.model_dump(mode='json', by_alias=True, exclude_none=True)
                    metadata = response.get('metadata') or {}
                    content = response.get('markdown') or ''
                    status_code = metadata.get('statusCode', metadata.get('status_code', 200))
                    blocked = any(s in content.lower() for s in ('verify you are human', 'access denied', 'checking your browser', 'подтвердите, что вы не робот'))
                    status = 'http_error' if status_code and int(status_code) >= 400 else 'blocked' if blocked else 'captured' if content.strip() else 'empty'
                    cap = {'url': url, 'captured_at': datetime.now(timezone.utc).isoformat(), 'status': status,
                           'markdown_chars': len(content), 'short_text_warning': len(content) < 500, 'response': response}
                    write(target, cap)
                    print(f'Полный ответ сохранён: {len(content)} символов Markdown; статус {status}.', flush=True)
                    existing = {s['url'] for s in manifest['sources']}
                    for link in useful_links(cap, manifest):
                        if link['url'] not in existing:
                            manifest['sources'].append(link)
                            existing.add(link['url'])
                except Exception as error:
                    write(error_path, {'url': url, 'candidate_index': manifest['candidate_index'], 'error_type': type(error).__name__, 'at': datetime.now(timezone.utc).isoformat()})
                    print(f'Загрузка остановлена: {type(error).__name__}. Позиция и данные сохранены.', flush=True)
                    halted = True
                finally:
                    mark_firecrawl_call()
                prepare(manifest)
                write(path, manifest)
                if halted:
                    break
    # A URL can serve more than one matched branch; refresh all affected manifests.
    for path, manifest in manifests:
        prepare(manifest)
        write(path, manifest)
    summary = {'manifests': len(manifests), 'network_attempts_this_run': attempts, 'halted_on_error': halted,
               'accepted_sources': sum(m.get('accepted_sources', 0) for _, m in manifests),
               'captured_accepted_chars': sum(m.get('captured_accepted_chars', 0) for _, m in manifests),
               'prepared_chars': sum(m.get('prepared_chars', 0) for _, m in manifests),
               'pending_urls': sorted({s['url'] for _, m in manifests for s in m['sources'] if not capture_path(s['url']).exists()}),
               'selected_indices': sorted(selected)}
    write(OUT / 'summary.json', summary)
    print(f"Готово для анализа: {summary['accepted_sources']} источников, {summary['prepared_chars']} символов. Ожидают загрузки: {len(summary['pending_urls'])}. Gemini не вызывался.", flush=True)


if __name__ == '__main__':
    main()
