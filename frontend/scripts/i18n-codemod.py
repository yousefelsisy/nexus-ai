#!/usr/bin/env python3
"""Wrap hardcoded Arabic UI strings with t() and extract the source catalog.

Gettext-style: Arabic source string is the key. Idempotent-ish: strings
already inside t(...) are skipped. Run from frontend/: python3 scripts/i18n-codemod.py
"""
import glob
import json
import os
import re

AR = re.compile(r'[\u0600-\u06FF]')
ROOT = os.path.join(os.path.dirname(__file__), '..', 'src')
catalog = {}


def reg(s):
    s = s.strip()
    if s and AR.search(s):
        catalog[s] = s
    return s


def js_str(s):
    return json.dumps(s, ensure_ascii=False)


def process(path):
    src = open(path, encoding='utf8').read()
    orig = src

    # 1. JSX attributes: placeholder="arabic" -> placeholder={t("arabic")}
    def attr(m):
        name, val = m.group(1), m.group(2)
        if not AR.search(val):
            return m.group(0)
        return f'{name}={{t({js_str(reg(val))})}}'
    src = re.sub(r'(\b(?:placeholder|title|aria-label|alt|label))="([^"\n]*)"', attr, src)

    # 2. Template literals with interpolation containing Arabic
    def tmpl(m):
        body = m.group(1)
        if not AR.search(body) or '${' not in body:
            return m.group(0)
        exprs = re.findall(r'\$\{([^{}]+)\}', body)
        text = body
        for i, e in enumerate(exprs):
            text = text.replace('${' + e + '}', '{%d}' % i, 1)
        text = reg(text)
        vars_js = ', '.join(f'{i}: {e}' for i, e in enumerate(exprs))
        return f't({js_str(text)}, {{ {vars_js} }})'
    src = re.sub(r'`([^`\n]*)`', tmpl, src)

    # 3. Plain string literals containing Arabic (skip if preceded by t()
    def lit(m):
        quote, val = m.group(1), m.group(2)
        if not AR.search(val):
            return m.group(0)
        return f't({js_str(reg(val))})'
    src = re.sub(r'(?<![\w$.])t\(\s*$', 't(', src)  # noop guard
    src = re.sub(r'''(?<!t\()(?<!t\( )(['"])((?:(?!\1)[^\\\n]|\\.)*)\1''', lit, src)

    # 4. JSX text nodes: >arabic< and >arabic{  and }arabic<
    def jsx_text(m):
        pre, text, post = m.group(1), m.group(2), m.group(3)
        if not AR.search(text) or not text.strip():
            return m.group(0)
        lead = ' ' if text[:1].isspace() and pre == '>' else ''
        trail = ' ' if text[-1:].isspace() and post == '<' else ''
        return f'{pre}{lead}{{t({js_str(reg(text))})}}{trail}{post}'
    src = re.sub(r'([>}])([^<>{}\n]*[\u0600-\u06FF][^<>{}\n]*)([<{])', jsx_text, src)

    if src != orig:
        # add import if missing
        if "from '" not in src or '/i18n' not in src:
            rel = os.path.relpath(os.path.join(ROOT, 'i18n'), os.path.dirname(path))
            if not rel.startswith('.'):
                rel = './' + rel
            imp = f"import {{ t }} from '{rel}'\n"
            # insert after last import line
            lines = src.split('\n')
            last = max((i for i, l in enumerate(lines) if l.startswith('import ')), default=-1)
            lines.insert(last + 1, imp.rstrip('\n'))
            src = '\n'.join(lines)
        open(path, 'w', encoding='utf8').write(src)
        return True
    return False


changed = []
for f in sorted(glob.glob(os.path.join(ROOT, '**', '*.ts*'), recursive=True)):
    if '.test.' in f or '/i18n/' in f:
        continue
    if process(f):
        changed.append(os.path.relpath(f, ROOT))

# Merge with existing catalog (keep previously extracted keys)
cat_path = os.path.join(ROOT, 'i18n', 'locales', 'ar.json')
existing = {}
if os.path.exists(cat_path):
    existing = json.load(open(cat_path, encoding='utf8'))
existing.update(catalog)
os.makedirs(os.path.dirname(cat_path), exist_ok=True)
with open(cat_path, 'w', encoding='utf8') as fh:
    json.dump(dict(sorted(existing.items())), fh, ensure_ascii=False, indent=1)
print('changed files:', len(changed))
for c in changed:
    print(' ', c)
print('catalog keys:', len(existing))
