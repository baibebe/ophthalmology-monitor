import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from orthok_research import ResearchIO, ResearchPaused, DIRECTORY_SCHEMA, read, fingerprint, run_cli
from scraper.api_keys import Credential


class Unavailable(Exception):
    code = 503


class ResumeTests(unittest.TestCase):
    def test_503_saves_exact_request_and_resumes_it(self):
        with tempfile.TemporaryDirectory() as folder, patch('scraper.api_keys.load_keys', return_value=[Credential('GEMINI_API_KEY_1', 'fake')]), contextlib.redirect_stdout(io.StringIO()):
            engine = ResearchIO(Path(folder), 'gemini')
            pending = Path(folder) / 'pending_llm.json'
            with patch.object(engine, '_llm_request', side_effect=Unavailable('high demand')):
                with self.assertRaises(ResearchPaused):
                    engine.llm('same full source text', DIRECTORY_SCHEMA)
            request = read(pending)
            self.assertEqual(request['prompt'], 'same full source text')
            self.assertEqual(request['schema'], DIRECTORY_SCHEMA)
            self.assertEqual(request['http_status'], 503)
            self.assertEqual(engine.gemini_keys.disabled, set())
            # Simulate a fresh process. Resume must send the original complete request.
            fresh = ResearchIO(Path(folder), 'gemini')
            with patch.object(fresh, '_llm_request', return_value={'organizations': [], 'next_urls': []}) as call:
                fresh.resume_pending()
            call.assert_called_once_with('same full source text', DIRECTORY_SCHEMA)
            self.assertFalse(pending.exists())

    def test_schema_error_is_not_mislabeled_as_overload(self):
        with tempfile.TemporaryDirectory() as folder, patch('scraper.api_keys.load_keys', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            engine = ResearchIO(Path(folder))
            with patch.object(engine, '_llm_request', side_effect=ValueError('invalid schema')):
                with self.assertRaises(ValueError):
                    engine.llm('text', DIRECTORY_SCHEMA)

    def test_cli_pause_has_nonzero_exit_and_no_traceback(self):
        output = io.StringIO()
        with patch('orthok_research.main', side_effect=ResearchPaused('HTTP 503; запрос сохранён')), contextlib.redirect_stdout(output):
            self.assertEqual(run_cli(), 3)
        self.assertIn('ПАУЗА', output.getvalue())
        self.assertNotIn('Traceback', output.getvalue())
