import unittest
from orthok_sources import source_inventory, page_priority, related_pages
from orthok_research import validate_sources


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.clinic = {'clinic_id': 'focus', 'clinic_name': 'Focus optic, салон оптики', 'city': 'Актау'}

    def test_candidates_do_not_become_confirmed_and_duplicate_uses_full_text(self):
        pages = [{'url': 'https://focusoptic.kz/service', 'content': 'Ночные линзы', 'text_scope': 'search_excerpt'},
                 {'url': 'https://focusoptic.kz/service/', 'content': 'Подбор ночных линз', 'text_scope': 'full_page'}]
        rows = source_inventory(self.clinic, {'pages': pages})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'candidate')
        self.assertEqual(rows[0]['text_scope'], 'full_page')

    def test_wrong_post_is_excluded_even_when_text_matches(self):
        page = {'url': 'https://www.instagram.com/reel/DaNL8kix9zj', 'content': 'Focus Optic Актау ночные линзы', 'text_scope': 'search_excerpt'}
        rows = source_inventory(self.clinic, {'pages': [page]}, [{'source_url': page['url']}])
        self.assertEqual(rows[0]['status'], 'excluded')

    def test_target_site_has_priority_over_long_generic_foreign_article(self):
        target = {'url': 'https://focusoptic.kz/contacts', 'content': 'Контакты'}
        foreign = {'url': 'https://other.au/ortho', 'content': 'Ortho-K ' * 100}
        self.assertGreater(page_priority(target, self.clinic), page_priority(foreign, self.clinic))
        self.assertEqual(list(related_pages(self.clinic, [target, foreign])), [target])

    def test_identity_and_service_can_be_on_different_verified_site_pages(self):
        identity = {'url': 'https://focusoptic.kz/contacts', 'content': 'Focus Optic Актау', 'text_scope': 'full_page'}
        service = {'url': 'https://focusoptic.kz/service', 'content': 'Подбор ночных линз. Стоимость 50 000 тенге.',
                   'text_scope': 'full_page', 'discovery_method': 'direct_clinic_search'}
        source = {'source_url': service['url'], 'identity_url': identity['url'], 'identity_quote': identity['content'],
                  'clinic_match': True, 'source_category': 'clinic_official', 'official_verified': True,
                  'facts': [{'field': 'night_lenses', 'value': 'YES', 'quote': 'Подбор ночных линз',
                             'attribution_quote': service['content'], 'directness': 'direct',
                             'evidence_type': 'explicit_service', 'evidence_date': 'UNKNOWN', 'date_quote': ''}]}
        a, rejected = validate_sources({'sources': [source]}, [identity, service], self.clinic)
        self.assertFalse(rejected)
        self.assertEqual(a[0]['identity_basis']['identity_url'], identity['url'])
        self.assertTrue(a[0]['official_verified'])
        identity['content'] = 'Focus Optic Астана'
        source['identity_quote'] = identity['content']
        self.assertFalse(validate_sources({'sources': [source]}, [identity, service], self.clinic)[0])
        identity.update(content='Focus Optic Актау', text_scope='search_excerpt')
        source['identity_quote'] = identity['content']
        self.assertFalse(validate_sources({'sources': [source]}, [identity, service], self.clinic)[0])


if __name__ == '__main__':
    unittest.main()
