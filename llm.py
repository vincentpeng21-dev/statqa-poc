"""可抽換的模型呼叫層：雲端 Gemini 或地端 Ollama，改環境變數 LLM_BACKEND 即可切換。"""
import json
import os
import time
import urllib.error
import urllib.request

BACKEND = os.environ.get('LLM_BACKEND', 'gemini')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')  # 免費版 3.8-flash 排隊常 >45 秒
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'qwen3:4b')


def _post(url, body, headers, timeout=120):
    req = urllib.request.Request(url, json.dumps(body).encode('utf-8'),
                                 {'Content-Type': 'application/json', **headers})
    for wait in (15, 30, 60, None):  # 免費額度有每分鐘次數上限，遇 429/503 等待後重試
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            msg = e.read().decode('utf-8', 'replace')
            # 每日額度用完（PerDay）重試也沒用，直接回報；每分鐘上限才等待重試
            if e.code not in (429, 503) or wait is None or 'PerDay' in msg:
                raise RuntimeError(f'模型服務錯誤 {e.code}：{msg[:300]}')
            time.sleep(wait)


def model_name():
    return GEMINI_MODEL if BACKEND == 'gemini' else f'{OLLAMA_MODEL}（地端）'


def chat(system, user, as_json=False):
    if BACKEND == 'gemini':
        key = os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')
        if not key:
            raise RuntimeError('尚未設定 GEMINI_API_KEY 環境變數')
        cfg = {'temperature': 0}
        if as_json:
            cfg['responseMimeType'] = 'application/json'
        res = _post(f'https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent',
                    {'systemInstruction': {'parts': [{'text': system}]},
                     'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                     'generationConfig': cfg},
                    {'x-goog-api-key': key})
        text = ''.join(p.get('text', '') for p in res['candidates'][0]['content']['parts'])
    else:
        body = {'model': OLLAMA_MODEL, 'stream': False, 'think': False, 'options': {'temperature': 0},
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
        if as_json:
            body['format'] = 'json'
        text = _post('http://localhost:11434/api/chat', body, {}, timeout=600)['message']['content']
    return json.loads(text) if as_json else text.strip()
