"""Save existing discoveries and reuse related full pages. No API calls or new verdicts."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
from excel_clinic_import import write
from orthok_sources import source_inventory, shared_pages, related_pages


def rebuild(root):
    root = Path(root)
    read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
    results = {r['clinic_id']: r for r in read(root/'results.json')}
    pool = shared_pages(root)
    inventory, counts, unassigned = {}, Counter(), {}
    for path in sorted((root/'sources').glob('*.json')):
        bundle = read(path)
        clinic = bundle['clinic']
        bundle['pages'] = bundle.get('pages', []) + list(related_pages(clinic, pool))
        items = source_inventory(clinic, bundle, results.get(clinic['clinic_id'], {}).get('evidence', []))
        inventory[clinic['clinic_id']] = [s for s in items if s['status'] in ('candidate','confirmed','discovered')]
        for item in items:
            if item['status'] not in ('candidate','confirmed','discovered'):
                entry = unassigned.setdefault(item['source_url'], {**item, 'found_during': []})
                entry['found_during'].append(clinic['clinic_name'])
        counts.update(s['status'] for s in items)
    target = root/'source_inventory.json'
    if target.exists():
        backup = root/'backups'/('inventory_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        backup.mkdir(parents=True)
        shutil.copy2(target, backup/target.name)
    report = {'created_at': datetime.now(timezone.utc).isoformat(), 'api_calls': 0,
              'counts': dict(counts), 'clinics': inventory, 'unassigned_sources': list(unassigned.values()),
              'note': 'Counts are clinic/source pairs. Candidates are not confirmed evidence.'}
    write(target, report)
    return report


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=Path(__file__).parent/'data/orthok')
    report = rebuild(ap.parse_args().output)
    print(json.dumps(report['counts'], ensure_ascii=False))
    print('API calls: 0. Research results unchanged.')
