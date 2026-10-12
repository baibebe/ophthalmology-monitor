import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scraper.api_keys import Credential, KeyPool, KeysUnavailable, load_keys, limit_kind
from discover_quality_sources import TavilyHttpClient, TavilyAPIError


class LimitError(Exception):
    def __init__(self, message='quota RequestsPerDay', code=429, retry_after=2):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


class RotationTests(unittest.TestCase):
    def keys(self):
        return [Credential(f'GEMINI_API_KEY_{i}', f'secret-{i}') for i in range(1, 4)]

    def test_numeric_order_empty_dedup_and_legacy(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / '.env'
            env.write_text('GEMINI_API_KEY_10="ten"\nGEMINI_API_KEY_2=two\nGEMINI_API_KEY_1=\nGEMINI_API_KEY=two\n', encoding='utf8')
            keys = load_keys('GEMINI', env, environ={'GEMINI_API_KEY_2': 'override'})
            self.assertEqual([k.value for k in keys], ['override', 'ten', 'two'])
            self.assertNotIn('override', repr(keys))

    def test_daily_quota_advances_and_sticks_without_disclosing_values(self):
        messages = []
        pool = KeyPool('GEMINI', self.keys(), log=messages.append)
        operation = Mock(side_effect=[LimitError(), 'ok', 'next'])
        self.assertEqual(pool.call(operation), 'ok')
        self.assertEqual(pool.call(operation), 'next')
        self.assertEqual([c.args[0] for c in operation.call_args_list], ['secret-1', 'secret-2', 'secret-2'])
        self.assertNotIn('secret-', ' '.join(messages))

    def test_all_exhausted_is_bounded_and_never_retries_dead_keys(self):
        pool = KeyPool('GEMINI', self.keys(), log=lambda _: None)
        operation = Mock(side_effect=LimitError())
        for _ in range(2):
            with self.assertRaises(KeysUnavailable):
                pool.call(operation)
        self.assertEqual(operation.call_count, 3)

    def test_temporary_limit_rotates_then_returns_after_cooldown(self):
        clock = [0.0]
        pool = KeyPool('GEMINI', self.keys()[:2], log=lambda _: None,
                       now=lambda: clock[0], sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds))
        operation = Mock(side_effect=[LimitError('rate limit'), LimitError('rate limit'), 'ok'])
        self.assertEqual(pool.call(operation), 'ok')
        self.assertEqual(clock[0], 2)
        self.assertEqual([c.args[0] for c in operation.call_args_list], ['secret-1', 'secret-2', 'secret-1'])

    def test_nonquota_failure_does_not_consume_other_keys(self):
        for error in (ValueError('invalid schema'), ConnectionError('network'), LimitError('permission denied', 403)):
            operation = Mock(side_effect=error)
            pool = KeyPool('GEMINI', self.keys(), log=lambda _: None)
            with self.assertRaises(type(error)):
                pool.call(operation)
            self.assertEqual(operation.call_count, 1)

    def test_tavily_quota_codes(self):
        for code in (402, 432):
            self.assertEqual(limit_kind(TavilyAPIError(code)), 'quota')
        self.assertEqual(limit_kind(TavilyAPIError(429)), 'rate')
        self.assertIsNone(limit_kind(TavilyAPIError(500)))

    def test_tavily_real_adapter_retains_status_without_body_or_key(self):
        from urllib.error import HTTPError
        error = HTTPError('https://api.tavily.com/search', 432, 'quota', {'retry-after': '12'}, io.BytesIO(b'secret-body'))
        with patch('discover_quality_sources.urlopen', side_effect=error):
            with self.assertRaises(TavilyAPIError) as caught:
                TavilyHttpClient('secret-key').search(query='same query', max_results=6, search_depth='advanced')
        self.assertEqual(caught.exception.status_code, 432)
        self.assertEqual(caught.exception.retry_after, '12')
        self.assertNotIn('secret', str(caught.exception))

    def test_search_integration_retries_same_query_and_caches_success(self):
        from orthok_research import ResearchIO
        with tempfile.TemporaryDirectory() as folder, patch('scraper.api_keys.load_keys', return_value=self.keys()[:2]), contextlib.redirect_stdout(io.StringIO()):
            engine = ResearchIO(Path(folder))
            calls = []
            def factory(key):
                def search(**kwargs):
                    calls.append((key, kwargs))
                    if key == 'secret-1':
                        raise TavilyAPIError(432)
                    return {'results': [{'url': 'https://example.kz', 'content': 'Подбор ночных линз'}]}
                return SimpleNamespace(search=search)
            with patch('orthok_research.TavilyHttpClient', side_effect=factory):
                first = engine.search('clinic query', 'direct_clinic_search')
                second = engine.search('clinic query', 'direct_clinic_search')
                self.assertEqual(len(first), 1)
                self.assertEqual(first, second)  # A resume must preserve the LLM cache fingerprint.
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][1], calls[1][1])

    def test_gemini_integration_retries_same_prompt_and_schema(self):
        from orthok_research import ResearchIO, DIRECTORY_SCHEMA
        from scraper import llm_extract
        response = SimpleNamespace(text=json.dumps({'organizations': [], 'next_urls': []}))
        calls = []
        def factory(api_key):
            def generate_content(**kwargs):
                calls.append((api_key, kwargs))
                if api_key == 'secret-1':
                    raise LimitError()
                return response
            return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        with tempfile.TemporaryDirectory() as folder, patch('scraper.api_keys.load_keys', return_value=self.keys()[:2]), contextlib.redirect_stdout(io.StringIO()), patch.object(llm_extract.genai, 'Client', side_effect=factory):
            engine = ResearchIO(Path(folder), 'gemini')
            self.assertEqual(engine.llm('prompt', DIRECTORY_SCHEMA), {'organizations': [], 'next_urls': []})
            engine.llm('prompt', DIRECTORY_SCHEMA)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1], calls[1][1])

    def test_groq_schema_mode_is_strict_and_leaves_input_schema_unchanged(self):
        from scraper import llm_extract_groq as groq
        from orthok_research import DIRECTORY_SCHEMA
        schema_before = json.dumps(DIRECTORY_SCHEMA, sort_keys=True)
        response = Mock(ok=True)
        response.json.return_value = {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"organizations":[],"next_urls":[]}'}}]}
        with patch.object(groq, 'GROQ_MODEL', 'openai/gpt-oss-120b'), patch.object(groq, 'wait_for_success_window'), patch.object(groq, 'save_last_success_at'), patch.object(groq.requests, 'post', return_value=response) as post:
            groq.generate_with_groq('prompt', 'not-real', response_schema=DIRECTORY_SCHEMA)
        fmt = post.call_args.kwargs['json']['response_format']
        self.assertEqual(fmt['type'], 'json_schema')
        self.assertTrue(fmt['json_schema']['strict'])
        self.assertFalse(fmt['json_schema']['schema']['properties']['organizations']['items']['additionalProperties'])
        self.assertEqual(json.dumps(DIRECTORY_SCHEMA, sort_keys=True), schema_before)


if __name__ == '__main__':
    unittest.main()
