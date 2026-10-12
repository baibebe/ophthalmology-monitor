import unittest
from orthok_research import own, aggregate, validate_sources, statistics, validate_json, EXTRACTION_SCHEMA, load_input
from unittest.mock import patch


def clinic(name='Тест'):
    return dict(clinic_id='test', clinic_name=name, city='Алматы', input_rows=[2], original_indices=['1'], excluded_own_company=own(name))


def evidence(value='YES', date='2022', category='clinic_official', trust='HIGH'):
    return dict(source_url='https://example.kz/ortho', source_category=category, source_type=category,
                official_verified=category == 'clinic_official', source_trust=trust, evidence_strength=trust,
                publisher_id='test', discovery_method='direct_clinic_search', text_scope='full_page',
                facts=[dict(field='night_lenses', value=value, quote='Подбор ночных линз',
                            attribution_quote='Клиника Тест Алматы. Подбор ночных линз.', evidence_date=date, information_date=date, directness='direct', evidence_type='historical')])


class OrthoKTests(unittest.TestCase):
    def test_own_company_variants(self):
        for name in ['Astana Vision, филиал', 'MDVision', 'MD Vision', 'Астана Вижн', 'МД Вижн']:
            self.assertTrue(own(name), name)
        self.assertTrue(own(url='https://almaty.vision.kz/a'))
        self.assertFalse(own('Crystal vision'))

    def test_missing_is_unknown(self):
        self.assertEqual(aggregate(clinic(), [])['night_lenses'], 'UNKNOWN')

    def test_old_positive_preserved_not_current(self):
        r = aggregate(clinic(), [evidence()])
        self.assertEqual(r['night_lenses'], 'YES')
        self.assertEqual(r['night_lenses_confidence'], 'HIGH')
        self.assertEqual(r['current_status_confidence'], 'LOW')

    def test_conflict_is_visible(self):
        r = aggregate(clinic(), [evidence(), evidence('NO', '2026')])
        self.assertEqual(r['night_lenses'], 'UNKNOWN')
        self.assertIn('night_lenses', r['conflicting_fields'])

    def test_quote_url_identity_and_dates(self):
        page = dict(url='https://example.kz/ortho', content='Клиника Тест Алматы. Подбор ночных линз.',
                    text_scope='full_page', discovery_method='direct_clinic_search')
        s = evidence()
        s.update(identity_quote='Клиника Тест Алматы', clinic_match=True, identity_reason='название и город')
        a, _ = validate_sources({'sources': [s]}, [page], clinic())
        self.assertEqual(a[0]['facts'][0]['evidence_date'], 'UNKNOWN')
        s['facts'][0]['quote'] = 'Несуществующая цитата'
        a, r = validate_sources({'sources': [s]}, [page], clinic())
        self.assertFalse(a)
        self.assertEqual(r[0]['reason'], 'missing_contiguous_attribution')

    def test_doctor_and_generic_lenses_not_service(self):
        page = dict(url='https://example.kz/ortho', content='Клиника Тест Алматы. Подбор контактных линз.',
                    text_scope='full_page', discovery_method='doctor_search')
        s = evidence()
        s.update(identity_quote='Клиника Тест Алматы', clinic_match=True)
        s['facts'][0]['quote'] = 'Подбор контактных линз'
        self.assertFalse(validate_sources({'sources': [s]}, [page], clinic())[0])
        page['content'] += ' Подбор ночных линз.'
        s['facts'][0].update(quote='Подбор ночных линз', evidence_type='doctor_link', directness='indirect')
        self.assertFalse(validate_sources({'sources': [s]}, [page], clinic())[0])

    def test_reviews_and_search_snippets_not_high(self):
        page = dict(url='https://example.kz/ortho', content='Клиника Тест Алматы. Подбор ночных линз.',
                    text_scope='search_excerpt', discovery_method='review_search')
        s = evidence(category='review', trust='HIGH')
        s.update(identity_quote='Клиника Тест Алматы', clinic_match=True)
        a, _ = validate_sources({'sources': [s]}, [page], clinic())
        self.assertFalse(a)
        page['text_scope'] = 'full_page'
        a, _ = validate_sources({'sources': [s]}, [page], clinic())
        self.assertEqual(a[0]['source_trust'], 'LOW')
        self.assertEqual(a[0]['evidence_strength'], 'USER_REVIEW')

    def test_exclusions_and_errors_do_not_enter_unknown_count(self):
        c = [clinic(), clinic('MDVision')]
        results = [aggregate(c[0], [], ['APIError']), aggregate(c[1], [])]
        s = statistics(c, [{}, {}], results)
        self.assertEqual((s['ERROR'], s['UNKNOWN'], s['excluded_own_company']), (1, 0, 1))

    def test_generic_names_need_address_match(self):
        data = {'Клиника': [dict(_row=i, Клиника='Оптика', Город='Алматы', Адрес=a) for i,a in [(2,'А 1'),(3,'Б 2')]]}
        with patch('orthok_research.read_xlsx', return_value=data):
            clinics, rows = load_input('unused')
        self.assertEqual(len(clinics), 2)
        self.assertEqual(len(rows), 2)

    def test_fallback_schema_rejects_malformed_output(self):
        validate_json({'sources': []}, EXTRACTION_SCHEMA)
        for bad in ({}, {'sources': 'yes'}, {'sources': [{}]}):
            with self.assertRaises(ValueError):
                validate_json(bad, EXTRACTION_SCHEMA)


if __name__ == '__main__':
    unittest.main()
