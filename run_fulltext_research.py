"""Extract every prepared fulltext part, preserving successful results by content hash."""
import argparse
import hashlib
import subprocess
import sys
from fulltext_refresh import BASE, OUT, INPUT, read
from excel_clinic_import import build_registry, load_imports, write, REGISTRY_FILE
from run_ophthalmology_v2 import parse_indices


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--indices', default='0-556')
    ap.add_argument('--max-batches', type=int, default=20)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.max_batches < 1:
        ap.error('--max-batches must be positive')
    candidates = read(INPUT)
    selected = set(parse_indices(args.indices, len(candidates)))
    processed = 0
    for path in sorted((OUT / 'manifests').glob('*.json')):
        manifest = read(path)
        index = manifest['candidate_index']
        if index not in selected:
            continue
        if not manifest['prepared_batches']:
            print(f'[Индекс {index}/556] Нет проверенных полных текстов; требуется подготовка источников.', flush=True)
            continue
        for ref in manifest['prepared_batches']:
            source = BASE / ref
            fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()
            stem = source.name.removesuffix('_sources.json')
            result = OUT / 'research' / f'{stem}_research.json'
            done = OUT / 'done' / f'{stem}.json'
            qa = OUT / 'qa' / f'{stem}.json'
            if done.exists() and result.exists():
                marker = read(done)
                if marker.get('input_hash') == fingerprint and marker.get('result_hash') == hashlib.sha256(result.read_bytes()).hexdigest():
                    continue
            batch = read(source)
            print(f"[Индекс {index}/556] {manifest['clinic']['Название']} | {manifest['clinic']['Город']} | часть {batch['batch_number']}/{batch['batch_count']}, {batch['source_chars']} символов", flush=True)
            if args.dry_run:
                continue
            if processed >= args.max_batches:
                print('Пакет завершён. Повторите эту же команду для продолжения.', flush=True)
                return
            processed += 1
            result.parent.mkdir(parents=True, exist_ok=True)
            write(OUT / 'research_progress.json', {'candidate_index': index, 'source': ref, 'status': 'extracting'})
            code = subprocess.call([sys.executable, str(BASE / 'scraper/llm_extract.py'), '--input', str(source), '--output', str(result)], cwd=BASE)
            if code != 0 or not result.exists():
                print(f'Обработка остановлена, код {code}. Позиция и готовые части сохранены.', flush=True)
                return
            qa.parent.mkdir(parents=True, exist_ok=True)
            code = subprocess.call([sys.executable, str(BASE / 'quality_checks.py'), '--input', str(result), '--report', str(qa)], cwd=BASE)
            if code:
                print('Нужна проверка результата. Он сохранён, но не отмечен завершённым.', flush=True)
                return
            write(REGISTRY_FILE, build_registry(candidates, load_imports()))
            write(done, {'input_hash': fingerprint, 'result_hash': hashlib.sha256(result.read_bytes()).hexdigest(), 'candidate_index': index, 'status': 'analyzed_not_proof_of_completeness'})
    print('Все доступные подготовленные части обработаны. Пробелы источников остаются в manifests.', flush=True)


if __name__ == '__main__':
    main()
