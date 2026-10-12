import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from orthok_sources import source_scope, geography
from orthok_discovery import discover_services


class DiscoveryTests(unittest.TestCase):
    clinic = {'clinic_id':'focus','clinic_name':'Focus optic','city':'Актау','excluded_own_company':False}

    def test_foreign_and_other_clinic_not_routed_to_focus(self):
        for url, text in [('https://infocusoptical.com.au/ortho','InFocus optical Melbourne Ortho-K'),
                          ('https://luxoptica.ua/services','Люксоптика Украина ночные линзы'),
                          ('https://actualoptic.kz/service','Actual Optic Алматы ночные линзы')]:
            self.assertNotEqual(source_scope({'url':url,'content':text},self.clinic)[0],'scoped')

    def test_english_kazakhstan_and_yandex_allowed_but_query_not_geography(self):
        self.assertEqual(geography({'url':'https://clinic.kz','content':'International clinic'})['country'],'KZ')
        p={'url':'https://yandex.ru/maps/org/focus_optic/123','content':'Focus Optic Актау отзывы'}
        self.assertEqual(source_scope(p,self.clinic)[0],'scoped')
        p={'url':'https://unknown.com','content':'Ortho-K','query':'Focus Optic Актау Казахстан'}
        self.assertEqual(geography(p)['country'],'UNKNOWN')
        self.assertNotEqual(source_scope(p,self.clinic)[0],'scoped')

    def test_opaque_instagram_post_not_assigned_from_blended_excerpt(self):
        p={'url':'https://instagram.com/reel/random','content':'Focus Optic Актау … Jops ночные линзы'}
        self.assertEqual(source_scope(p,self.clinic)[0],'unassigned')

    def test_empty_directory_ignored(self):
        p={'url':'https://aktau.jsprav.ru/123','content':'Focus optic Актау телефон адрес'}
        self.assertNotEqual(source_scope(p,self.clinic)[0],'scoped')

    def test_service_first_extracts_owner_once_and_routes_exact_clinic(self):
        clinic={'clinic_id':'correct','clinic_name':'Correct','city':'Алматы','excluded_own_company':False}
        text='Correct Алматы. Подбор ночных линз. Цена подбора 50 000 тенге.'
        page={'url':'https://correct.kz/service','title':'Ночные линзы Алматы','content':text,
              'text_scope':'search_excerpt','discovery_method':'service_first_search'}
        facts=[{'field':'night_lenses','value':'YES','quote':'Подбор ночных линз','attribution_quote':text,
                'directness':'direct','evidence_type':'explicit_service','evidence_date':'UNKNOWN','date_quote':''},
               {'field':'fitting_price','value':'50 000 тенге','quote':'Цена подбора 50 000 тенге',
                'attribution_quote':text,'directness':'direct','evidence_type':'explicit_service',
                'evidence_date':'UNKNOWN','date_quote':''}]
        obj={'organizations':[{'clinic_name':'Correct','city':'Алматы','quote':'Correct Алматы',
             'service_quote':'Подбор ночных линз','url':page['url'],'contacts':'UNKNOWN',
             'source_category':'clinic_official','facts':facts}], 'next_urls':[]}
        with tempfile.TemporaryDirectory() as tmp:
            io=Mock(out=Path(tmp))
            io.search.return_value=[page]
            io.scrape.return_value={**page,'text_scope':'full_page'}
            io.llm.return_value=obj
            result=discover_services(io,[self.clinic,clinic],3)
            self.assertEqual(io.llm.call_count,1)
            self.assertNotIn('Focus optic',io.llm.call_args.args[0])
            org=result['organizations'][0]
            self.assertEqual(org['matched_clinic_ids'],['correct'])
            self.assertEqual(org['evidence'][0]['facts'][1]['field'],'fitting_price')
            discover_services(io,[self.clinic,clinic],3)
            self.assertEqual(io.llm.call_count,1)


if __name__=='__main__':
    unittest.main()
