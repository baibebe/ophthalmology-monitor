"""Offline source inventory and discovery ranking; no network or LLM imports."""
import re
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

ORTHO = re.compile(r'ночн\w*\s+линз|ортокерат|ortho[ -]?k|ортолинз|ок[ -]?линз|түнгі\s+линз', re.I)
WRONG_POSTS = {'DaNL8kix9zj', 'DZ-FGiks6jR'}
LOW_VALUE_HOSTS = ('spravker.ru', 'jsprav.ru', 'gorodella.com', 'mestam.info', 'spravka.kz', 'urbanplaces.su')
CITY_ALIASES = {
    'актау': ('актау', 'aktau'), 'астана': ('астана', 'astana', 'нур султан', 'nur sultan'),
    'алматы': ('алматы', 'almaty', 'алма ата'), 'костанай': ('костанай', 'kostanay', 'костанай'),
    'шымкент': ('шымкент', 'shymkent'), 'актобе': ('актобе', 'aktobe'),
    'караганда': ('караганда', 'karaganda'), 'атырау': ('атырау', 'atyrau'),
}


def phrase(needle, text):
    return bool(needle and ' '+norm(needle)+' ' in ' '+norm(text)+' ')


def geography(page):
    """Hints from source content only; never from the search query."""
    return _geography(page.get('url',''), page.get('title',''), page.get('content',''))


@lru_cache(maxsize=1024)
def _geography(url, title, content):
    page = {'url':url,'title':title,'content':content}
    host = (urlparse(page.get('url', '')).hostname or '').lower()
    body = page.get('title', '')+' '+page.get('content', '')
    cities = [city for city, aliases in CITY_ALIASES.items() if any(phrase(a, body) for a in aliases)]
    local = host.endswith(('.kz', '.қаз')) or bool(cities) or any(phrase(s, body) for s in ('казахстан', 'kazakhstan', 'қазақстан'))
    map_host = host in ('yandex.ru', 'www.yandex.ru', 'maps.google.com', '2gis.ru')
    foreign_domain = host.endswith(('.au', '.ua', '.ru', '.by', '.uk', '.us', '.ca')) and not (map_host and local)
    foreign_place = any(phrase(s, body) for s in ('australia', 'melbourne', 'coburg', 'австралия', 'мельбурн', 'украина', 'україна', 'київ', 'киев'))
    language = 'kk' if re.search('[әғқңөұүһі]', body, re.I) else 'ru_or_cyrillic' if re.search('[а-я]', body, re.I) else 'other_or_unknown'
    return {'country': 'KZ' if local and not foreign_domain else 'FOREIGN' if foreign_domain or foreign_place else 'UNKNOWN',
            'cities': cities, 'language_hint': language, 'country_conflict': bool(local and foreign_domain)}


def source_scope(page, clinic):
    """Route discovery; unassigned/foreign pages never become clinic candidates."""
    return _source_scope(page.get('url',''),page.get('title',''),page.get('content',''),
                         clinic.get('clinic_name',''),clinic.get('city',''))


@lru_cache(maxsize=2048)
def _source_scope(url, title, content, clinic_name, clinic_city):
    page={'url':url,'title':title,'content':content}
    clinic={'clinic_name':clinic_name,'city':clinic_city}
    url = page.get('url', '')
    host = (urlparse(url).hostname or '').removeprefix('www.')
    if wrong_source(clinic, url):
        return 'excluded', 'user_reported_other_clinic_and_city'
    geo = geography(page)
    if geo['country'] == 'FOREIGN':
        return 'excluded', 'foreign_geography'
    if any(host == h or host.endswith('.'+h) for h in LOW_VALUE_HOSTS):
        if not ORTHO.search(page.get('content', '')):
            return 'low_value', 'duplicate_directory_without_orthok'
    path = urlparse(url).path
    if host in ('yandex.kz','yandex.ru','2gis.kz'):
        if '/category/' in path:
            return 'unassigned', 'map_category_not_clinic'
        if '/gallery' in path or '/tab/photos' in path:
            return 'low_value', 'photo_gallery_without_service_text'
    name = norm(clinic.get('clinic_name', '').split(',')[0])
    city = norm(clinic.get('city', ''))
    compact = name.replace(' ', '')
    named_domain = len(compact) >= 5 and host.split('.')[0] == compact
    content = page.get('title', '')+' '+page.get('content', '')
    city_match = any(phrase(a, content) for a in CITY_ALIASES.get(city, (city,)))
    if geo['cities'] and city in CITY_ALIASES and not city_match:
        return 'excluded', 'different_city'
    social = any(host == h or host.endswith('.'+h) for h in ('instagram.com','facebook.com','tiktok.com','vk.com','youtube.com'))
    if social:
        # Opaque post URLs and blended excerpts cannot establish the author.
        handle = urlparse(url).path.strip('/').split('/')[0]
        compact_handle = re.sub(r'[^a-zа-я0-9]', '', handle.lower())
        if compact and compact in compact_handle and city_match and handle not in ('p','reel','reels','popular','explore','watch'):
            return 'scoped', 'profile_name_city_hint'
        return 'unassigned', 'social_author_not_verified'
    if named_domain and geo['country'] == 'KZ':
        return 'scoped', 'named_kz_site_hint'
    if phrase(name, content) and city_match and geo['country'] == 'KZ':
        return 'scoped', 'name_city_in_source'
    return 'unassigned', 'clinic_identity_not_established'


