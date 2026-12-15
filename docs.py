# -*- coding: utf-8 -*-
"""
Анализ тендерной документации: извлечение информации из текста (NLP).

Вход: файл .docx, .pdf или .txt (проект контракта, описание объекта закупки / ТЗ).
Этапы:
  1. извлечение текста и таблиц;
  2. нормализация и разбиение на предложения;
  3. извлечение сущностей по правилам (шаблонам): сроки, оплата, штрафы, обеспечение,
     гарантия, место поставки, требования к товару, обязанности поставщика;
  4. извлечение характеристик товара из таблиц и строк вида «параметр – значение»;
  5. оценка рисков и подсказки для расчета (срок блокировки денег в обеспечении).
Каждый найденный факт сопровождается цитатой из документа, чтобы его можно было проверить.
"""
import io
import re

NUMW = {'один': 1, 'одного': 1, 'два': 2, 'двух': 2, 'три': 3, 'трех': 3, 'четыре': 4, 'пять': 5, 'пяти': 5,
        'семь': 7, 'семи': 7, 'десять': 10, 'десяти': 10, 'пятнадцать': 15, 'пятнадцати': 15,
        'двадцать': 20, 'двадцати': 20, 'тридцать': 30, 'тридцати': 30, 'шестьдесят': 60, 'девяносто': 90}


# ---------------------------------------------------------------- 1. текст

def read_document(data, filename):
    """Возвращает (текст, таблицы, ошибка). Таблица – список строк, строка – список ячеек."""
    ext = filename.lower().rsplit('.', 1)[-1] if '.' in filename else ''
    try:
        if ext == 'docx':
            import docx
            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            tables = []
            for t in d.tables:
                rows = []
                for row in t.rows:
                    cells = []
                    for c in row.cells:
                        txt = c.text.strip()
                        if not cells or cells[-1] != txt:   # объединенные ячейки повторяются
                            cells.append(txt)
                    rows.append(cells)
                    parts.append(' | '.join(cells))
                tables.append(rows)
            return '\n'.join(parts), tables, None
        if ext == 'pdf':
            tables = []
            try:
                import pdfplumber
                with pdfplumber.open(io.BytesIO(data)) as pdf:
                    pages = []
                    for pg in pdf.pages[:150]:
                        pages.append(pg.extract_text() or '')
                        for tb in pg.extract_tables() or []:
                            tables.append([[(c or '').replace('\n', ' ').strip() for c in row] for row in tb])
                text = '\n'.join(pages)
            except ImportError:
                from pypdf import PdfReader
                text = '\n'.join((p.extract_text() or '') for p in PdfReader(io.BytesIO(data)).pages)
            if len(text.strip()) < 50:
                return '', [], 'PDF похож на скан без текстового слоя: нужен файл с текстом или распознавание (OCR).'
            # склеиваем строки, разорванные версткой PDF
            text = re.sub(r'(?<![.;:!?])\n(?!\s*(?:\d+\.|[-–•]))', ' ', text)
            return text, tables, None
        if ext in ('txt', 'text'):
            for enc in ('utf-8', 'cp1251'):
                try:
                    return data.decode(enc), [], None
                except UnicodeDecodeError:
                    continue
        if ext in ('doc', 'xls', 'rtf'):
            return '', [], f'Формат .{ext} устаревший: откройте файл в Word и сохраните как .docx или .pdf.'
        return '', [], f'Формат .{ext or "?"} не поддерживается. Подойдут .docx, .pdf, .txt.'
    except Exception as e:  # поврежденный файл и т.п.
        return '', [], f'Не удалось прочитать файл: {type(e).__name__}'


def normalize(text):
    t = text.replace('\xa0', ' ').replace('ё', 'е').replace('Ё', 'Е')
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'-\n(?=[а-я])', '', t)           # переносы слов в PDF
    return t


def sentences(text):
    """Разбиение на предложения с учетом сокращений («г.», «ст.», «т.ч.», «руб.»)."""
    t = re.sub(r'\b(г|ст|ч|п|пп|т|ул|д|стр|корп|т\.ч|т\.е|им|св|прил|мм|см|кв|млн|тыс)\.[ \t]', r'\1<dot> ', text)
    t = re.sub(r'(\d)\.(\d)', r'\1<dot>\2', t)
    parts = re.split(r'(?<=[.;!?])\s+(?=[А-ЯA-Z0-9«"(])|\n+', t)
    out = []
    for p in parts:
        p = p.replace('<dot>', '.').strip(' |')
        if len(p) > 12:
            out.append(p)
    return out


