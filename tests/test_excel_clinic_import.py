import contextlib
import io
import unittest
from unittest.mock import patch

import excel_clinic_import as imp
import run_gemini_sources as runner


def candidate(index, city='Астана', name='Optima, клиника микрохирургии глаза'):
    return {'Индекс': index, 'Название': name, 'Город': city, 'Адрес': f'Абая, {index+1}',
            '2GIS_ID': str(100+index), 'Адреса_филиалов': [f'Абая, {index+1}']}


def record(name='Иванов Иван', services=None):
    return {'Название': 'Optima', 'Город': 'Астана', 'Адрес': 'Абая, 1',
            'Врачи': [{'Имя': name}], 'Количество_врачей': 1,
            'Услуги': ['Консультация офтальмолога'] if services is None else services}


class ImportTests(unittest.TestCase):
    def test_same_city_groups_only(self):
        groups = imp.candidate_groups([candidate(0), candidate(1), candidate(2, 'Алматы')])
        self.assertEqual([g['candidate_indices'] for g in groups], [[0, 1], [2]])
        self.assertEqual(len(groups[0]['branches']), 2)

    def test_mixed_script_name_and_nii(self):
        self.assertEqual(imp.name_key('Оptimа, клиника'), imp.name_key('Клиника микрохирургии глаза Optima'))
        self.assertEqual(imp.name_key('Казахский НИИ глазных болезней'), imp.name_key('Казахский научно-исследовательский институт глазных болезней'))

    def test_doctor_union_not_sum_and_all_services(self):
        a, b = record(), record(services=['ОКТ'])
        b['Врачи'].append({'Имя': 'Петров Петр'})
        b['Количество_врачей'] = 2
        merged = imp.merge_profiles([a, b], candidate(0))
        self.assertEqual(merged['Количество_врачей'], 2)
        self.assertEqual(len(merged['Услуги']), 2)
        self.assertTrue(merged['research_complete'])

    def test_missing_and_mismatched_counts_do_not_skip(self):
        for r in [record(services=[]), {**record(), 'Врачи': []}, {**record(), 'Количество_врачей': 0},
                  {**record(), 'excel_count_check': {'declared': 3, 'named': 1, 'matches': False}}]:
            self.assertFalse(imp.merge_profiles([r])['research_complete'])

    def test_excel_row_number_is_not_candidate_index(self):
        g = imp.candidate_groups([candidate(0, 'Алматы'), candidate(1)])
        profile = {**record(), '2GIS_ID': '', 'candidate_index': 0}
        matched, method = imp.match_import(profile, g)
        self.assertEqual(matched['candidate_index'], 1)

    def test_complete_org_never_collects_sources(self):
        c = candidate(0)
        complete = imp.merge_profiles([record()], c)
        complete['candidate_indices'] = [0]
        with patch.object(runner, 'read', return_value=[c]), patch.object(runner, 'load_imports', return_value={}), \
             patch.object(runner, 'build_registry', return_value=[complete]), \
             patch.object(runner, 'local_sources', side_effect=AssertionError('must skip before collection')), \
             patch('sys.argv', ['run_gemini_sources.py', '--indices', '0', '--dry-run']), contextlib.redirect_stdout(io.StringIO()) as log:
            runner.main()
        self.assertIn('достаточно данных', log.getvalue())

    def test_incomplete_org_still_collects_sources(self):
        c = candidate(0)
        partial = imp.merge_profiles([record(services=[])], c)
        partial['candidate_indices'] = [0]
        with patch.object(runner, 'read', return_value=[c]), patch.object(runner, 'load_imports', return_value={}), \
             patch.object(runner, 'build_registry', return_value=[partial]), \
             patch.object(runner, 'local_sources', return_value=[]) as collect, \
             patch.object(runner.Path, 'exists', return_value=False), \
             patch('sys.argv', ['run_gemini_sources.py', '--indices', '0', '--dry-run']), contextlib.redirect_stdout(io.StringIO()):
            runner.main()
        collect.assert_called_once()


if __name__ == '__main__':
    unittest.main()
