# -*- coding: utf-8 -*-
"""
Ядро интеллектуальной системы анализа тендерной документации.

1. Поиск закупок и похожих товаров (гибридный: S = α·Sсем + (1 – α)·Sлекс,
   плюс словарь синонимов, который пополняется пользователем).
2. Вероятность победы P(s) при снижении цены s (логистическая модель,
   обученная на похожих прошлых аукционах из ЕИС).
3. Ожидаемая выгода Э(s) = P(s)·(НМЦК·(1 – s) – С – Зк(s)) – Зуч и оптимальное снижение s*.
"""
import csv
import datetime as dt
import json
import math
import os
import re

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
SETTINGS_FILE = os.path.join(BASE, 'settings.json')
SYN_FILE = os.path.join(DATA, 'synonyms.csv')
LEARNED_FILE = os.path.join(DATA, 'learned.csv')

GROUPS = {
    '26.11': 'Электронные компоненты', '26.12': 'Электронные платы', '26.20': 'Компьютеры и периферия',
    '26.30': 'Связь, видеонаблюдение, сигнализация', '26.40': 'Бытовая электроника',
    '26.51': 'Измерительные приборы', '26.52': 'Часы', '26.60': 'Медицинская электроника',
    '26.70': 'Оптика и фототехника', '26.80': 'Носители информации',
    '27.11': 'Трансформаторы и электродвигатели', '27.12': 'Распределительная аппаратура',
    '27.20': 'Аккумуляторы и батареи', '27.31': 'Оптоволоконный кабель', '27.32': 'Провода и кабели',
    '27.33': 'Электроустановочные изделия', '27.40': 'Светотехника', '27.51': 'Бытовые электроприборы',
    '27.52': 'Неэлектрические бытовые приборы', '27.90': 'Прочее электрооборудование',
}

DEFAULT_SETTINGS = {
    'company': 'ООО «ПК «ОПТИ»',
    'is_msp': True,             # компания – субъект малого предпринимательства
    'cost_ratio': 0.70,         # себестоимость поставки, доля от НМЦК (до получения прайс-листа)
    'prep_hours': 8,            # t – часы на подготовку заявки
    'hour_rate': 900,           # w – стоимость часа специалиста, руб.
    'money_rate': 0.18,         # r – стоимость денег (ставка по кредиту), годовых
    'guarantee_days': 20,       # T – срок блокировки обеспечения заявки, дней
    'contract_days': 60,        # срок блокировки обеспечения контракта, дней
    'other_costs': 2000,        # Зпр – прочие затраты (плата площадке, ЭП), руб.
    'alpha': 0.6,               # α – вес смысловой близости в поиске
    'min_p': 0.10,              # минимальная вероятность победы для рекомендации «участвовать»
    'groups': ['27.11', '27.12', '27.20', '27.32', '27.33', '27.40', '27.90', '26.30', '26.51'],
}

ANTIDUMP = 0.25        # снижение, с которого действуют антидемпинговые меры (ст. 37 44-ФЗ)
S_MAX = 0.60           # верхняя граница перебора снижения


# ---------------------------------------------------------------- утилиты

