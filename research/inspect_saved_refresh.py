"""Read-only source inventory for manual research. Never treats snippets as full pages."""
import json, re, sys
from pathlib import Path
from urllib.parse import urlsplit
BASE=Path(__file__).resolve().parents[1]
registry=json.loads((BASE/'data/v2/gemini_organizations/registry.json').read_text(encoding='utf-8'))
start,end=map(int,sys.argv[1:3])
for r in registry:
 i=r['candidate_index']
 if not start<=i<=end: continue
 pages={}
 for folder in ['verified_source_discovery','manual_web_sources']:
  for p in (BASE/'data/v2'/folder/'raw').glob(f'{i:04d}*.json'):
   obj=json.loads(p.read_text(encoding='utf-8'))
   for s in obj if isinstance(obj,list) else obj.get('results',obj.get('pages',[])):
    u=s.get('url','')
    if not u.startswith('http') or 'vision.kz' in u: continue
    t=str(s.get('content') or s.get('markdown') or s.get('description') or s.get('snippet') or '')
    if len(t)>len(pages.get(u,{}).get('text','')): pages[u]={'title':s.get('title',''),'text':t,'file':str(p.relative_to(BASE))}
 print('\nINDEX',i,r['Название'],r['Город'],r['Адрес'],'unique saved',len(pages))
 terms=re.findall(r'[\w-]{4,}',r['Название'].lower().split(',')[0])
 def score(x):
  u,p=x; title=p['title'].lower(); t=p['text'].lower()
  return 5*sum(term in title for term in terms)+3*('офтальм' in t)+2*('врач' in title)-8*any(s in u for s in ['/reel/','/maps/','sprav','/rubric/'])
 for u,p in sorted(pages.items(),key=score,reverse=True)[:int(sys.argv[3]) if len(sys.argv)>3 else 5]:
  t=p['text']; hits=list(re.finditer(r'офтальм|окулист|катаракт|глауком|проверка зрения',t,re.I))
  parts=[t[:180]]+[t[max(0,m.start()-150):m.end()+300] for m in hits[:4]]
  print(u,p['title'],' […] '.join(parts)[:int(sys.argv[4]) if len(sys.argv)>4 else 700].replace('\n',' '))
