"""Ordered API credentials. No requests on import; secrets never enter logs/state files."""
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Credential:
    name: str
    value: str = field(repr=False)


class KeysUnavailable(RuntimeError):
    def __init__(self, provider):
        super().__init__(f'{provider}: все ключи исчерпаны или временно недоступны. Результаты сохранены; повторите запуск после восстановления квоты.')
        self.provider = provider


def load_keys(provider, env_file=None, environ=None):
    from dotenv import dotenv_values
    values = dict(dotenv_values(env_file or Path(__file__).resolve().parents[1] / '.env'))
    # A real environment variable overrides the same name in .env.
    values.update(os.environ if environ is None else environ)
    base = f'{provider.upper()}_API_KEY'
    numbered = sorted((int(m[1]), name) for name in values
                      if (m := re.fullmatch(re.escape(base) + r'_([1-9]\d*)', name)))
    names = [name for _, name in numbered] + [base]
    result, seen = [], set()
    for name in names:
        value = (values.get(name) or '').strip()
        if value and value not in seen:
            result.append(Credential(name, value))
            seen.add(value)
    return result


def limit_kind(error):
    """Only explicit quota/rate errors rotate. Schema, network and access errors do not."""
    status = getattr(error, 'status_code', None) or getattr(error, 'code', None)
    text = str(error).lower()
    if status is None:
        match = re.search(r'\b(?:api|http)\s+(\d{3})\b', text)
        status = int(match[1]) if match else None
    daily = ('perday', 'per_day', 'per day', 'daily', 'permonth', 'per_month',
             'monthly', 'credits exhausted', 'insufficient credits', 'credit balance', 'usage limit')
    if status in (402, 432) or any(marker in text for marker in daily):
        return 'quota'
    if status == 429 or 'rate limit' in text or 'resource_exhausted' in text:
        return 'rate'
    return None


def retry_seconds(error):
    raw = getattr(error, 'retry_after', None)
    if raw is not None:
        try:
            return max(1, float(raw))
        except (TypeError, ValueError):
            pass
    for pattern in (r'retry\s+in\s+([\d.]+)s', r'retryDelay[\x27\"]?\s*[:=]\s*[\x27\"]?([\d.]+)s'):
        match = re.search(pattern, str(error), re.I)
        if match:
            return max(1, float(match[1]))
    return 60


class KeyPool:
    def __init__(self, provider, credentials=None, log=None, sleep=time.sleep, now=time.monotonic):
        self.provider = provider
        self.credentials = load_keys(provider) if credentials is None else credentials
        self.active = 0
        self.disabled = set()
        self.cooldown = {}
        self.log = log or (lambda message: print(message, flush=True))
        self.sleep, self.now = sleep, now

    def call(self, operation):
        if not self.credentials:
            raise ValueError(f'Не настроены {self.provider}_API_KEY_1 или {self.provider}_API_KEY')
        attempts = 0
        while attempts < 2 * len(self.credentials):
            usable = [i for i in range(len(self.credentials)) if i not in self.disabled]
            if not usable:
                break
            ready = [i for i in usable if self.cooldown.get(i, 0) <= self.now()]
            if not ready:
                delay = min(self.cooldown[i] for i in usable) - self.now()
                # Do not hang indefinitely or retry long-lived quota errors.
                if delay > 60:
                    break
                self.log(f'[{self.provider}] Все ключи временно ограничены; ожидание {delay:.0f} с.')
                self.sleep(max(0, delay))
                continue
            index = min(ready, key=lambda i: (i - self.active) % len(self.credentials))
            credential = self.credentials[index]
            self.log(f'[{self.provider}] Запрос через {credential.name}.')
            attempts += 1
            try:
                result = operation(credential.value)
            except Exception as error:
                kind = limit_kind(error)
                if kind is None:
                    raise
                if kind == 'quota':
                    self.disabled.add(index)
                else:
                    self.cooldown[index] = self.now() + retry_seconds(error)
                self.active = (index + 1) % len(self.credentials)
                self.log(f'[{self.provider}] {credential.name}: {"квота исчерпана" if kind == "quota" else "временный лимит"}; проверяю следующий ключ.')
            else:
                self.active = index
                return result
        raise KeysUnavailable(self.provider) from None
