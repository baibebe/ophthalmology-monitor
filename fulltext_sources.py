"""Full-text provenance, identity checks and lossless batching (no network)."""
import hashlib
import re
from urllib.parse import urlparse, urlunparse


def best_text(page):
    """Prefer the fullest saved textual representation, never raw HTML here."""
    variants = [(k, page.get(k)) for k in ('markdown', 'raw_content', 'content', 'snippet')]
    variants = [(k, v) for k, v in variants if isinstance(v, str) and v.strip()]
    return max(variants, key=lambda pair: len(pair[1])) if variants else ('', '')


def canonical_url(url):
    p = urlparse(str(url).strip())
    return urlunparse(p._replace(fragment=''))


def url_issue(url):
    p = urlparse(url)
    host, path = (p.hostname or '').lower(), p.path.lower()
    if p.scheme not in ('https', 'http') or not host:
        return 'invalid_url'
    if host == 'vision.kz' or host.endswith('.vision.kz') or 'astanavision' in host:
        return 'excluded_organization'
    if path.endswith(('.avif', '.jpg', '.jpeg', '.gif', '.png', '.svg', '.ico', '.mp4', '.mp3', '.webp', '.zip', '.exe')):
        return 'binary_asset'
    if any(s in path for s in ('/tiles', '/clck/', '/search', '/list/', '/category/', '/gallery/')):
        return 'navigation_or_listing'
    return None


def norm(value):
    return re.sub(r'[^\w]+', ' ', str(value).casefold().replace('ё', 'е')).strip()


def identity(page, clinic):
    """Return a decision, never accept a brand mentioned only in a neighbour card."""
    url = page.get('url', '')
    issue = url_issue(url)
    if issue:
        return issue
    p = urlparse(url)
    title = norm(page.get('title', ''))
    text = norm(best_text(page)[1])
    brand = norm(clinic['Название'].split(',')[0])
    if any(s in title for s in ('astana vision', 'астана вижн', 'астана визион')):
        return 'excluded_organization'
    if re.search(r'(^|\.)2gis\.(kz|ru|com)$', p.hostname or ''):
        match = re.search(r'/firm/(\d+)(?:/|$)', p.path)
        if not match or match[1] != str(clinic.get('2GIS_ID')):
            return 'other_branch'
        if '/tab/reviews' in p.path:
            return 'reviews_require_verification'
        return 'matched_2gis_id'
    if not title or brand not in title:
        return 'needs_identity_review'
    combined = title + ' ' + text
    city = norm(clinic['Город'])
    address = norm(clinic.get('Адрес', ''))
    numbers = re.findall(r'\b\d+\w*\b', address)
    street = [w for w in address.split() if len(w) > 3 and w not in {'улица', 'проспект', 'микрорайон'} and not w[0].isdigit()]
    if city and city in combined and numbers and all(re.search(r'\b' + re.escape(n) + r'\b', combined) for n in numbers) and (not street or any(w in combined for w in street)):
        return 'matched_name_city_address'
    return 'needs_identity_review'


def page_from_capture(capture):
    response = capture['response']
    meta = response.get('metadata') or {}
    return {'url': capture['url'], 'title': meta.get('title') or '',
            'content': response.get('markdown') or '', 'capture_status': capture['status']}


def lossless_batches(clinic, pages, budget=60000):
    """Every character occurs once; chunks include offsets and the original URL."""
    if budget < 1000:
        raise ValueError('Text budget must be at least 1000')
    batches, current, size = [], [], 0
    for page in pages:
        content = page['content']
        offset = 0
        while offset < len(content):
            take = min(budget - size, len(content) - offset)
            if offset + take < len(content):
                boundary = content.rfind('\n\n', offset, offset + take)
                if boundary > offset + take // 2:
                    take = boundary + 2 - offset
            piece = {**page, 'content': content[offset:offset + take],
                     'char_start': offset, 'char_end': offset + take, 'source_chars': len(content)}
            current.append(piece)
            size += take
            offset += take
            if size == budget:
                batches.append(current)
                current, size = [], 0
    if current:
        batches.append(current)
    return [{'clinic': clinic, 'pages': batch, 'text_policy': 'lossless_verified',
             'max_sources': len(batch), 'source_chars': sum(len(p['content']) for p in batch),
             'batch_number': n, 'batch_count': len(batches)} for n, batch in enumerate(batches, 1)]


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()
