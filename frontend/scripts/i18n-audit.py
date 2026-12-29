#!/usr/bin/env python3
"""Fail if hardcoded Arabic UI strings exist outside t(...) / locale files,
or if any locale file misses catalog keys. Runnable from anywhere."""
import glob
import json
import os
import re
import sys

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
AR = re.compile(r'[\u0600-\u06FF]')
problems = []

# Arabic literals are translation keys: OK when wrapped in t(...)/tDynamic,
# or stored as label/record values that renderers pass through t().
# Flag bare JSX text {"..."} and bare literals in calls/assignments.
KEY_OK = re.compile(r'(t\("|tDynamic|label:\s*"|:\s*"[^"]*"\s*[,}]|value:\s*\'[a-z_]+\', label:)')
for f in sorted(glob.glob('src/**/*.ts*', recursive=True)):
    if '.test.' in f or '/i18n/' in f:
        continue
    for i, line in enumerate(open(f, encoding='utf8'), 1):
        if not AR.search(line):
            continue
        if '{\"' in line or "{'" in line:
            problems.append(f'{f}:{i}: bare JSX string: {line.strip()[:100]}')
        elif 't("' not in line and 'tDynamic' not in line and not KEY_OK.search(line):
            problems.append(f'{f}:{i}: {line.strip()[:100]}')

catalog = json.load(open('src/i18n/locales/ar.json', encoding='utf8'))
english = json.load(open('src/i18n/locales/en.json', encoding='utf8'))
# Every t("...")/t('...') key used in code (including the i18n folder
# itself, e.g. the language switcher) must exist in the catalog, and
# the English default must never render Arabic.
for f in sorted(glob.glob('src/**/*.ts*', recursive=True)):
    if '.test.' in f:
        continue
    for key in re.findall(r"""\bt\(\s*["']([^"']*[\u0600-\u06FF][^"']*)["']""", open(f, encoding='utf8').read()):
        if '\\' not in key and key not in catalog:
            problems.append(f'{f}: t() key missing from catalog: {key}')
for key, value in english.items():
    if AR.search(value):
        problems.append(f'en.json: Arabic value for {key}: {value}')
# BACKEND_STRINGS in i18n/index.ts maps backend codes (company/task/
# senior/…) to Arabic labels that tDynamic then passes through t().
# Those labels must exist in the catalog too, or the English UI shows
# Arabic (sweep 2026-12-28 17:54: memory scopes الشركة/المهمة).
index_ts = open('src/i18n/index.ts', encoding='utf8').read()
block = index_ts[index_ts.index('BACKEND_STRINGS'):index_ts.index('export function tDynamic')]
for label in re.findall(r":\s*'([^']*[\u0600-\u06FF][^']*)'", block):
    if label not in catalog:
        problems.append(f'BACKEND_STRINGS label missing from catalog: {label}')
for path in sorted(glob.glob('src/i18n/locales/*.json')):
    dict_ = json.load(open(path, encoding='utf8'))
    missing = [k for k in catalog if k not in dict_]
    extra = [k for k in dict_ if k not in catalog]
    if missing:
        problems.append(f'{path}: {len(missing)} missing keys')
    if extra:
        problems.append(f'{path}: {len(extra)} extra keys')

if problems:
    print('\n'.join(problems))
    sys.exit(1)
print(f'i18n audit OK: {len(catalog)} keys, '
      f'{len(glob.glob("src/i18n/locales/*.json"))} locale files')
