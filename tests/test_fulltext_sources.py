import ast
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fulltext_sources import best_text, identity, lossless_batches
import fulltext_refresh as refresh


class FulltextTests(unittest.TestCase):
    def test_long_variant_wins_over_snippet(self):
        self.assertEqual(best_text({'content': 'short', 'raw_content': 'full text much longer'})[0], 'raw_content')

    def test_every_character_reaches_batches_in_order(self):
        a = ('Врачи Иванов\n\nУслуги ОКТ\n\n' * 12000) + 'ПОСЛЕДНИЙ ВРАЧ'
        b = 'Детская офтальмология' * 10000
        pages = [{'url': 'https://example.org/a', 'content': a}, {'url': 'https://example.org/b', 'content': b}]
        batches = lossless_batches({}, pages)
        self.assertGreater(len(batches), 2)
        self.assertTrue(all(x['source_chars'] <= 60000 for x in batches))
        for p in pages:
            rebuilt = ''.join(piece['content'] for batch in batches for piece in batch['pages'] if piece['url'] == p['url'])
            self.assertEqual(rebuilt, p['content'])

    def test_neighbour_clinic_in_footer_does_not_match(self):
        clinic = {'Название': 'KaspiiKoz', 'Город': 'Актау', 'Адрес': '17-й микрорайон, 203', '2GIS_ID': '123'}
        p = {'url': 'https://ydoc.kz/asklepiy', 'title': 'Клиника Асклепий Актау',
             'content': 'Похожие клиники: KaspiiKoz Актау 17-й микрорайон 203'}
        self.assertEqual(identity(p, clinic), 'needs_identity_review')
        self.assertEqual(identity({'url': 'https://2gis.kz/firm/456'}, clinic), 'other_branch')

    def test_fulltext_extractor_does_not_drop_verified_social_or_tail(self):
        # Execute only this dependency-free function: no API client initialization.
        tree = ast.parse((refresh.BASE / 'scraper/llm_extract.py').read_text(encoding='utf-8'))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'build_sources')
        scope = {'MAX_TOTAL_SOURCE_CHARS': 60000}
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<build_sources>', 'exec'), scope)
        text = 'a' * 40000 + 'Хирургия в конце страницы'
        page = {'url': 'https://www.instagram.com/clinic', 'content': text, 'identity_verified': True}
        with contextlib.redirect_stdout(io.StringIO()):
            _, pages, rendered = scope['build_sources']({'clinic': {}, 'pages': [page], 'text_policy': 'lossless_verified'})
        self.assertEqual(len(pages), 1)
        self.assertIn(text, rendered)
        with self.assertRaises(ValueError):
            scope['build_sources']({'clinic': {}, 'pages': [{**page, 'content': 'a' * 60001}], 'text_policy': 'lossless_verified'})

    def test_capture_to_inputs_keeps_all_text_and_short_warning(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            out = base / 'fulltext'
            clinic = {'Название': 'Example', 'Город': 'Актау', 'Адрес': 'Абая 1', '2GIS_ID': '123'}
            url = 'https://2gis.kz/firm/123'
            text = 'Контакты\n\nРеклама\n\nУслуги: ОКТ\n\n' * 6000
            with patch.object(refresh, 'BASE', base), patch.object(refresh, 'OUT', out):
                refresh.write(refresh.capture_path(url), {'url': url, 'status': 'captured', 'response': {'markdown': text}})
                manifest = {'candidate_index': 15, 'clinic': clinic, 'sources': [{'url': url}]}
                refresh.prepare(manifest)
                self.assertEqual(manifest['prepared_chars'], len(text))
                self.assertEqual(manifest['captured_accepted_chars'], len(text))
                self.assertGreater(len(manifest['prepared_batches']), 1)
                self.assertEqual(''.join(p['content'] for ref in manifest['prepared_batches'] for p in refresh.read(base / ref)['pages']), text)


if __name__ == '__main__':
    unittest.main()
