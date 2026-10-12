"""Offline revalidation of saved evidence. No ResearchIO, search or LLM calls.

Default: report only. --apply: back up affected reports, then rebuild aggregates.
Run while research is stopped; concurrent file changes abort before writes.
"""
import argparse
import copy
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from orthok_research import read, write, aggregate, validate_sources, save_report, stamp


def audit(root, apply=False):
    root = Path(root)
    paths = [p for p in root.glob('*.json')] + list((root / 'clinics').glob('*.json')) + list((root / 'sources').glob('*.json'))
    original = {p: p.read_bytes() for p in paths}
    snapshot = read(root / 'input_snapshot.json')
    clinics = {c['clinic_id']: c for c in snapshot['clinics']}
    results, changes = [], []
    for saved in read(root / 'results.json'):
        cid = saved['clinic_id']
        local = root / 'clinics' / (cid + '.json')
        if local.exists():
            candidate = read(local)
            if candidate.get('checked_at', '') > saved.get('checked_at', ''):
                saved = candidate
        if not saved.get('evidence'):
            results.append(saved)
            continue
        source_file = root / 'sources' / (cid + '.json')
        pages = read(source_file).get('pages', []) if source_file.exists() else []
        accepted, rejected = validate_sources({'sources': copy.deepcopy(saved['evidence'])}, pages, clinics[cid])
        if rejected:
            record = aggregate(clinics[cid], accepted, saved.get('errors'))
            record['coverage'] = saved.get('coverage', {})
            record['rejected_evidence'] = saved.get('rejected_evidence', []) + rejected
            record['identity_review_required'] = True
            record['identity_audited_at'] = stamp()
            record['original_checked_at'] = saved.get('checked_at')
            # No research_signature: old cached classifications must not be reused.
            changes.append({'clinic_id': cid, 'clinic_name': saved['clinic_name'],
                            'before': saved['night_lenses'], 'after': record['night_lenses'],
                            'rejected': rejected})
            results.append(record)
        else:
            results.append(saved)
    report = {'status': 'FAIL' if changes or any(r.get('identity_review_required') for r in results) else 'UNREVIEWED',
              'checked_at': stamp(), 'changes': changes, 'api_calls': 0,
              'note': 'Offline identity audit; this is NOT pilot quality approval.'}
    if apply and changes:
        if any(not p.exists() or p.read_bytes() != data for p, data in original.items()):
            raise RuntimeError('Research files changed during audit. Stop research and retry.')
        backup = root / 'backups' / ('identity_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        for p in paths + [root / 'pilot_report.md']:
            if p.exists():
                dest = backup / p.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
        report['backup'] = str(backup)
        for record in results:
            if any(c['clinic_id'] == record['clinic_id'] for c in changes):
                write(root / 'clinics' / (record['clinic_id'] + '.json'), record)
        save_report(root, snapshot['clinics'], snapshot['rows'], results)
        write(root / 'identity_audit.json', report)
    return report


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=Path(__file__).parent / 'data/orthok')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    report = audit(args.output, args.apply)
    for c in report['changes']:
        print(f"{c['clinic_name']}: {c['before']} -> {c['after']}; rejected: {len(c['rejected'])}")
    print('Audit:', report['status'], '| API calls: 0', '| backup:', report.get('backup', 'report only'))