def quote(s, n=260):
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= n else s[:n].rsplit(' ', 1)[0] + '…'


def to_int(tok):
    tok = tok.strip().lower()
    if tok.isdigit():
        return int(tok)
    return NUMW.get(tok)


# ---------------------------------------------------------------- 2. правила

PCT = r'(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:\([^)]{1,30}\)\s*)?(?:%|процент)'
DAYS = r'(\d{1,3})\s*(?:\([^)]{1,40}\)\s*)?(рабоч\w*|календарн\w*)?\s*(?:дн|день|дня)'


def find_days(sent, keys, exclude=None):
    """Ищет «N (прописью) рабочих/календарных дней» в предложениях с ключевыми словами."""
    res = []
    for s in sent:
        low = s.lower()
        if not any(k in low for k in keys) or (exclude and any(x in low for x in exclude)):
            continue
        for m in re.finditer(DAYS, low):
            n = int(m.group(1))
            if 0 < n <= 365:
                kind = 'рабочих' if (m.group(2) or '').startswith('рабоч') else 'календарных'
                res.append({'days': n, 'kind': kind, 'quote': quote(s)})
                break
    return res


def extract(text, tables):
    t = normalize(text)
    sent = sentences(t)
    low_all = t.lower()
    facts = {}

    # сроки поставки
    d = find_days(sent, ['срок поставки', 'срок (период) поставки', 'поставка товара осуществляется', 'поставить товар',
                         'поставки товара', 'срок исполнения'], exclude=['оплат', 'гарант', 'рассмотр'])
    dates = []
    for s in sent:
        low = s.lower()
        if 'поставк' in low and re.search(r'(не позднее|до|по)\s+(\d{2}\.\d{2}\.\d{4})', low):
            m = re.search(r'(не позднее|до|по)\s+(\d{2}\.\d{2}\.\d{4})', low)
            dates.append({'date': m.group(2), 'quote': quote(s)})
    facts['delivery'] = {'days': d[:3], 'dates': dates[:3],
                         'by_request': any(k in low_all for k in ['по заявкам заказчика', 'по заявке заказчика',
                                                                    'партиями', 'отдельными партиями'])}
    # оплата
    facts['payment'] = find_days(sent, ['оплат', 'перечислен'], exclude=['пен', 'штраф', 'обеспечен'])[:3]
    facts['acceptance'] = find_days(sent, ['приемк', 'подписывает документ о приемке', 'документ о приемке'],
                                    exclude=['оплат'])[:3]
    # штрафы и пени
    pen = []
    for s in sent:
        low = s.lower()
        if not any(k in low for k in ['пен', 'штраф', 'неустойк']):
            continue
        item = {'quote': quote(s, 320)}
        if '1/300' in low or 'одной трехсотой' in low:
            item['rule'] = 'пеня 1/300 ключевой ставки ЦБ за каждый день просрочки'
        pc = re.findall(PCT, low)
        if pc:
            item['percents'] = sorted({float(x.replace(',', '.')) for x in pc})
        rub = re.findall(r'(\d[\d ]{2,12}(?:[.,]\d{2})?)\s*(?:руб|₽)', low)
        if rub:
            item['amounts'] = sorted({float(x.replace(' ', '').replace(',', '.')) for x in rub})
        if len(item) > 1 or 'штраф' in low:
            pen.append(item)
    facts['penalties'] = pen[:8]
    # обеспечение
    sec = {}
    for s in sent:
        low = s.lower()
        m = re.search(PCT, low)
        if not m:
            continue
        v = float(m.group(1).replace(',', '.'))
        if 'обеспечени' in low and 'гарантийн' in low and 'warranty' not in sec:
            sec['warranty'] = {'percent': v, 'quote': quote(s)}
        elif 'обеспечени' in low and 'исполнени' in low and 'contract' not in sec:
            sec['contract'] = {'percent': v, 'quote': quote(s)}
        elif 'обеспечени' in low and 'заявк' in low and 'application' not in sec:
            sec['application'] = {'percent': v, 'quote': quote(s)}
    facts['security'] = sec
    # гарантия
    war = []
    for s in sent:
        low = s.lower()
        if 'гаранти' not in low or 'обеспечени' in low:
            continue
        m = re.search(r'(\d{1,3}|\w+)\s*(?:\([^)]{1,30}\)\s*)?(месяц\w*|мес\.|год\w*|лет)', low)
        if m and to_int(m.group(1)):
            n = to_int(m.group(1))
            months = n if m.group(2).startswith('мес') else n * 12
            if 0 < months <= 120:
                war.append({'months': months, 'quote': quote(s)})
    facts['warranty'] = war[:3]
    # место поставки
    place = []
    for s in sent:
        low = s.lower()
        if 'место поставки' in low or 'адрес поставки' in low or 'место доставки' in low:
            m = re.search(r'(?:место|адрес) (?:поставки|доставки)[^:]{0,40}:\s*(.{10,220})', s, re.I)
            place.append({'text': quote(m.group(1) if m else s, 200), 'quote': quote(s)})
    facts['place'] = place[:2]
    # требования к товару
    req_rules = [
        ('новый товар', ['новым', 'не бывш', 'не был в употреблении']),
        ('год выпуска', ['года выпуска', 'год выпуска', 'произведен не ранее']),
        ('страна происхождения', ['страна происхождения', 'страны происхождения']),
        ('сертификат / декларация', ['сертификат соответствия', 'декларац', 'сертификаты']),
        ('регистрационное удостоверение', ['регистрационное удостоверение']),
        ('соответствие ГОСТ', ['гост']),
        ('эквивалент допускается', ['или эквивалент', 'эквивалентным']),
        ('маркировка и упаковка', ['маркировк', 'упаковк', 'тара']),
        ('реестр российской промышленной продукции', ['реестр российской промышленной', 'реестровой записи']),
        ('остаточный срок годности', ['срок годности']),
    ]
    reqs = []
    for label, keys in req_rules:
        for s in sent:
            low = s.lower()
            if any(k in low for k in keys):
                item = {'label': label, 'quote': quote(s)}
                if label == 'год выпуска':
                    y = re.search(r'(20\d\d)', low)
                    if y:
                        item['value'] = 'не ранее ' + y.group(1)
                if label == 'соответствие ГОСТ':
                    g = re.findall(r'гост\s*(?:р\s*)?[\d.\-–]+', low)
                    if g:
                        item['value'] = ', '.join(sorted({x.upper() for x in g})[:4])
                reqs.append(item)
                break
    facts['requirements'] = reqs
    # обязанности поставщика и риски
    duty_rules = [
        ('разгрузка силами поставщика', ['разгрузк'], 1),
        ('подъем на этаж / занос', ['подъем', 'занос', 'этаж'], 1),
        ('монтаж / установка', ['монтаж', 'установк'], 2),
        ('пусконаладочные работы', ['пусконалад', 'ввод в эксплуатацию'], 2),
        ('обучение персонала', ['обучени', 'инструктаж'], 1),
        ('вывоз упаковки', ['вывоз упаковки', 'вывоз тары', 'вывезти упаковку'], 1),
        ('экспертиза при приемке', ['экспертиз'], 1),
        ('односторонний отказ заказчика (стандартное условие)', ['односторонн'], 0),
        ('банковское сопровождение', ['банковского сопровождения', 'казначейск'], 1),
    ]
    duties = []
    for label, keys, w in duty_rules:
        for s in sent:
            low = s.lower()
            if any(k in low for k in keys):
                duties.append({'label': label, 'weight': w, 'quote': quote(s)})
                break
    facts['duties'] = duties
    facts['characteristics'] = characteristics(tables, sent)
    facts['n_sentences'] = len(sent)
    facts['n_chars'] = len(t)
    facts['kind'] = doc_kind(low_all)
    facts['risk'] = risk(facts)
    facts['calc_hint'] = calc_hint(facts)
    return facts


