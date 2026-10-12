import tempfile
import unittest
import contextlib
import io
from unittest.mock import patch
from pathlib import Path
from run_gemini_sources import Checkpoint
import run_gemini_sources as runner
from excel_clinic_import import candidate_groups


class CheckpointTests(unittest.TestCase):
    def test_empty_extractor_moves_on_without_marking_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inp = root / 'input.json'
            runner.write(inp, [{'Название': n, 'Город': 'Актау', 'Адрес': 'Абая 1',
                                '2GIS_ID': str(i)} for i, n in enumerate(['Alpha', 'Beta'])])
            registry = [{'candidate_indices': [i], 'research_complete': False, 'source_gaps': ['doctors']}
                        for i in range(2)]
            def sources(index, clinic):
                return [{'url': f'https://2gis.kz/firm/{index}', 'title': '', 'content': 'x' * 200}]
            with patch.object(runner, 'BASE', root), patch.object(runner, 'INPUT', inp), \
                 patch.object(runner, 'REGISTRY_FILE', root / 'registry.json'), \
                 patch.object(runner, 'load_imports', return_value={}), \
                 patch.object(runner, 'build_registry', return_value=registry), \
                 patch.object(runner, 'local_sources', side_effect=sources), \
                 patch.object(runner.subprocess, 'call', return_value=76) as extract, \
                 patch('sys.argv', ['runner', '--indices', '0-1', '--saved-only']), \
                 contextlib.redirect_stdout(io.StringIO()):
                runner.main()
            self.assertEqual(extract.call_count, 2)
            paths = list((root / 'data/v2/gemini_saved_sources/progress').glob('*.json'))
            state = runner.read(paths[0])
            self.assertFalse(state['finished'])
            self.assertEqual(state['completed'], {})
            self.assertEqual(len(state['needs_sources']), 2)

    def test_completed_shared_between_ranges(self):
        with tempfile.TemporaryDirectory() as temp:
            a = Checkpoint(Path(temp), [11, 12])
            a.complete(11, {'2GIS_ID': 'x'}, 'attempt_finished_incomplete')
            b = Checkpoint(Path(temp), [0, 11, 12])
            self.assertTrue(b.completed(11, {'2GIS_ID': 'x'}))

    def test_main_resumes_real_index_not_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidates = [{'Название': name, 'Город': 'Алматы', 'Адрес': 'Абая 1',
                           '2GIS_ID': str(i)} for i, name in enumerate(['Alpha', 'Beta', 'Gamma'])]
            groups = candidate_groups(candidates)
            queue = [{'candidate_index': g['candidate_index'], 'name': g['candidate']['Название'],
                      'city': g['candidate']['Город'],
                      'branches': [str(b['2GIS_ID']) for b in g['branches']]} for g in groups]
            cp = Checkpoint(root / 'data/v2/gemini_saved_sources', queue)
            cp.complete(0, groups[0]['branches'][0], 'attempt_finished_incomplete')
            cp.start(1, groups[1]['branches'][0], 1)
            registry = [{'candidate_indices': [i], 'research_complete': False,
                         'source_gaps': ['services']} for i in range(3)]
            with patch.object(runner, 'BASE', root), patch.object(runner, 'read', return_value=candidates), \
                 patch.object(runner, 'load_imports', return_value={}), \
                 patch.object(runner, 'build_registry', return_value=registry), \
                 patch.object(runner, 'local_sources', return_value=[]) as collect, \
                 patch('sys.argv', ['runner', '--indices', '0-2', '--resume', '--dry-run']), \
                 contextlib.redirect_stdout(io.StringIO()) as log:
                runner.main()
            self.assertEqual([c.args[0] for c in collect.call_args_list], [1, 2])
            self.assertIn('индекс 1/2', log.getvalue())
            self.assertNotIn('[Индекс 0/2]', log.getvalue())

    def test_resume_partial_and_interrupted_branch(self):
        with tempfile.TemporaryDirectory() as temp:
            queue = [{'candidate_index': 199, 'branches': ['a', 'b']}]
            a, b = {'2GIS_ID': 'a'}, {'2GIS_ID': 'b'}
            cp = Checkpoint(Path(temp), queue)
            cp.start(199, a, 1)
            cp.complete(199, a, 'attempt_finished_incomplete')
            cp.start(199, b, 2)  # interrupt / API quota before completion
            resumed = Checkpoint(Path(temp), queue)
            self.assertTrue(resumed.completed(199, a))
            self.assertFalse(resumed.completed(199, b))
            self.assertEqual(resumed.state['active']['candidate_index'], 199)
            self.assertEqual(resumed.state['active']['branch_number'], 2)

    def test_finished_restart_and_selection_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cp = Checkpoint(root, [0, 199, 556])
            cp.state['finished'] = True
            cp.save()
            self.assertTrue(Checkpoint(root, [0, 199, 556]).state['finished'])
            self.assertFalse(Checkpoint(root, [199, 556]).state['finished'])
            self.assertFalse(Checkpoint(root, [0, 199, 556], restart=True).state['finished'])

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as temp:
            cp = Checkpoint(Path(temp), [556], readonly=True)
            cp.start(556, {'2GIS_ID': '123'}, 1)
            cp.complete(556, {'2GIS_ID': '123'}, 'no_matching_sources')
            self.assertFalse(cp.path.exists())
