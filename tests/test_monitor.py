import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from monitoring.server import Monitor, make_server


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.a = {'clinic_id':'a', 'clinic_name':'Клиника А', 'city':'Алматы'}
        self.b = {'clinic_id':'b', 'clinic_name':'Клиника Б', 'city':'Астана'}
        self.own = {'clinic_id':'own', 'clinic_name':'MDVision', 'excluded_own_company':True}
        self.put('input_snapshot.json', {'clinics':[self.a,self.b,self.own,{'clinic_id':'outside'}]})
        self.put('pilot_selection.json', [self.a,self.b,self.own])

    def put(self, name, data):
        p = self.root/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding='utf8')

    def test_queue_denominator_waiting_and_unknown_are_distinct(self):
        self.put('results.json', [{**self.a,'research_status':'CHECKED','night_lenses':'UNKNOWN'}])
        s=Monitor(self.root).snapshot()
        self.assertEqual((s['total'],s['base_total'],s['counts']['UNKNOWN'],s['counts']['WAITING'],s['counts']['EXCLUDED']), (2,4,1,1,1))

    def test_partial_write_keeps_last_good_and_then_recovers(self):
        self.put('results.json', [{**self.a,'research_status':'CHECKED','night_lenses':'YES'}])
        m=Monitor(self.root)
        self.assertEqual(m.snapshot()['counts']['YES'],1)
        (self.root/'results.json').write_text('[{',encoding='utf8')
        s=m.snapshot()
        self.assertEqual(s['counts']['YES'],1)
        self.assertTrue(s['warnings'])
        self.put('results.json', [{**self.a,'research_status':'CHECKED','night_lenses':'NO'}])
        self.assertEqual(m.snapshot()['counts']['NO'],1)

    def test_individual_result_precedes_aggregate_and_errors_not_unknown(self):
        self.put('clinics/a.json', {**self.a,'research_status':'ERROR','errors':['ServerError']})
        s=Monitor(self.root).snapshot()
        self.assertEqual(s['counts']['ERROR'],1)
        self.assertNotIn('UNKNOWN',s['counts'])

    def test_pending_projection_does_not_expose_prompt(self):
        self.put('pending_llm.json', {'status':'paused','http_status':503,'prompt':'secret prefix\nINPUT:\n'+json.dumps({'clinic':self.a})})
        m=Monitor(self.root);s=m.snapshot()
        self.assertEqual(s['pending']['clinic_id'],'a')
        self.assertEqual(s['counts']['PAUSED'],1)
        self.assertNotIn('secret prefix',json.dumps(s))
        (self.root/'pending_llm.json').unlink()
        self.assertEqual(m.snapshot()['counts']['WAITING'],2)

    def test_no_guessed_total_or_eta(self):
        (self.root/'pilot_selection.json').unlink()
        s=Monitor(self.root).snapshot()
        self.assertIsNone(s['total']);self.assertIsNone(s['eta_minutes'])

    def test_http_sees_atomic_writer_changes_without_touching_files(self):
        server=make_server(self.root,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            base=f'http://127.0.0.1:{server.server_port}'
            def get():
                with urlopen(base+'/api/state') as response:return json.load(response)
            self.assertEqual(get()['counts']['WAITING'],2)
            self.put('next.json', [{**self.a,'research_status':'CHECKED','night_lenses':'YES'}])
            (self.root/'next.json').replace(self.root/'results.json')
            before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*.json')}
            self.assertEqual(get()['counts']['YES'],1)
            after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*.json')}
            self.assertEqual(before,after)
        finally:
            server.shutdown();server.server_close();thread.join()