UNIT = r'(?:в|вт|ква|квт|а|ач|мач|ма|гц|мм|см|м|кг|г|шт|°c|лм|ip\d\d|ом|%)'


def characteristics(tables, sent):
    """Характеристики товара: строки таблиц и фразы вида «Мощность – не менее 60 Вт»."""
    out, seen = [], set()
    for t in tables:
        for row in t:
            cells = [c for c in row if c]
            if len(cells) < 2:
                continue
            for i in range(len(cells) - 1):
                name, val = cells[i], cells[i + 1]
                if (3 < len(name) < 90 and re.search(r'[а-яА-Я]', name) and not re.match(r'^\d', name)
                        and re.search(r'\d|не менее|не более|наличие|соответств|да\b|нет\b', val.lower())
                        and len(val) < 120):
                    key = (name.lower(), val.lower())
                    if key not in seen:
                        seen.add(key)
                        unit = cells[i + 2] if i + 2 < len(cells) and len(cells[i + 2]) <= 12 else ''
                        out.append({'name': name, 'value': val, 'unit': unit})
                    break
    for s in sent:
        m = re.match(r'^([А-Я][а-яА-Я ()\-/]{3,60}?)\s*[:–\-]\s*((?:не менее|не более|от|до|≥|≤)?\s*[\d.,\-–]+\s*' + UNIT + r'\b.{0,30})$',
                     s.strip(), re.I)
        if m and (m.group(1).lower(), m.group(2).lower()) not in seen:
            seen.add((m.group(1).lower(), m.group(2).lower()))
            out.append({'name': m.group(1).strip(), 'value': m.group(2).strip(), 'unit': ''})
    return out[:80]


