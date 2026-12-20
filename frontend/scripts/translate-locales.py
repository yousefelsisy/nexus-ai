#!/usr/bin/env python3
"""Machine-assisted UI translation via an OpenAI-compatible API (env-configured). Resumable:
existing complete locale files are skipped; partial files are completed.
Usage: python3 scripts/translate-locales.py [code ...]  (default: all)"""
import concurrent.futures as cf
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LOCALES = os.path.join(HERE, '..', 'src', 'i18n', 'locales')
CATALOG = json.load(open(os.path.join(LOCALES, 'ar.json'), encoding='utf8'))
KEYS = list(CATALOG)
API_BASE = os.environ.get('NEXUS_TRANSLATE_API_BASE', '').rstrip('/')
API_KEY = os.environ.get('NEXUS_TRANSLATE_API_KEY', '')
if not API_BASE or not API_KEY:
    sys.exit('Set NEXUS_TRANSLATE_API_BASE (OpenAI-compatible base URL, '
             'e.g. http://127.0.0.1:3001/v1) and NEXUS_TRANSLATE_API_KEY.')
MODELS = ['claude-sonnet-4-5', 'auto', 'claude-opus-4-5']

LANGS = {
    'en': 'English', 'es': 'Spanish', 'fr': 'French', 'de': 'German',
    'pt': 'Portuguese', 'it': 'Italian', 'nl': 'Dutch', 'ru': 'Russian',
    'uk': 'Ukrainian', 'pl': 'Polish', 'tr': 'Turkish', 'fa': 'Persian',
    'ur': 'Urdu', 'hi': 'Hindi', 'bn': 'Bengali', 'id': 'Indonesian',
    'ms': 'Malay', 'vi': 'Vietnamese', 'th': 'Thai', 'ja': 'Japanese',
    'ko': 'Korean', 'zh-CN': 'Simplified Chinese', 'zh-TW': 'Traditional Chinese',
    'he': 'Hebrew', 'el': 'Greek', 'cs': 'Czech', 'ro': 'Romanian',
    'hu': 'Hungarian', 'sv': 'Swedish', 'no': 'Norwegian', 'da': 'Danish',
    'fi': 'Finnish', 'az': 'Azerbaijani', 'bg': 'Bulgarian', 'ca': 'Catalan',
    'hr': 'Croatian', 'et': 'Estonian', 'fil': 'Filipino', 'ka': 'Georgian',
    'gu': 'Gujarati', 'hy': 'Armenian', 'kk': 'Kazakh', 'kn': 'Kannada',
    'lt': 'Lithuanian', 'lv': 'Latvian', 'ml': 'Malayalam', 'mr': 'Marathi',
    'pa': 'Punjabi', 'ps': 'Pashto', 'sk': 'Slovak', 'sl': 'Slovenian',
    'sr': 'Serbian', 'sw': 'Swahili', 'ta': 'Tamil', 'te': 'Telugu',
    'uz': 'Uzbek',
}


def call(model, lang_name, chunk):
    body = json.dumps({
        'model': model,
        'messages': [
            {'role': 'system', 'content':
             f'Translate UI strings from Arabic to {lang_name}. Reply ONLY with a '
             'JSON object mapping each input string exactly to its translation. '
             'Keep {0} {1} placeholders, emoji, numbers, and brand/technical names '
             '(NEXUS AI, MCP, ZIP, API, WebGL, URL, stdio, ESC) unchanged. '
             'Concise, natural UI style. Translate every string, even short ones.'},
            {'role': 'user', 'content': json.dumps(chunk, ensure_ascii=False)},
        ],
        'max_tokens': 9000,
    }).encode()
    req = urllib.request.Request(
        API_BASE + '/chat/completions', data=body,
        headers={'Authorization': 'Bearer ' + API_KEY,
                 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.load(r)
    content = data['choices'][0]['message']['content']
    content = re.sub(r'^```(?:json)?|```$', '', content.strip(), flags=re.M)
    return json.loads(content[content.index('{'):content.rindex('}') + 1])


def placeholders(s):
    return sorted(re.findall(r'\{\d+\}', s))


def translate_chunk(args):
    code, idx, chunk = args
    last = None
    for attempt in range(4):
        model = MODELS[(idx + attempt) % len(MODELS)]
        try:
            out = call(model, LANGS[code], chunk)
            good = {}
            for k in chunk:
                v = out.get(k)
                if isinstance(v, str) and v.strip() and placeholders(v) == placeholders(k):
                    good[k] = v.strip()
            if len(good) >= len(chunk) * 0.9 or (attempt == 3 and good):
                return code, good
            last = f'only {len(good)}/{len(chunk)} valid'
        except Exception as e:  # noqa: BLE001
            last = str(e)[:120]
        time.sleep(5 * (attempt + 1))
    print(f'  !! {code} chunk {idx} failed: {last}', flush=True)
    return code, {}


def main():
    codes = sys.argv[1:] or list(LANGS)
    jobs = []
    results = {}
    for code in codes:
        path = os.path.join(LOCALES, code + '.json')
        existing = {}
        if os.path.exists(path):
            try:
                existing = json.load(open(path, encoding='utf8'))
            except Exception:
                existing = {}
        results[code] = {k: v for k, v in existing.items() if k in CATALOG}
        missing = [k for k in KEYS if k not in results[code]]
        if not missing:
            print(code, 'complete, skip', flush=True)
            continue
        for i in range(0, len(missing), 40):
            jobs.append((code, i // 40, missing[i:i + 40]))
    print(f'{len(jobs)} chunks for {len(codes)} languages', flush=True)
    done = 0
    with cf.ThreadPoolExecutor(max_workers=12) as pool:
        for code, good in pool.map(translate_chunk, jobs):
            results[code].update(good)
            done += 1
            path = os.path.join(LOCALES, code + '.json')
            ordered = {k: results[code][k] for k in KEYS if k in results[code]}
            with open(path, 'w', encoding='utf8') as fh:
                json.dump(ordered, fh, ensure_ascii=False, indent=1)
            print(f'[{done}/{len(jobs)}] {code}: {len(ordered)}/{len(KEYS)}', flush=True)
    for code in codes:
        print(code, len(results[code]), '/', len(KEYS))


if __name__ == '__main__':
    main()
