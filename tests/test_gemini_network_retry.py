import ast
import contextlib
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import httpx


class NetworkRetryTests(unittest.TestCase):
    def scope(self, errors):
        path = Path(__file__).resolve().parents[1] / 'scraper/llm_extract.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {'is_daily_gemini_quota_error', 'is_retryable_gemini_error', 'generate_clinic_research'}
        body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        call = Mock(side_effect=errors)
        scope = {'httpx': httpx, 'client': SimpleNamespace(models=SimpleNamespace(generate_content=call)),
                 'ClinicResearch': SimpleNamespace(model_json_schema=lambda: {}),
                 'MAX_GENERATION_ATTEMPTS': 3, 'RETRY_MAX_DELAY_SECONDS': 30,
                 'RETRY_INITIAL_DELAY_SECONDS': 5, 'get_retry_delay_seconds': lambda _: None,
                 'random': SimpleNamespace(uniform=lambda *_: 0), 'time': SimpleNamespace(sleep=Mock())}
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec'), scope)
        return scope, call

    def test_connection_reset_then_success(self):
        expected = object()
        scope, call = self.scope([httpx.ReadError('[Errno 10054] connection reset'), expected])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIs(scope['generate_clinic_research']('same prompt'), expected)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args_list[0], call.call_args_list[1])

    def test_persistent_network_failure_is_bounded(self):
        scope, call = self.scope(httpx.ReadError('connection reset'))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(httpx.ReadError):
            scope['generate_clinic_research']('prompt')
        self.assertEqual(call.call_count, 3)

    def test_daily_quota_and_invalid_input_not_retried(self):
        for error in (ValueError('RequestsPerDay quota'), ValueError('invalid schema')):
            scope, call = self.scope(error)
            with self.assertRaises(ValueError):
                scope['generate_clinic_research']('prompt')
            self.assertEqual(call.call_count, 1)