def doc_kind(low):
    if 'проект контракта' in low or ('контракт' in low and 'стороны' in low and 'ответственность сторон' in low):
        return 'Проект контракта'
    if 'техническое задание' in low or 'описание объекта закупки' in low:
        return 'Описание объекта закупки (ТЗ)'
    if 'требования к содержанию' in low and 'заявк' in low:
        return 'Требования к заявке'
    return 'Документ закупки'


def work_days_to_cal(n, kind):
    return round(n * 7 / 5) if kind == 'рабочих' else n


def risk(f):
    score, notes = 0, []
    dd = f['delivery']['days']
    if dd:
        cal = work_days_to_cal(dd[0]['days'], dd[0]['kind'])
        if cal <= 10:
            score += 2
            notes.append(f'короткий срок поставки: {dd[0]["days"]} {dd[0]["kind"]} дн.')
    if f['delivery']['by_request']:
        score += 1
        notes.append('поставка партиями по заявкам: товар нужно держать в наличии')
    for d in f['duties']:
        score += d['weight']
    heavy = [d for d in f['duties'] if d['weight'] > 0]
    if heavy:
        notes.append('дополнительные обязанности: ' + ', '.join(d['label'] for d in heavy[:4]))
    big = [p for p in f['penalties'] if any(x >= 10 for x in p.get('percents', []))]
    if big:
        score += 1
        notes.append('крупные штрафы (10% и выше)')
    if f['warranty'] and f['warranty'][0]['months'] >= 24:
        score += 1
        notes.append(f'долгая гарантия: {f["warranty"][0]["months"]} мес.')
    level = 'низкий' if score <= 2 else 'средний' if score <= 5 else 'высокий'
    return {'score': score, 'level': level, 'notes': notes}


def calc_hint(f):
    """Срок, на который будут заморожены деньги в обеспечении контракта: поставка + приемка + оплата."""
    parts, total = [], 0
    for key, label, default in [('delivery', 'поставка', None), ('acceptance', 'приемка', 5), ('payment', 'оплата', 7)]:
        src = f['delivery']['days'] if key == 'delivery' else f[key]
        if src:
            n = work_days_to_cal(src[0]['days'], src[0]['kind'])
            parts.append(f'{label} {n} дн.')
            total += n
        elif default:
            n = work_days_to_cal(default, 'рабочих')
            parts.append(f'{label} ~{n} дн. (по умолчанию)')
            total += n
    return {'contract_days': total if f['delivery']['days'] else None, 'parts': parts}


def analyze_file(data, filename):
    text, tables, err = read_document(data, filename)
    if err:
        return {'ok': False, 'file': filename, 'error': err}
    f = extract(text, tables)
    f['ok'] = True
    f['file'] = filename
    f['preview'] = quote(normalize(text)[:1200], 1200)
    f['product_lines'] = product_lines(tables, normalize(text))
    return f


def product_lines(tables, text):
    """Наименования товаров из таблиц спецификации (колонка «Наименование»)."""
    names = []
    for t in tables:
        if not t:
            continue
        head = [c.lower() for c in t[0]]
        col = next((i for i, c in enumerate(head) if 'наименован' in c), None)
        if col is None:
            continue
        for row in t[1:]:
            if col < len(row) and 3 < len(row[col]) < 160 and not row[col].lower().startswith('итого'):
                names.append(row[col])
    return list(dict.fromkeys(names))[:30]
