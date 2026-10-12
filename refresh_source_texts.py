"""Fresh full-page capture of existing candidate URLs. Never calls Gemini."""
import argparse
import hashlib
from datetime import datetime, timezone
from urllib.parse import urlparse

from run_gemini_sources import BASE, INPUT, read, local_sources, matches, allowed
from excel_clinic_import import candidate_groups, write
from run_ophthalmology_v2 import parse_indices

OUT = BASE / 'data/v2/fulltext_refresh'


def usable_url(url):
    p = urlparse(url)
    return allowed(url) and not any(s in p.path.lower() for s in ('/search', '/tiles', '/clck/')) and not p.path.lower().endswith(
        ('.jpg', '.png', '.svg', '.mp4', '.webp', '.zip', '.exe'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--indices', default='0-556')
    ap.add_argument('--max-fetch', type=int, default=10, help='Total network attempts this invocation')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.max_fetch < 1:
        ap.error('--max-fetch must be positive')
    candidates = read(INPUT)
    selected = set(parse_indices(args.indices, len(candidates)))
    count = 0
    for group in candidate_groups(candidates):
        if not selected.intersection(group['candidate_indices']):
            continue
        index = group['candidate_index']
        for branch in group['branches']:
            clinic = {**group['candidate'], **branch}
            inventory = [p for i in group['candidate_indices'] for p in local_sources(i, clinic)]
            cache = BASE / f"data/v2/gemini_saved_sources/{index:04d}_{clinic['2GIS_ID']}_sources.json"
            if cache.exists():
                saved = read(cache)
                inventory += saved.get('pages', []) + saved.get('downloaded_pages', [])
            direct = f"https://2gis.kz/firm/{clinic['2GIS_ID']}"
            urls = list(dict.fromkeys([direct, direct + '/tab/info', direct + '/tab/prices'] +
                [p['url'] for p in inventory if usable_url(p.get('url', '')) and matches(p, clinic)]))
            rejected = sorted({p['url'] for p in inventory if p.get('url') and p['url'] not in urls})
            manifest = {'candidate_index': index, 'clinic': clinic, 'urls': urls,
                        'needs_identity_review': rejected, 'gemini_ready': False}
            if not args.dry_run:
                write(OUT / 'manifests' / f"{index:04d}_{clinic['2GIS_ID']}.json", manifest)
            for url in urls:
                key = hashlib.sha256(url.encode()).hexdigest()
                target = OUT / 'pages' / f'{key}.json'
                if target.exists() and read(target).get('status') == 'captured':
                    continue
                print(f"[Индекс {index}/556] {clinic['Название']} | {clinic['Город']} | {url}", flush=True)
                if args.dry_run:
                    continue
                if count >= args.max_fetch:
                    print('Лимит пакета достигнут. Повторите команду: сохранённые URL будут пропущены.')
                    return
                from scraper.firecrawl_search import firecrawl, wait_for_firecrawl_slot, mark_firecrawl_call
                count += 1
                wait_for_firecrawl_slot()
                try:
                    doc = firecrawl.scrape(url, formats=['markdown', 'rawHtml', 'links'],
                                          only_main_content=False, max_age=0)
                    payload = doc.model_dump(mode='json', by_alias=True, exclude_none=True)
                    text = payload.get('markdown') or ''
                    write(target, {'url': url, 'captured_at': datetime.now(timezone.utc).isoformat(),
                                   'status': 'captured' if text else 'empty', 'markdown_chars': len(text),
                                   'short_text_warning': len(text) < 500, 'gemini_ready': False,
                                   'response': payload})
                    print(f'Сохранено без локальной обрезки: {len(text)} символов; требуется проверка содержимого.', flush=True)
                except Exception as error:
                    write(OUT / 'errors' / f'{key}.json', {'url': url, 'candidate_index': index,
                          'error_type': type(error).__name__, 'at': datetime.now(timezone.utc).isoformat()})
                    print(f'Загрузка остановлена: {type(error).__name__}. Старые данные сохранены.', flush=True)
                    return
                finally:
                    mark_firecrawl_call()


if __name__ == '__main__':
    main()
