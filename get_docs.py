# -*- coding: utf-8 -*-
"""
Скачивание документов закупок (проект контракта, описание объекта закупки / ТЗ) из ЕИС.
Ссылки берутся из data/attachments.csv (его собирает eis_parse.py).

Запуск из папки app:
    python get_docs.py --limit 30            скачать документы для 30 закупок групп компании
    python get_docs.py --reg 0373200230726000051    документы одной закупки
    python get_docs.py --limit 30 --insecure        если ругается на сертификат

Файлы сохраняются в data/docs/<номер закупки>/. После этого в карточке закупки появится кнопка «Разобрать».
Если ЕИС покажет проверку «вы не робот», скрипт остановится: тогда документы можно скачать вручную
по ссылкам в карточке закупки и загрузить в разделе «Документы».
"""
import argparse
import csv
import json
import os
import re
import sys
import time

try:
    import requests
except ImportError:
    print('Не хватает библиотеки: python -m pip install requests')
    sys.exit(1)

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
KINDS = {'CP', 'POD'}                 # проект контракта, описание объекта закупки
EXTS = ('.docx', '.pdf', '.txt')
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
                         'Chrome/124.0 Safari/537.36'}


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', '_', s).strip()[:150]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=30, help='сколько закупок обработать')
    ap.add_argument('--reg', help='номер одной закупки')
    ap.add_argument('--insecure', action='store_true')
    a = ap.parse_args()
    verify = not a.insecure
    if a.insecure:
        requests.packages.urllib3.disable_warnings()

    path = os.path.join(DATA, 'attachments.csv')
    if not os.path.exists(path):
        print('Нет файла data/attachments.csv. Запустите eis_parse.py и скопируйте attachments.csv в app/data.')
        return
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig'), delimiter=';'))
    groups = set()
    sp = os.path.join(BASE, 'settings.json')
    if os.path.exists(sp):
        groups = set(json.load(open(sp, encoding='utf-8')).get('groups', []))
    if not groups:
        groups = {'27.11', '27.12', '27.20', '27.32', '27.33', '27.40', '27.90', '26.30', '26.51'}
    core = set()
    pur = os.path.join(DATA, 'purchases.csv')
    for r in csv.DictReader(open(pur, encoding='utf-8-sig'), delimiter=';'):
        if r.get('okpd2_group') in groups:
            core.add(r['reg_number'])

    if a.reg:
        regs = [a.reg]
    else:
        regs = []
        for r in rows:
            if r['reg_number'] in core and r['reg_number'] not in regs:
                regs.append(r['reg_number'])
        regs = [x for x in regs if not os.path.isdir(os.path.join(DATA, 'docs', x))][:a.limit]
    print(f'Закупок для скачивания: {len(regs)}')
    s = requests.Session()
    s.headers.update(HEADERS)
    got = 0
    for i, reg in enumerate(regs, 1):
        files = [r for r in rows if r['reg_number'] == reg and r['kind'] in KINDS
                 and r['file_name'].lower().strip().endswith(EXTS)]
        if not files:
            print(f'[{i}/{len(regs)}] {reg}: нет документов в формате docx/pdf')
            continue
        folder = os.path.join(DATA, 'docs', reg)
        os.makedirs(folder, exist_ok=True)
        for f in files:
            target = os.path.join(folder, safe_name(f['file_name']))
            if os.path.exists(target):
                continue
            try:
                r = s.get(f['url'], timeout=120, verify=verify)
            except requests.exceptions.SSLError:
                print('Ошибка сертификата. Добавьте --insecure.')
                return
            except requests.exceptions.RequestException as e:
                print(f'  {f["file_name"]}: ошибка сети {type(e).__name__}')
                continue
            ctype = r.headers.get('Content-Type', '')
            if r.status_code != 200 or ('text/html' in ctype and b'%PDF' not in r.content[:10]):
                body = r.text[:3000].lower() if 'text' in ctype else ''
                if 'робот' in body or 'captcha' in body or 'challenge' in body:
                    print('ЕИС показывает проверку «вы не робот». Остановка: скачайте документы вручную '
                          'по ссылкам в карточке закупки и загрузите их в разделе «Документы».')
                    return
                print(f'  {f["file_name"]}: не скачался (ответ {r.status_code})')
                continue
            open(target, 'wb').write(r.content)
            got += 1
            print(f'[{i}/{len(regs)}] {reg}: {f["file_name"]} ({len(r.content) // 1024} КБ)')
            time.sleep(2)
    print(f'Готово. Скачано файлов: {got}. Папка: data/docs')


if __name__ == '__main__':
    main()
