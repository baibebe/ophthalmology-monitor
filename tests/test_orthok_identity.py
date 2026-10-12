import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from orthok_research import validate_sources, extract, write, read, directory_identity_matches
from audit_orthok_identity import audit


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.clinic = dict(clinic_id='focus', clinic_name='Focus optic, салон оптики', city='Актау',
                           input_rows=[11], original_indices=[9], excluded_own_company=False)
        self.text = 'Focus Optic Актау. Подбор ночных линз.'
        self.page = dict(url='https://example.kz/service', content=self.text,
                         text_scope='full_page', discovery_method='direct_clinic_search')
        self.source = dict(source_url=self.page['url'], clinic_match=True, official_verified=False,
                           identity_quote='Focus Optic Актау', source_category='clinic_directory',
                           facts=[dict(field='night_lenses', value='YES', quote='Подбор ночных линз',
                                       attribution_quote=self.text, directness='direct',
                                       evidence_type='explicit_service', evidence_date='UNKNOWN', date_quote='')])

    def validate(self):
        return validate_sources({'sources': [self.source]}, [self.page], self.clinic)

    def test_full_context_accepts_but_wrong_city_does_not(self):
        self.assertEqual(len(self.validate()[0]), 1)
        self.page['content'] = self.text.replace('Актау', 'Астана')
        self.source['identity_quote'] = 'Focus Optic Астана'
        self.source['facts'][0]['attribution_quote'] = self.page['content']
        self.assertFalse(self.validate()[0])

    def test_real_focus_snippet_is_rejected_even_if_llm_claims_official(self):
        self.page.update(text_scope='search_excerpt', content='Focus Optic Aktau. 13 likes. focus_optic_aktau_ ... Астана) подбирают ночные линзы')
        self.source.update(identity_quote='Focus Optic Aktau', official_verified=True)
        accepted, rejected = self.validate()
        self.assertFalse(accepted)
        self.assertEqual(rejected[0]['reason'], 'search_excerpt_not_identity_evidence')

    def test_query_is_not_identity(self):
        self.page.update(content='Визус Астана. Подбор ночных линз.', query='Focus Optic Актау')
        self.assertFalse(self.validate()[0])

    def test_reported_foreign_posts_stay_rejected_even_with_matching_text(self):
        for post in ('DaNL8kix9zj', 'DZ-FGiks6jR'):
            self.page['url'] = 'https://www.instagram.com/reel/' + post
            self.source['source_url'] = self.page['url']
            a, rejected = self.validate()
            self.assertFalse(a)
            self.assertEqual(rejected[0]['reason'], 'user_reported_other_clinic_and_city')

    def test_directory_match_requires_grounded_city_and_unique_organization(self):
        entry = dict(clinic_name='Focus optic', city='Актау', quote=self.text)
        self.assertEqual(directory_identity_matches(entry, self.page, [self.clinic]), ['focus'])
        entry['city'] = 'Астана'
        self.assertFalse(directory_identity_matches(entry, self.page, [self.clinic]))
        entry['city'] = 'Актау'
        self.assertFalse(directory_identity_matches(entry, self.page, [self.clinic, dict(self.clinic, clinic_id='duplicate')]))
        self.page['text_scope'] = 'search_excerpt'
        self.assertFalse(directory_identity_matches(entry, self.page, [self.clinic]))

    def test_separate_blocks_and_fabricated_context_rejected(self):
        self.page['content'] = 'Focus Optic Актау.\n\nДругая клиника. Подбор ночных линз.'
        self.assertFalse(self.validate()[0])
        self.source['facts'][0]['attribution_quote'] = self.page['content']
        self.assertFalse(self.validate()[0])

    def test_excerpt_never_sent_to_llm(self):
        self.page['text_scope'] = 'search_excerpt'
        io = Mock()
        accepted, rejected = extract(io, self.clinic, [self.page])
        io.llm.assert_not_called()
        self.assertFalse(accepted)
        self.assertTrue(rejected)

    def test_offline_audit_preserves_backup_and_removes_false_yes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.page['text_scope'] = 'search_excerpt'
            result = dict(self.clinic, evidence=[self.source], night_lenses='YES', checked_at='2026-09-21', errors=[])
            write(root/'results.json', [result])
            write(root/'input_snapshot.json', {'clinics': [self.clinic], 'rows': [{}]})
            write(root/'sources/focus.json', {'pages': [self.page]})
            before = (root/'results.json').read_bytes()
            self.assertEqual(audit(root)['changes'][0]['after'], 'UNKNOWN')
            self.assertEqual((root/'results.json').read_bytes(), before)
            report = audit(root, apply=True)
            self.assertEqual((Path(report['backup'])/'results.json').read_bytes(), before)
            self.assertEqual(read(root/'results.json')[0]['night_lenses'], 'UNKNOWN')
            self.assertTrue(read(root/'results.json')[0]['rejected_evidence'])


if __name__ == '__main__':
    unittest.main()
