"""Read-only JSON snapshots, durable last-good reads and localhost HTTP endpoints."""
import json
import threading
import time
from collections import Counter, deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from orthok_sources import source_inventory, canonical


def timestamp(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError):
        return 0


class Monitor:
    def __init__(self, root, clock=time.time):
        self.root = Path(root).resolve()
        self.clock = clock
        self.cache = {}
        self.warnings = []
        self.lock = threading.RLock()
        self.selection = None
        self.observed = set()
        self.completions = deque()
        self.started = clock()
        self.details = {}

    def read(self, name, expected, default):
        path = self.root / name
        previous = self.cache.get(name)
        try:
            stat = path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
            if previous and previous[0] == signature:
                return previous[1]
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(data, expected):
                raise ValueError('unexpected JSON type')
            # If replaced while reading, retry next poll instead of caching an inconsistent version.
            after = path.stat()
            if (after.st_mtime_ns, after.st_size) != signature:
                raise ValueError('file changed while reading')
            self.cache[name] = (signature, data)
            return data
        except FileNotFoundError:
            self.cache.pop(name, None)
            return default
        except (OSError, ValueError):
            self.warnings.append(f'{name}: файл временно недоступен или записывается; показана последняя прочитанная версия.'
                                 if previous else f'{name}: пока не удалось прочитать данные.')
            return previous[1] if previous else default

    def mtime(self, name):
        cached = self.cache.get(name)
        return cached[0][0] / 1e9 if cached else 0

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def _snapshot(self):
        self.warnings = []
        now = self.clock()
        inputs = self.read('input_snapshot.json', dict, {})
        selected = self.read('pilot_selection.json', list, [])
        results = self.read('results.json', list, [])
        logs = self.read('access_log.json', list, [])
        pending = self.read('pending_llm.json', dict, {})
        directories = self.read('directories.json', dict, {})
        inventory_file = self.read('source_inventory.json', dict, {})
        saved_inventory = inventory_file.get('clinics', {})
        queue = {str(c['clinic_id']): c for c in inputs.get('clinics', []) if isinstance(c, dict) and c.get('clinic_id')}
        chosen = {str(c['clinic_id']) for c in selected if isinstance(c, dict) and c.get('clinic_id')}
        for c in selected:
            if isinstance(c, dict) and c.get('clinic_id'):
                queue.setdefault(str(c['clinic_id']), c)
        current = {}
        dates = {}
        def add(record, mtime):
            if not isinstance(record, dict) or not record.get('clinic_id'):
                return
            cid = str(record['clinic_id'])
            date = timestamp(record.get('checked_at')) or mtime
            if cid not in dates or date >= dates[cid]:
                current[cid], dates[cid] = record, date
            queue.setdefault(cid, record)
        for record in results:
            add(record, self.mtime('results.json'))
        for path in self.root.joinpath('clinics').glob('*.json'):
            name = 'clinics/' + path.name
            add(self.read(name, dict, {}), self.mtime(name))
        if not chosen:
            self.warnings.append('Нет выбранной очереди pilot_selection.json; общее число текущего запуска неизвестно.')
        active_id, active_name = None, None
        if pending:
            try:
                context = json.loads(pending.get('prompt', '').split('INPUT:\n', 1)[1])
                clinic = context.get('clinic', {})
                active_id, active_name = clinic.get('clinic_id'), clinic.get('clinic_name')
            except (ValueError, IndexError, AttributeError):
                pass  # Directory prompt or unsupported format; do not guess an active clinic.
        pending_time = self.mtime('pending_llm.json')
        if active_id in dates and dates[active_id] > pending_time and current[active_id].get('research_status') == 'CHECKED':
            active_id, active_name = None, None
            pending = {}  # Earlier checkpoint already superseded by a successful result.
        counts = Counter()
        found = Counter()
        rows = []
        self.details = {}
        for cid, source in queue.items():
            record = current.get(cid, {})
            excluded = bool(source.get('excluded_own_company') or record.get('excluded_own_company'))
            state = 'EXCLUDED' if excluded else 'WAITING'
            if not excluded:
                if record.get('research_status') == 'CHECKED':
                    state = 'CHECKED'
                elif record.get('research_status') == 'ERROR' or record.get('errors'):
                    state = 'ERROR'
                if cid == active_id:
                    state = 'PAUSED' if pending.get('status') == 'paused' else 'PENDING'
            status = record.get('night_lenses', 'UNKNOWN') if record else None
            row = {k: record.get(k, source.get(k)) for k in (
                'clinic_name', 'city', 'brand', 'manufacturer', 'lens_price', 'pair_price', 'fitting_price',
                'production_time', 'delivery_time', 'total_order_time', 'doctor_name', 'night_lenses_confidence',
                'current_status_confidence', 'checked_at', 'errors')}
            evidence = record.get('evidence', [])
            bundle = self.read('sources/' + cid + '.json', dict, {}) if record or cid in chosen else {}
            inventory = source_inventory(source, bundle, evidence)
            inventory = [s for s in inventory if s['status'] in ('candidate','confirmed','discovered')]
            urls = {canonical(p['source_url']) for p in inventory}
            for item in saved_inventory.get(cid, []):
                if canonical(item['source_url']) not in urls:
                    inventory.append(item)
                    urls.add(canonical(item['source_url']))
            inventory.sort(key=lambda p: (p['status']=='excluded', not p['relevant'], -p['priority'], p['source_url']))
            # A live accepted source supersedes its older offline candidate status.
            accepted_urls = {canonical(s['source_url']) for s in evidence}
            for item in inventory:
                if canonical(item['source_url']) in accepted_urls and item['status'] != 'excluded':
                    item['status'] = 'confirmed'
            if record.get('identity_review_required'):
                self.warnings.append(f"{row['clinic_name']}: прежние источники отклонены; нужна проверка принадлежности. Завершение обработки не означает успешную проверку качества.")
            row.update(clinic_id=cid, state=state, night_lenses=status, selected=cid in chosen,
                       sources=len(evidence), facts=sum(len(s.get('facts', [])) for s in evidence),
                       discovered_sources=len(inventory), candidate_sources=sum(s['status']=='candidate' for s in inventory),
                       updated=dates.get(cid, 0), excluded=excluded,
                       coverage=record.get('coverage', {}))
            rows.append(row)
            self.details[cid] = {'row': row, 'result': record, 'evidence': evidence, 'inventory': inventory}
            if cid not in chosen:
                continue
            counts[state] += 1
            found['discovered'] += len(inventory)
            found['candidates'] += sum(s['status']=='candidate' for s in inventory)
            if state == 'CHECKED':
                counts[status if status in ('YES', 'NO', 'UNKNOWN') else 'UNKNOWN'] += 1
                for key in ('brand', 'manufacturer', 'production_time', 'delivery_time'):
                    found[key] += bool(record.get(key) and record[key] != 'UNKNOWN')
                found['price'] += any(record.get(k) and record[k] != 'UNKNOWN' for k in ('lens_price','pair_price','fitting_price','diagnostics_price','kit_price'))
                found['official'] += any(s.get('official_verified') and s.get('source_trust') == 'HIGH' for s in evidence)
                found['sources'] += row['sources']
                found['facts'] += row['facts']
        target = len(chosen) - counts['EXCLUDED'] if chosen else None
        done_ids = {r['clinic_id'] for r in rows if r['selected'] and r['state'] == 'CHECKED'}
        signature = tuple(sorted(chosen))
        if signature != self.selection:
            self.selection, self.observed, self.started = signature, done_ids, now
            self.completions.clear()
        else:
            self.completions.extend(now for _ in done_ids - self.observed)
            self.observed |= done_ids
        while self.completions and self.completions[0] < now - 600:
            self.completions.popleft()
        span = min(600, now - self.started)
        rate = len(self.completions) * 60 / span if span >= 60 and len(self.completions) >= 2 else None
        remaining = max(0, target - counts['CHECKED']) if target is not None else None
        recent_activity = max([self.mtime(n) for n in ('results.json','access_log.json','pending_llm.json')] + list(dates.values()) + [0])
        age = max(0, now - recent_activity) if recent_activity else None
        phase = ('Выбранная очередь завершена' if target and not remaining and not pending else
                 'Сохранена пауза LLM' if pending.get('status') == 'paused' else
                 'Есть незавершённый LLM-запрос' if pending else
                 'Файлы недавно обновлялись' if age is not None and age < 120 else 'Нет свежих записей')
        safe_logs = [{k: e.get(k) for k in ('at','operation','status','query','url','method','error','provider','reason')}
                     for e in logs[-40:] if isinstance(e, dict)]
        access = Counter(e.get('status') for e in logs if isinstance(e, dict) and e.get('operation') == 'scrape')
        rows.sort(key=lambda r: (not r['selected'], {'PENDING':0,'PAUSED':0,'ERROR':1,'CHECKED':2}.get(r['state'],3), -r['updated']))
        return {'at': now, 'data_dir': str(self.root), 'total': target, 'base_total': len(queue),
                'unassigned_sources': len(inventory_file.get('unassigned_sources', [])),
                'counts': dict(counts), 'found': dict(found), 'remaining': remaining,
                'percent': round(100 * counts['CHECKED'] / target, 1) if target else 0,
                'phase': phase, 'activity_age': age, 'last_activity': recent_activity,
                'pending': {'clinic_id': active_id, 'clinic_name': active_name, 'status': pending.get('status'),
                            'age': max(0, now-pending_time) if pending else None, 'http_status': pending.get('http_status')},
                'rate_per_minute': rate, 'eta_minutes': remaining/rate if rate and remaining is not None else None,
                'rows': rows, 'events': list(reversed(safe_logs)), 'source_access': dict(access),
                'directory_organizations': len(directories.get('organizations', [])),
                'warnings': self.warnings, 'recent': sorted((r for r in rows if r['selected'] and r['state']=='CHECKED'), key=lambda r:-r['updated'])[:5]}


def make_server(root, port=8001):
    monitor = Monitor(root)
    page = Path(__file__).with_name('dashboard.html').read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            status, mime = 200, 'application/json; charset=utf-8'
            if url.path == '/':
                body, mime = page, 'text/html; charset=utf-8'
            elif url.path == '/api/state':
                body = json.dumps(monitor.snapshot(), ensure_ascii=False).encode()
            elif url.path == '/api/clinic':
                with monitor.lock:
                    monitor.snapshot()
                    detail = monitor.details.get(parse_qs(url.query).get('id', [''])[0])
                    status = 200 if detail else 404
                    body = json.dumps(detail or {'error':'Клиника не найдена'}, ensure_ascii=False).encode()
            else:
                status, body = 404, b'Not found'
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    server.monitor = monitor
    return server


def serve(root, port):
    server = make_server(root, port)
    print(f'Мониторинг: http://127.0.0.1:{server.server_port}\nТолько чтение: {Path(root).resolve()}\nОбновление каждые 3 секунды. Ctrl+C останавливает только dashboard.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
