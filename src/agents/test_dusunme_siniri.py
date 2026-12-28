"""
LLM istemcisi düşünme süresi sınırı testi.
Sahte sunucuyla çalışır, Evren API çağrısı yapmaz. Çalıştırma: python -m src.agents.test_dusunme_siniri
"""

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır
import json
import os
import sys
import time
os.environ['LLM_THINKING_BUDGET_SEC_FORCE'] = '0.3'
import httpx
from pydantic import BaseModel
from src.agents import llm_client as L

class Out(BaseModel):
    cevap: str

calls = []
def handler(req):
    body = json.loads(req.content)
    th = body.get('chat_template_kwargs', {}).get('enable_thinking', True)
    calls.append((th, body.get('stream', False)))
    if body.get('stream'):
        def gen():
            if mode == 'slow':
                for _ in range(6):
                    time.sleep(0.1)
                    yield b'data: ' + json.dumps({'choices':[{'delta':{'reasoning':'hmm '}}]}).encode() + b'\n\n'
            for part in ['{"cevap": "dü', 'şünerek"}']:
                yield b'data: ' + json.dumps({'choices':[{'delta':{'content':part}}]}).encode() + b'\n\n'
            yield b'data: [DONE]\n\n'
        return httpx.Response(200, content=gen())
    return httpx.Response(200, json={'choices':[{'message':{'content':'{"cevap": "düşünmesiz"}'}}]})

c = L.EvrenLLMClient(); c.client = httpx.Client(transport=httpx.MockTransport(handler))
c.model_llm = L.model_settings.LLM_MODEL_OPTIONS[0]['value']  # Model Ayarları'ndaki kişisel seçimden bağımsız
ok = True
def check(n, cond):
    global ok; ok &= bool(cond); print('[OK]' if cond else '[HATA]', n)

mode='fast'; calls.clear()
r = c.generate_structured_output('s','u',Out,thinking=True)
check('hızlı düşünme: akışla alınır', r.cevap=='düşünerek' and calls==[(True,True)] and not c.last_call_metrics['thinking_fallback'])
mode='slow'; calls.clear()
r = c.generate_structured_output('s','u',Out,thinking=True)
check('sınır aşımı: düşünmesiz tekrar', r.cevap=='düşünmesiz' and calls==[(True,True),(False,False)] and c.last_call_metrics['thinking_fallback'])
calls.clear()
r = c.generate_structured_output('s','u',Out,thinking=False)
check('düşünmesiz: tek akışsız istek', r.cevap=='düşünmesiz' and calls==[(False,False)])
mode='slow'; calls.clear(); deltas=[]
r = c.stream_structured_output('s','u',Out,'cevap',on_delta=deltas.append,thinking=True)
check('akışlı sohbet sınır aşımı: düşünmesiz tekrar', r.cevap=='düşünmesiz' and deltas==[] and calls[-1]==(False,False) and c.last_call_metrics['thinking_fallback'])
mode='fast'; calls.clear(); deltas=[]
r = c.stream_structured_output('s','u',Out,'cevap',on_delta=deltas.append,thinking=True)
check('akışlı sohbet normal', r.cevap=='düşünerek' and ''.join(deltas)=='düşünerek')
calls.clear()
c.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'choices':[{'message':{'content':None}}]}) if not calls.append(1) and len(calls)<2 else httpx.Response(200, json={'choices':[{'message':{'content':'{"cevap":"x"}'}}]})))
r = c.generate_structured_output('s','u',Out,thinking=False)
check('boş içerik: şema hatası olarak yeniden denenir', r.cevap=='x' and len(calls)==2)
print("SONUÇ", "GEÇTİ" if ok else "BAŞARISIZ")
if not ok:
    sys.exit(1)