def norm_text(s):
    s = str(s or '').lower().replace('ё', 'е')
    s = re.sub(r'(\d)\s*(в|вт|а|ач|ква|квт|мм|м)\b', r'\1 \2', s)
    s = re.sub(r'[^0-9a-zа-я.,\- ]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def to_num(x):
    try:
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def clean(obj):
    """Готовит данные к отправке в браузер (убирает NaN, numpy-типы)."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь',
          'ноябрь', 'декабрь']


def period_name(a, b):
    ya, ma = a.split('-')
    yb, mb = b.split('-')
    left = MONTHS[int(ma) - 1] + ('' if ya == yb else ' ' + ya)
    return f'{left} – {MONTHS[int(mb) - 1]} {yb}'


def group_name(code):
    return GROUPS.get(str(code or '')[:5], 'Другое')


# ---------------------------------------------------------------- настройки

def load_settings():
    s = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_FILE):
        try:
            s.update(json.load(open(SETTINGS_FILE, encoding='utf-8')))
        except (ValueError, OSError):
            pass
    return s


def save_settings(new):
    s = load_settings()
    for k, v in new.items():
        if k in DEFAULT_SETTINGS:
            s[k] = type(DEFAULT_SETTINGS[k])(v) if not isinstance(DEFAULT_SETTINGS[k], list) else list(v)
    json.dump(s, open(SETTINGS_FILE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return s


# ---------------------------------------------------------------- данные

class Engine:
    def __init__(self):
        rd = lambda f: pd.read_csv(os.path.join(DATA, f), sep=';', encoding='utf-8-sig', decimal=',',
                                   dtype={'reg_number': str, 'okpd2_main': str, 'okpd2_group': str,
                                          'region': str, 'customer_inn': str, 'okpd2': str, 'ktru': str,
                                          'okpd2_codes': str, 'ikz': str})
        self.p = rd('purchases.csv')
        self.items = rd('items.csv')
        self.bids = rd('bids.csv')
        self.p['okpd2_group'] = self.p['okpd2_group'].fillna('')
        self.p['group_name'] = self.p['okpd2_group'].map(group_name)
        self.p['region_name'] = self.p['region'].map({'77': 'Москва', '50': 'Московская обл.'}).fillna('Другой')
        self.p = self.p.set_index('reg_number', drop=False)
        ap = os.path.join(DATA, 'attachments.csv')
        self.att = rd('attachments.csv') if os.path.exists(ap) else pd.DataFrame(
            columns=['reg_number', 'kind', 'kind_name', 'file_name', 'size', 'url'])
        # сравнимые аукционы для модели: есть протокол, не «цена за единицу», разумное снижение
        h = self.p[(self.p.has_protocol == 1) & (self.p.unit_price != 1) & self.p.winner_discount.notna()]
        self.hist = h[(h.winner_discount >= 0) & (h.winner_discount <= 0.9)].copy()
        self._build_search()

    # ------------------------------------------------------------ поиск

    def _load_synonyms(self):
        groups = []
        for f in (SYN_FILE, LEARNED_FILE):
            if os.path.exists(f):
                for row in csv.reader(open(f, encoding='utf-8')):
                    if row and not row[0].startswith('#'):
                        groups.append([norm_text(x) for x in row if x.strip()])
        return groups

    def expand(self, query):
        """Добавляет к запросу синонимы из словаря."""
        q = norm_text(query)
        extra = []
        for g in self.synonyms:
            if any(re.search(r'(^|\s)' + re.escape(t) + r'($|\s)', q) for t in g if t):
                extra += [t for t in g if t not in q]
        return (q + ' ' + ' '.join(extra)).strip()

    def _build_search(self):
        self.synonyms = self._load_synonyms()
        it = self.items.copy()
        it['name'] = it['name'].fillna('').astype(str)
        it['okpd2'] = it['okpd2'].fillna('')
        it['key'] = it['name'].map(norm_text)
        agg = it.groupby(['key', 'okpd2'], as_index=False).agg(
            name=('name', 'first'), okpd2_name=('okpd2_name', 'first'), ktru=('ktru', 'first'),
            ktru_name=('ktru_name', 'first'), unit=('unit', 'first'), n=('reg_number', 'nunique'),
            price=('price', 'median'), regs=('reg_number', lambda x: list(dict.fromkeys(x))[:20]))
        agg = agg[agg.key.str.len() > 2].reset_index(drop=True)
        self.catalog = agg
        text = (agg['key'] + ' ' + agg['ktru_name'].fillna('').map(norm_text)).tolist()
        self.lex = TfidfVectorizer(analyzer='word', ngram_range=(1, 2), min_df=1, sublinear_tf=True)
        self.lex_m = self.lex.fit_transform(text)
        self.sem = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True)
        self.sem_m = self.sem.fit_transform(text)
        self.emb = None
        self.sem_kind = 'символьные n-граммы'
        try:  # если установлена нейросетевая модель – используем ее для смысловой близости
            from sentence_transformers import SentenceTransformer
            self.st = SentenceTransformer('cointegrated/rubert-tiny2')
            self.emb = self.st.encode(text, batch_size=256, normalize_embeddings=True, show_progress_bar=False)
            self.sem_kind = 'нейросеть rubert-tiny2'
        except Exception:
            pass
        # поиск закупок по названию предмета
        ptext = (self.p['object'].fillna('').map(norm_text)).tolist()
        self.p_vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True)
        self.p_m = self.p_vec.fit_transform(ptext)

    def similar(self, query, alpha=None, okpd_filter='', limit=25):
        if alpha is None:
            alpha = load_settings()['alpha']
        q = self.expand(query)
        if not q:
            return {'query': query, 'items': [], 'codes': []}
        s_lex = (self.lex_m @ self.lex.transform([q]).T).toarray().ravel()
        if self.emb is not None:
            qv = self.st.encode([q], normalize_embeddings=True)[0]
            s_sem = self.emb @ qv
        else:
            s_sem = (self.sem_m @ self.sem.transform([q]).T).toarray().ravel()
        score = alpha * s_sem + (1 - alpha) * s_lex
        learned = self._learned_for(query)
        if learned:
            score = score + 0.35 * self.catalog['key'].isin(learned).values
        if okpd_filter:
            score = score * self.catalog['okpd2'].str.startswith(okpd_filter).values
        idx = np.argsort(-score)[:limit]
        idx = [i for i in idx if score[i] > 0.12]
        rows = []
        for i in idx:
            r = self.catalog.iloc[i]
            rows.append({'name': r['name'], 'okpd2': r['okpd2'], 'okpd2_name': r['okpd2_name'],
                         'ktru': r['ktru'], 'group': group_name(r['okpd2']), 'unit': r['unit'],
                         'n': int(r['n']), 'price': to_num(r['price']), 'regs': r['regs'],
                         'score': round(float(score[i]), 3), 's_sem': round(float(s_sem[i]), 3),
                         's_lex': round(float(s_lex[i]), 3), 'learned': r['key'] in learned})
        codes = {}
        for r in rows[:25]:
            c = r['okpd2'][:8] if r['okpd2'] else '—'
            codes.setdefault(c, {'code': c, 'name': r['okpd2_name'], 'n': 0})
            codes[c]['n'] += r['n']
        return clean({'query': query, 'expanded': q, 'alpha': alpha, 'sem_kind': self.sem_kind,
                      'items': rows, 'codes': sorted(codes.values(), key=lambda x: -x['n'])})

    def _learned_for(self, query):
        q = norm_text(query)
        out = set()
        if os.path.exists(LEARNED_FILE):
            for row in csv.reader(open(LEARNED_FILE, encoding='utf-8')):
                if row and norm_text(row[0]) == q:
                    out.update(norm_text(x) for x in row[1:])
        return out

    def learn(self, query, name):
        """Пользователь подтвердил: «name» – тот же товар, что и запрос. Пополняем словарь."""
        q, n = norm_text(query), norm_text(name)
        if not q or not n:
            return False
        with open(LEARNED_FILE, 'a', encoding='utf-8', newline='') as f:
            csv.writer(f).writerow([q, n])
        return True

    # ------------------------------------------------------------ закупки

    def purchase_row(self, r, s):
        groups = s['groups']
        return {
            'reg': r['reg_number'], 'date': r['publish_date'], 'bidding': r['bidding_date'],
            'customer': r['customer'], 'object': r['object'], 'nmck': to_num(r['max_price']),
            'group': r['okpd2_group'], 'group_name': r['group_name'], 'region': r['region_name'],
            'msp': int(r['msp_only'] or 0), 'n_apps': to_num(r['n_apps']),
            'discount': to_num(r['winner_discount']), 'unit_price': int(r['unit_price'] or 0),
            'core': r['okpd2_group'] in groups, 'has_protocol': int(r['has_protocol'] or 0),
            'status': 'торги впереди' if str(r['bidding_date']) >= dt.date.today().isoformat()
            else ('торги прошли' if r['has_protocol'] == 1 else 'нет протокола'),
        }

    def purchases(self, q='', group='', region='', msp='', core='', sort='date', limit=60, offset=0, open_only=''):
        s = load_settings()
        df = self.p
        mask = pd.Series(True, index=df.index)
        if group:
            mask &= df.okpd2_group.str.startswith(group)
        if region:
            mask &= df.region == region
        if msp in ('0', '1'):
            mask &= df.msp_only == int(msp)
        if core == '1':
            mask &= df.okpd2_group.isin(s['groups'])
        if open_only == '1':   # прием заявок еще идет: дата торгов сегодня или позже
            mask &= df.bidding_date.astype(str) >= dt.date.today().isoformat()
        score = None
        if q:
            qq = self.expand(q)
            sc = (self.p_m @ self.p_vec.transform([qq]).T).toarray().ravel()
            score = pd.Series(sc, index=df.index)
            # закупки, в позициях которых есть похожие товары
            sim = self.similar(q, limit=60)
            regs = {r for it in sim['items'] for r in it['regs']}
            score = score + 0.3 * df.index.isin(regs)
            mask &= score > 0.12
        sub = df[mask]
        if score is not None:
            sub = sub.assign(_s=score[mask]).sort_values('_s', ascending=False)
        elif sort == 'nmck':
            sub = sub.sort_values('max_price', ascending=False)
        elif open_only == '1':
            sub = sub.sort_values('bidding_date')
        else:
            sub = sub.sort_values('publish_date', ascending=False)
        total = len(sub)
        rows = [self.purchase_row(r, s) for _, r in sub.iloc[offset:offset + limit].iterrows()]
        return clean({'total': total, 'rows': rows})

    def purchase(self, reg):
        if reg not in self.p.index:
            return None
        s = load_settings()
        r = self.p.loc[reg]
        d = self.purchase_row(r, s)
        its = self.items[self.items.reg_number == reg]
        d['items'] = [{'name': x['name'], 'okpd2': x['okpd2'], 'okpd2_name': x['okpd2_name'], 'ktru': x['ktru'],
                       'unit': x['unit'], 'qty': to_num(x['quantity']), 'price': to_num(x['price']),
                       'sum': to_num(x['sum'])} for _, x in its.iterrows()]
        d['conditions'] = {
            'msp_only': int(r['msp_only'] or 0), 'ban_foreign': int(r['ban_foreign'] or 0),
            'restrict_foreign': int(r['restrict_foreign'] or 0), 'pref_rf': int(r['pref_rf'] or 0),
            'app_guarantee': to_num(r['app_guarantee']), 'contract_guarantee': to_num(r['contract_guarantee']),
            'etp': r['etp'], 'ktru_share': to_num(r['ktru_share'])}
        b = self.bids[self.bids.reg_number == reg].sort_values('rating')
        d['bids'] = [{'rating': to_num(x['rating']), 'price': to_num(x['price']),
                      'discount': to_num(x['discount']), 'win': int(x['win'])} for _, x in b.iterrows()]
        d['customer_inn'] = r['customer_inn']
        d['analysis'] = self.analyze(nmck=d['nmck'], group=d['group'], msp=d['msp'],
                                     app_guarantee=d['conditions']['app_guarantee'],
                                     contract_guarantee=d['conditions']['contract_guarantee'],
                                     exclude=reg, unit_price=d['unit_price'])
        return clean(d)

    # ------------------------------------------------------------ модель P(s)

    def reference(self, nmck, group, msp, exclude=None):
        """Похожие прошлые аукционы: та же группа ОКПД2 → класс → все; близкая НМЦК; тот же режим МСП."""
        h = self.hist
        if exclude:
            h = h[h.index != exclude]
        steps = []
        cand = h[h.okpd2_group == group] if group else h.iloc[0:0]
        level = f'группа {group} ({group_name(group)})'
        if len(cand) < 40:
            cand = h[h.okpd2_main == str(group)[:2]] if group else h.iloc[0:0]
            level = f'класс {str(group)[:2]}'
        if len(cand) < 40:
            cand, level = h, 'все аукционы выборки'
        steps.append(level)
        if msp is not None:
            c2 = cand[cand.msp_only == int(msp)]
            if len(c2) >= 30:
                cand = c2
                steps.append('только для МСП' if msp else 'без ограничения МСП')
        if nmck:
            c3 = cand[(cand.max_price >= nmck / 5) & (cand.max_price <= nmck * 5)]
            if len(c3) >= 30:
                cand = c3
                steps.append('НМЦК от 1/5 до 5 раз')
        return cand, steps

    def fit_ps(self, ref):
        """Логистическая модель P(s) = 1 / (1 + e^–(b0 + b1·s)), s в процентах.

        Для каждого прошлого аукциона известно снижение победителя d. Компания выиграла бы
        его при снижении s > d. Обучаем логистическую регрессию на парах (s, победа) по сетке s.
        """
        d = ref.winner_discount.values * 100
        grid = np.arange(0, S_MAX * 100 + 1, 1.0)
        S = np.repeat(grid, len(d))
        D = np.tile(d, len(grid))
        y = (S > D + 1e-9).astype(int)
        if y.min() == y.max():
            return -2.0, 0.1
        m = LogisticRegression(C=100.0, max_iter=500).fit(S.reshape(-1, 1), y)
        return float(m.intercept_[0]), float(m.coef_[0][0])

    def analyze(self, nmck, group='', msp=1, app_guarantee=None, contract_guarantee=None,
                exclude=None, unit_price=0, settings=None, cost=None):
        s = settings or load_settings()
        ref, steps = self.reference(nmck, group, msp, exclude)
        b0, b1 = self.fit_ps(ref)
        n = len(ref)
        single = float((ref.n_apps <= 1).mean()) if n else None
        stats = {
            'n_ref': n, 'steps': steps, 'single_share': single,
            'avg_apps': float(ref.n_apps.mean()) if n else None,
            'median_discount': float(ref.winner_discount.median()) if n else None,
            'p75_discount': float(ref.winner_discount.quantile(0.75)) if n else None,
            'hist': np.histogram(ref.winner_discount.clip(0, 0.6) * 100, bins=12, range=(0, 60))[0].tolist(),
        }
        if not nmck:
            return clean({'ok': False, 'reason': 'нет НМЦК', 'stats': stats, 'b0': b0, 'b1': b1})
        C = cost if cost is not None else s['cost_ratio'] * nmck
        og = app_guarantee if app_guarantee else 0.0
        ok_base = contract_guarantee if contract_guarantee else 0.0
        z_uch = s['prep_hours'] * s['hour_rate'] + og * s['money_rate'] * s['guarantee_days'] / 365 + s['other_costs']
        curve = []
        best = None
        for k in range(0, int(S_MAX * 100) + 1):
            sv = k / 100
            p = 1 / (1 + math.exp(-(b0 + b1 * k)))
            ok = ok_base * (1.5 if sv >= ANTIDUMP else 1.0)
            z_k = ok * s['money_rate'] * s['contract_days'] / 365
            profit_win = nmck * (1 - sv) - C - z_k
            e = p * profit_win - z_uch
            row = {'s': k, 'p': p, 'e': e, 'profit_win': profit_win, 'price': nmck * (1 - sv)}
            curve.append(row)
            if best is None or e > best['e']:
                best = row
        empirical = [{'s': k, 'p': float((ref.winner_discount.values * 100 < k).mean()) if n else None}
                     for k in range(0, int(S_MAX * 100) + 1, 5)]
        participate = best['e'] > 0 and best['p'] >= s['min_p'] and not unit_price
        reasons = []
        if unit_price:
            reasons.append('аукцион на цену за единицу: снижение от НМЦК не сравнимо, нужен ручной расчет')
        if best['e'] <= 0:
            reasons.append('ожидаемая выгода не положительна ни при каком снижении')
        if best['p'] < s['min_p']:
            reasons.append(f'вероятность победы ниже порога {s["min_p"]:.0%}')
        if best['s'] >= ANTIDUMP * 100:
            reasons.append('оптимум в зоне антидемпинга: обеспечение контракта ×1,5')
        return clean({
            'ok': True, 'participate': bool(participate), 'reasons': reasons,
            'b0': b0, 'b1': b1, 'stats': stats, 'cost': C, 'z_uch': z_uch,
            'z_parts': {'prep': s['prep_hours'] * s['hour_rate'],
                        'money': og * s['money_rate'] * s['guarantee_days'] / 365, 'other': s['other_costs']},
            'best': best, 'curve': curve, 'empirical': empirical, 'nmck': nmck,
            'app_guarantee': og, 'contract_guarantee': ok_base, 'settings': s,
        })

    # ------------------------------------------------------------ документы

    def docs_list(self, reg):
        folder = os.path.join(DATA, 'docs', reg)
        local = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        a = self.att[self.att.reg_number == reg]
        files = [{'kind': r['kind'], 'kind_name': r['kind_name'], 'name': r['file_name'], 'url': r['url'],
                  'size': to_num(r['size'])} for _, r in a.iterrows()]
        return clean({'reg': reg, 'files': files, 'local': local})

    def doc_analyze(self, data, filename, reg=None, save=False):
        import docs
        if reg and save:
            folder = os.path.join(DATA, 'docs', re.sub(r'\D', '', reg))
            os.makedirs(folder, exist_ok=True)
            open(os.path.join(folder, os.path.basename(filename)), 'wb').write(data)
        f = docs.analyze_file(data, filename)
        if not f.get('ok'):
            return f
        # связь с каталогом: к каким группам ОКПД2 относятся товары из спецификации
        links = []
        for name in f['product_lines'][:12]:
            sim = self.similar(name, limit=3)
            if sim['items']:
                top = sim['items'][0]
                links.append({'name': name, 'match': top['name'], 'okpd2': top['okpd2'], 'group': top['group'],
                              'n': top['n'], 'score': top['score']})
        f['links'] = links
        # пересчет выгоды с реальным сроком блокировки денег, если документ относится к закупке
        if reg and reg in self.p.index and f['calc_hint']['contract_days']:
            st = dict(load_settings())
            st['contract_days'] = f['calc_hint']['contract_days']
            r = self.p.loc[reg]
            cg = to_num(r['contract_guarantee'])
            if f['security'].get('contract') and to_num(r['max_price']):
                cg = to_num(r['max_price']) * f['security']['contract']['percent'] / 100
            a = self.analyze(nmck=to_num(r['max_price']), group=r['okpd2_group'], msp=int(r['msp_only'] or 0),
                             app_guarantee=to_num(r['app_guarantee']), contract_guarantee=cg, exclude=reg,
                             unit_price=int(r['unit_price'] or 0), settings=st)
            f['recalc'] = {'s': a['best']['s'], 'p': a['best']['p'], 'e': a['best']['e'],
                           'contract_days': st['contract_days'], 'contract_guarantee': cg}
        return clean(f)

    def doc_local(self, reg, name):
        path = os.path.join(DATA, 'docs', re.sub(r'\D', '', reg), os.path.basename(name))
        if not os.path.isfile(path):
            return {'ok': False, 'error': 'файл не найден'}
        return self.doc_analyze(open(path, 'rb').read(), name, reg=reg)

    # ------------------------------------------------------------ обзор рынка

    def overview(self):
        s = load_settings()
        p = self.p
        h = self.hist
        comp = h[h.n_apps >= 2]
        by_apps = h.assign(k=h.n_apps.clip(upper=8)).groupby('k').agg(
            n=('reg_number', 'count'), d=('winner_discount', 'median')).reset_index()
        by_group = p.groupby('okpd2_group').agg(n=('reg_number', 'count'), sum=('max_price', 'sum')).reset_index()
        hg = h.groupby('okpd2_group').agg(apps=('n_apps', 'mean'), d=('winner_discount', 'median'),
                                          single=('n_apps', lambda x: (x <= 1).mean())).reset_index()
        by_group = by_group.merge(hg, on='okpd2_group', how='left')
        by_group = by_group[by_group.okpd2_group.isin(GROUPS.keys())].sort_values('n', ascending=False)
        by_group['name'] = by_group.okpd2_group.map(group_name)
        by_group['core'] = by_group.okpd2_group.isin(s['groups'])
        msp = h.groupby('msp_only').agg(n=('reg_number', 'count'), apps=('n_apps', 'mean'),
                                        d=('winner_discount', 'mean'),
                                        single=('n_apps', lambda x: (x <= 1).mean())).reset_index()
        months = p.groupby(p.publish_date.str[:7]).reg_number.count()
        months = months[months > 100]
        return clean({
            'total': len(p), 'sum': float(p.max_price.sum()), 'with_protocol': int(p.has_protocol.sum()),
            'bids': len(self.bids), 'items': len(self.items),
            'single_share': float((h.n_apps <= 1).mean()), 'msp_share': float(p.msp_only.mean()),
            'comp_discount': float(comp.winner_discount.median()),
            'core_n': int(p.okpd2_group.isin(s['groups']).sum()),
            'period': period_name(months.index.min(), months.index.max()) if len(months) else '',
            'by_apps': by_apps.to_dict('records'), 'by_group': by_group.to_dict('records'),
            'msp': msp.to_dict('records'), 'company': s['company'], 'sem_kind': self.sem_kind,
        })