def norm(value):
    return re.sub(r'[^\w]+', ' ', str(value).casefold().replace('ё', 'е')).strip()


def canonical(url):
    p = urlparse(url)
    query = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid')
             and not ((p.hostname or '').endswith('instagram.com') and k in ('hl','igsh'))]
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip('/') or '/', '', urlencode(query), ''))


def wrong_source(clinic, url):
    p = urlparse(url)
    return (norm(clinic.get('clinic_name', '').split(',')[0]) == 'focus optic'
            and norm(clinic.get('city', '')) == 'актау'
            and (p.hostname or '').removeprefix('www.') == 'instagram.com'
            and p.path.rstrip('/').split('/')[-1] in WRONG_POSTS)


def page_priority(page, clinic):
    """Discovery hints only: never used as evidence of ownership."""
    scope, _ = source_scope(page, clinic)
    if scope in ('excluded', 'low_value'):
        return -1000
    name = norm(clinic.get('clinic_name', '').split(',')[0])
    city = norm(clinic.get('city', ''))
    content = norm(page.get('title', '') + ' ' + page.get('content', ''))
    host = urlparse(page['url']).hostname or ''
    compact = name.replace(' ', '')
    named_domain = len(compact) >= 5 and host.removeprefix('www.').split('.')[0] == compact
    seed = page['url'] in clinic.get('seed_urls', [])
    return (80 * named_domain + 45 * bool(phrase(name, content))
            + 15 * bool(city and city != 'unknown' and city in content) + 20 * seed
            + 10 * bool(ORTHO.search(content)) + 8 * host.endswith('.kz'))


def source_inventory(clinic, bundle, evidence=()):
    confirmed = {canonical(s['source_url']) for s in evidence}
    reasons = {}
    for r in bundle.get('rejected', []):
        url = r.get('source_url') or r.get('source', {}).get('source_url')
        if url:
            reasons.setdefault(canonical(url), []).append(r.get('reason', 'unverified'))
    unique = {}
    for page in bundle.get('pages', []):
        url = page.get('url', '')
        if not url.startswith(('https://', 'http://')):
            continue
        key = canonical(url)
        old = unique.get(key)
        rank = {'url_only': 0, 'search_excerpt': 1, 'full_page': 2}
        if old and rank.get(old.get('text_scope'), 0) >= rank.get(page.get('text_scope'), 0):
            continue
        unique[key] = page
    result = []
    for key, p in unique.items():
        text = p.get('content', '')
        match = ORTHO.search(text)
        relevant = bool(match or ORTHO.search(p.get('title', '')))
        scope, scope_reason = source_scope(p, clinic)
        status = scope if scope != 'scoped' else 'confirmed' if key in confirmed else 'candidate' if relevant else 'discovered'
        reason = (scope_reason if scope != 'scoped' else
                  'accepted_evidence' if key in confirmed else
                  'original_not_loaded' if p.get('text_scope') != 'full_page' else 'identity_or_fact_not_confirmed')
        start = max(0, match.start()-180) if match else 0
        result.append({'source_url': p['url'], 'title': p.get('title', ''), 'status': status,
                       'relevant': relevant, 'reason': reason, 'rejection_reasons': list(dict.fromkeys(reasons.get(key, []))),
                       'text_scope': p.get('text_scope', 'url_only'), 'excerpt': text[start:start+1400],
                       'access_limitation': p.get('access_limitation'), 'retrieved_at': p.get('retrieved_at'),
                       'query': p.get('query'), 'discovery_method': p.get('discovery_method'),
                       'discovered_for': p.get('discovered_for', []), 'priority': page_priority(p, clinic)})
    return sorted(result, key=lambda p: (p['status'] == 'excluded', not p['relevant'], -p['priority'], p['source_url']))


def shared_pages(root):
    """Reuse local fetched documents across clinics, preserving discovery origin."""
    pages = {}
    for path in sorted((Path(root) / 'sources').glob('*.json')):
        try:
            bundle = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        for p in bundle.get('pages', []):
            if p.get('text_scope') != 'full_page':
                continue
            key = canonical(p['url'])
            entry = pages.setdefault(key, {**p, 'discovered_for': []})
            origin = bundle.get('clinic', {}).get('clinic_name', path.stem)
            if origin not in entry['discovered_for']:
                entry['discovered_for'].append(origin)
    return list(pages.values())


def related_pages(clinic, pages):
    name = norm(clinic['clinic_name'].split(',')[0])
    city = norm(clinic.get('city', ''))
    compact = name.replace(' ', '')
    for page in pages:
        if source_scope(page, clinic)[0] != 'scoped':
            continue
        host = (urlparse(page['url']).hostname or '').removeprefix('www.')
        text = norm(page.get('title', '')+' '+page.get('content', ''))
        if (len(compact) >= 5 and host.split('.')[0] == compact) or (
                name and name in text and city not in ('', 'unknown') and city in text):
            yield dict(page)
