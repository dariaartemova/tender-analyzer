'use strict';
/* Интерфейс системы анализа закупок. Чистый JavaScript, без сторонних библиотек. */

const $ = (s, el = document) => el.querySelector(s);
const view = $('#view');
const api = async (path, body) => {
  const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
  return r.json();
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const nf = (x, d = 0) => Number(x).toLocaleString('ru-RU', { minimumFractionDigits: d, maximumFractionDigits: d });
function money(x, short = true) {
  if (x == null || isNaN(x)) return '–';
  const a = Math.abs(x);
  if (!short) return nf(x) + ' ₽';
  if (a >= 1e9) return nf(x / 1e9, 1) + ' млрд ₽';
  if (a >= 1e6) return nf(x / 1e6, a >= 1e8 ? 0 : 2) + ' млн ₽';
  if (a >= 1e3) return nf(x / 1e3, 0) + ' тыс. ₽';
  return nf(x) + ' ₽';
}
const pct = (x, d) => x == null || isNaN(x) ? '–' : nf(x * 100, d ?? (Math.abs(x) < 0.1 && x !== 0 ? 1 : 0)) + '%';
const plural = (n, a, b, c) => { const m = n % 100, k = n % 10; return (m > 10 && m < 20) ? c : k === 1 ? a : (k > 1 && k < 5) ? b : c; };
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 2600); }
const ICON = {
  arrow: '<svg viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
  search: '<svg class="ic" viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>',
  target: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r=".5"/></svg>',
  layers: '<svg viewBox="0 0 24 24"><path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/></svg>',
  calc: '<svg viewBox="0 0 24 24"><path d="M4 19l5-6 4 3 7-9"/><circle cx="20" cy="7" r="1"/></svg>',
  shield: '<svg viewBox="0 0 24 24"><path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/></svg>',
  upload: '<svg viewBox="0 0 24 24"><path d="M12 16V4M7 9l5-5 5 5"/><path d="M5 15v4h14v-4"/></svg>',
};

/* ---------------- графики (SVG) ---------------- */
function barsSVG(data, { h = 190, fmt = v => v, hiKey = 'hi', unit = '' } = {}) {
  const w = 560, pad = 26, n = data.length, max = Math.max(...data.map(d => d.value), 1e-9);
  const bw = (w - pad * 2) / n;
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h + 40}" width="100%"><defs><linearGradient id="gi" x1="0" y1="1" x2="1" y2="0">
    <stop offset="0" stop-color="#8EC5FC"/><stop offset=".35" stop-color="#B9A7FF"/><stop offset=".65" stop-color="#F2A7E4"/><stop offset="1" stop-color="#FFD3A6"/></linearGradient></defs>`;
  data.forEach((d, i) => {
    const bh = Math.max(3, (d.value / max) * (h - 26)), x = pad + i * bw + bw * 0.18, y = h - bh;
    s += `<rect x="${x}" y="${y}" width="${bw * 0.64}" height="${bh}" rx="${Math.min(10, bw * 0.3)}" fill="${d[hiKey] ? 'url(#gi)' : '#D9DCE1'}"/>`;
    s += `<text x="${x + bw * 0.32}" y="${y - 7}" text-anchor="middle" class="lbl">${fmt(d.value)}${unit}</text>`;
    s += `<text x="${x + bw * 0.32}" y="${h + 18}" text-anchor="middle">${esc(d.label)}</text>`;
  });
  return s + '</svg>';
}

function curveSVG(curve, key, { sel = 0, best = null, emp = null, h = 200, fmt = v => v, zero = false } = {}) {
  const w = 560, l = 66, r = 14, t = 14, b = 26;
  const xs = curve.map(c => c.s), ys = curve.map(c => c[key]);
  const xmax = Math.max(...xs), ymax = Math.max(...ys, ...(emp ? emp.map(e => e.p ?? 0) : [])), ymin = zero ? Math.min(0, ...ys) : 0;
  const X = v => l + (v / xmax) * (w - l - r), Y = v => t + (1 - (v - ymin) / ((ymax - ymin) || 1)) * (h - t - b);
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" width="100%"><defs><linearGradient id="gl${key}" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#8EC5FC"/><stop offset=".4" stop-color="#B9A7FF"/><stop offset=".7" stop-color="#F2A7E4"/><stop offset="1" stop-color="#FFC58F"/></linearGradient></defs>`;
  for (let i = 0; i <= 3; i++) {
    const v = ymin + (ymax - ymin) * i / 3, y = Y(v);
    s += `<line x1="${l}" x2="${w - r}" y1="${y}" y2="${y}" stroke="rgba(0,0,0,.06)"/><text x="${l - 8}" y="${y + 4}" text-anchor="end">${fmt(v)}</text>`;
  }
  for (let v = 0; v <= xmax; v += 10) s += `<text x="${X(v)}" y="${h - 6}" text-anchor="middle">${v}%</text>`;
  if (zero && ymin < 0) s += `<line x1="${l}" x2="${w - r}" y1="${Y(0)}" y2="${Y(0)}" stroke="rgba(0,0,0,.25)" stroke-dasharray="3 4"/>`;
  s += `<line x1="${X(25)}" x2="${X(25)}" y1="${t}" y2="${h - b}" stroke="rgba(0,0,0,.12)" stroke-dasharray="2 4"/><text x="${X(25) + 4}" y="${t + 10}" text-anchor="start">антидемпинг</text>`;
  if (emp) emp.forEach(e => { if (e.p != null) s += `<circle cx="${X(e.s)}" cy="${Y(e.p)}" r="3.2" fill="#C5C9D0"/>`; });
  const path = curve.map((c, i) => `${i ? 'L' : 'M'}${X(c.s).toFixed(1)},${Y(c[key]).toFixed(1)}`).join('');
  s += `<path d="${path}" fill="none" stroke="#15161A" stroke-width="2.2" stroke-linejoin="round"/>`;
  if (best) s += `<circle cx="${X(best.s)}" cy="${Y(best[key])}" r="7" fill="url(#gl${key})" stroke="#fff" stroke-width="2.5"/>`;
  const c = curve[sel];
  s += `<line x1="${X(c.s)}" x2="${X(c.s)}" y1="${t}" y2="${h - b}" stroke="#15161A" stroke-width="1" opacity=".35"/>`;
  s += `<circle cx="${X(c.s)}" cy="${Y(c[key])}" r="4.5" fill="#fff" stroke="#15161A" stroke-width="2"/>`;
  return s + '</svg>';
}

/* ---------------- роутер ---------------- */
const routes = { '': overview, purchases, p: purchase, similar, docs: docsPage, calc, settings };
async function router() {
  const [name, arg] = location.hash.replace(/^#\/?/, '').split('/');
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.route === (name === 'p' ? 'purchases' : name)));
  view.innerHTML = '<div class="skeleton"></div>';
  window.scrollTo({ top: 0 });
  try { await (routes[name] || overview)(decodeURIComponent(arg || '')); }
  catch (e) { view.innerHTML = `<div class="card"><h3>Что-то пошло не так</h3><p class="ink2">${esc(e.message)}</p></div>`; }
}
window.addEventListener('hashchange', router);

/* ---------------- обзор ---------------- */
async function overview() {
  const o = await api('/api/overview');
  // пример на главной: закупка прожекторов из ВКР, если ее нет – первая подходящая прошедшая закупка
  let ex = null, exA = null;
  try { const d = await api('/api/purchase/0373200230726000051'); if (d.analysis) { ex = d; exA = d.analysis; } } catch (e) { }
  if (!exA) {
    ex = (await api('/api/purchases?core=1&limit=400')).rows.find(r => r.has_protocol && !r.unit_price && r.nmck > 3e5);
    exA = ex ? (await api('/api/purchase/' + ex.reg)).analysis : null;
  }
  const apps = o.by_apps.filter(d => d.k >= 1).map(d => ({ label: d.k >= 8 ? '8+' : String(d.k), value: d.d * 100 }));
  const amax = Math.max(...apps.map(d => d.value)); apps.forEach(d => d.hi = d.value === amax);
  const groups = o.by_group.slice(0, 12);
  const gmax = Math.max(...groups.map(g => g.n));
  const msp1 = o.msp.find(m => m.msp_only === 1) || {}, msp0 = o.msp.find(m => m.msp_only === 0) || {};
  view.innerHTML = `
  <section class="hero">
    <div>
      <div class="badge"><span>ЕИС</span><span><i class="dot"></i>${esc(o.period)}, Москва и область</span></div>
      <h1>Какие закупки стоит <em>выигрывать</em> и по какой цене</h1>
      <p class="lead">Система находит электротехнику в госзакупках, даже если товар назван по-разному, и считает вероятность победы и выгоду для каждой цены.</p>
      <div class="hero-actions">
        <a class="cta" href="#/purchases">Найти закупки ${ICON.arrow}</a>
        <a class="cta ghost" href="#/similar">Похожие товары</a>
      </div>
      <div class="proof"><div class="avatars"><i></i><i></i><i></i></div>${nf(o.bids)} ценовых предложений участников в основе модели</div>
    </div>
    <div class="mock">
      ${exA ? `<div class="card">
        <div class="row between"><span class="chip"><span class="pt iri"></span>${esc(ex.group_name)}</span><span class="muted" style="font-size:12px">пример</span></div>
        <p class="fade" style="font-weight:600;margin:14px 0 6px;max-height:68px">${esc(ex.object)}</p>
        <div class="row between" style="align-items:flex-end;margin-top:10px">
          <div><div class="muted" style="font-size:12px">оптимальное снижение</div><div class="big-num iri-text">${exA.best.s}%</div></div>
          <div class="verdict ${exA.participate ? '' : 'no'}"><span class="ring"></span>${exA.participate ? 'Участвовать' : 'Пропустить'}</div>
        </div>
        <div style="margin-top:16px">${curveSVG(exA.curve, 'p', { sel: exA.best.s, best: exA.best, h: 150, fmt: v => pct(v) })}</div>
        <div class="row" style="gap:8px;margin-top:6px">
          <span class="chip">P(s*) ${pct(exA.best.p)}</span><span class="chip">НМЦК ${money(exA.nmck)}</span><span class="chip">выгода ${money(exA.best.e)}</span>
        </div>
        <a class="cta ghost" style="margin-top:16px" href="#/p/${ex.reg}">Открыть закупку ${ICON.arrow}</a>
      </div>` : ''}
    </div>
  </section>

  <div class="kpi-strip">
    <div class="lbl">Рынок электротехники<br>и электроники в ЕИС</div>
    <div class="kpi"><b>${nf(o.total)}</b><span>закупок</span></div>
    <div class="kpi"><b>${money(o.sum)}</b><span>общая НМЦК</span></div>
    <div class="kpi"><b>${pct(o.single_share)}</b><span>с одним участником</span></div>
    <div class="kpi"><b>${pct(o.msp_share)}</b><span>только для МСП</span></div>
  </div>

  <section class="section">
    <div class="section-head"><h2>Что видно на рынке</h2><div class="underline"></div></div>
    <div class="grid bento">
      <div class="card">
        <h3>Больше участников – сильнее снижение</h3>
        <div class="sub">Медианное снижение цены победителем в зависимости от числа участников аукциона</div>
        <div style="margin-top:18px">${barsSVG(apps, { fmt: v => nf(v, 0), unit: '%' })}</div>
      </div>
      <div class="grid" style="gap:18px">
        <div class="card">
          <h3>Каждый третий аукцион без борьбы</h3>
          <div class="row" style="align-items:flex-end;gap:16px;margin-top:12px">
            <div class="big-num">${pct(o.single_share)}</div>
            <p class="ink2" style="margin:0 0 6px;font-size:14px">аукционов прошли с одной заявкой. Контракт – по начальной цене.</p>
          </div>
        </div>
        <div class="card">
          <h3>Закупки только для МСП</h3>
          <div class="stat"><span>Участников в среднем</span><b>${nf(msp1.apps, 1)} против ${nf(msp0.apps, 1)}</b></div>
          <div class="stat"><span>Среднее снижение</span><b>${pct(msp1.d)} против ${pct(msp0.d)}</b></div>
          <div class="stat"><span>С одним участником</span><b>${pct(msp1.single)} против ${pct(msp0.single)}</b></div>
        </div>
      </div>
    </div>
  </section>

  <section class="section">
    <div class="section-head"><h2>Группы товаров</h2><p>Цветом отмечены группы, близкие к ассортименту компании. Их можно поменять в параметрах.</p><div class="underline"></div></div>
    <div class="card">
      <table><thead><tr><th>Группа ОКПД2</th><th>Закупок</th><th class="num">Участников</th><th class="num">Снижение</th><th class="num">Одна заявка</th></tr></thead><tbody>
      ${groups.map(g => `<tr><td><b>${esc(g.name)}</b><div class="muted" style="font-size:12px">${g.okpd2_group}</div></td>
        <td style="width:34%"><div class="row"><div class="bar" style="flex:1"><i class="${g.core ? 'iri' : ''}" style="width:${g.n / gmax * 100}%"></i></div><span style="width:38px;text-align:right">${g.n}</span></div></td>
        <td class="num">${nf(g.apps, 1)}</td><td class="num">${pct(g.d)}</td><td class="num">${pct(g.single)}</td></tr>`).join('')}
      </tbody></table>
    </div>
  </section>

  <section class="section">
    <div class="section-head"><h2>Почему этой системе можно доверять</h2><div class="underline"></div></div>
    <div class="grid g4">
      <div class="why"><div class="ic">${ICON.layers}</div><h4>Реальные данные ЕИС</h4><p>${nf(o.total)} закупок, ${nf(o.items)} позиций и ${nf(o.bids)} ставок из официального сервиса.</p></div>
      <div class="why"><div class="ic">${ICON.target}</div><h4>Один товар – разные коды</h4><p>Поиск по смыслу названия находит товар, даже если заказчик выбрал другой код ОКПД2.</p></div>
      <div class="why"><div class="ic">${ICON.calc}</div><h4>Цена на основе вероятности</h4><p>Оптимальное снижение – там, где ожидаемая выгода максимальна, а не «наугад».</p></div>
      <div class="why"><div class="ic">${ICON.shield}</div><h4>Прозрачный расчет</h4><p>Каждую цифру можно раскрыть: формула, данные и допущения видны в карточке.</p></div>
    </div>
  </section>

  <section class="section faq">
    <div><h2 style="font-size:26px">Частые вопросы</h2><div class="underline" style="margin:12px 0 0"></div><p class="ink2" style="margin-top:14px">Как устроена система и откуда берутся цифры.</p></div>
    <div>
      <details class="q"><summary>Откуда данные?</summary><div>Из официального сервиса отдачи информации ЕИС (44-ФЗ): извещения об электронных аукционах, итоговые протоколы с ценами всех участников и контракты. Период ${esc(o.period)}, Москва и Московская область, классы ОКПД2 26 и 27.</div></details>
      <details class="q"><summary>Как считается вероятность победы P(s)?</summary><div>Система отбирает похожие прошлые аукционы (та же группа ОКПД2, тот же режим МСП, близкая НМЦК) и смотрит, с каким снижением они были выиграны. На этих данных обучается логистическая модель P(s) = 1 / (1 + e<sup>–(b0 + b1·s)</sup>).</div></details>
      <details class="q"><summary>Что такое оптимальное снижение s*?</summary><div>Снижение, при котором ожидаемая выгода Э(s) = P(s)·(НМЦК·(1 – s) – С – Зк) – Зуч максимальна. Перебираются все значения от 0 до 60% с шагом 1%.</div></details>
      <details class="q"><summary>Как работает поиск похожих товаров?</summary><div>Гибридная оценка S = α·Sсем + (1 – α)·Sлекс: смысловая близость (${esc(o.sem_kind)}) плюс совпадение слов, с учетом словаря синонимов. Подтвержденные пользователем совпадения сохраняются и усиливают поиск.</div></details>
      <details class="q"><summary>Что поменяется, когда будут данные компании?</summary><div>Себестоимость будет браться из прайс-листа, а не долей от НМЦК, затраты на участие – из реальных данных, а набор групп – по ассортименту. Все это задается в разделе параметров.</div></details>
    </div>
  </section>`;
}

/* ---------------- закупки ---------------- */
const pState = { q: '', core: '1', region: '', msp: '', offset: 0 };
async function purchases() {
  view.innerHTML = `
    <div class="section-head" style="margin-top:12px"><div class="badge" style="margin-bottom:16px"><span>ЕИС</span><span><i class="dot"></i>электронные аукционы</span></div>
      <h2 style="font-size:36px">Закупки</h2><p>Поиск понимает синонимы и разные названия: попробуйте «БП 24В» или «ИБП».</p></div>
    <div class="search" style="max-width:760px;margin:0 auto">${ICON.search}<input id="q" placeholder="Что ищем? Например, блок питания 24В" value="${esc(pState.q)}"><button class="cta" id="go">Найти</button></div>
    <div class="row wrap" style="justify-content:center;margin:18px 0 26px;gap:8px">
      <button class="chip btn ${pState.open === '1' ? 'on' : ''}" data-k="open" data-v="${pState.open === '1' ? '' : '1'}" data-tip="Торги еще не прошли – можно подать заявку">Прием заявок</button>
      <button class="chip btn ${pState.core === '1' ? 'on' : ''}" data-k="core" data-v="${pState.core === '1' ? '' : '1'}" data-tip="Группы из параметров компании">Группы компании</button>
      <button class="chip btn ${pState.region === '77' ? 'on' : ''}" data-k="region" data-v="${pState.region === '77' ? '' : '77'}">Москва</button>
      <button class="chip btn ${pState.region === '50' ? 'on' : ''}" data-k="region" data-v="${pState.region === '50' ? '' : '50'}">Московская обл.</button>
      <button class="chip btn ${pState.msp === '1' ? 'on' : ''}" data-k="msp" data-v="${pState.msp === '1' ? '' : '1'}">Только для МСП</button>
    </div>
    <div id="count" class="muted" style="text-align:center;margin-bottom:14px;font-size:13px"></div>
    <div class="list" id="list"><div class="skeleton"></div></div>
    <div style="text-align:center;margin-top:22px"><button class="cta ghost" id="more" style="display:none">Показать еще</button></div>`;
  const load = async (append) => {
    const qs = new URLSearchParams({ q: pState.q, open: pState.open || '', core: pState.core, region: pState.region, msp: pState.msp, limit: 40, offset: pState.offset });
    const d = await api('/api/purchases?' + qs);
    $('#count').textContent = `Найдено ${nf(d.total)} ${plural(d.total, 'закупка', 'закупки', 'закупок')}`;
    const html = d.rows.map(itemHTML).join('') || '<div class="card soft" style="text-align:center">Ничего не нашлось. Попробуйте другие слова или снимите фильтры.</div>';
    $('#list').innerHTML = append ? $('#list').innerHTML + html : html;
    $('#more').style.display = pState.offset + 40 < d.total ? '' : 'none';
  };
  const search = () => { pState.q = $('#q').value.trim(); pState.offset = 0; load(false); };
  $('#go').onclick = search;
  $('#q').onkeydown = e => { if (e.key === 'Enter') search(); };
  view.querySelectorAll('.chip.btn').forEach(b => b.onclick = () => { pState[b.dataset.k] = b.dataset.v; pState.offset = 0; purchases(); });
  $('#more').onclick = () => { pState.offset += 40; load(true); };
  $('#list').onclick = e => { const it = e.target.closest('.item'); if (it) location.hash = '#/p/' + it.dataset.reg; };
  await load(false);
}

function itemHTML(r) {
  const comp = r.n_apps == null ? '' : r.n_apps <= 1 ? '<span class="chip"><span class="pt iri"></span>1 участник</span>' :
    `<span class="chip">${nf(r.n_apps)} ${plural(r.n_apps, 'участник', 'участника', 'участников')}</span>`;
  return `<div class="item" data-reg="${r.reg}">
    <div><div class="t">${esc(r.object)}</div><div class="c">${esc(r.customer)}</div>
      <div class="chips">${r.status === 'торги впереди' ? '<span class="chip"><span class="pt iri"></span>прием заявок</span>' : ''}<span class="chip">${esc(r.group_name)}</span>${r.msp ? '<span class="chip">МСП</span>' : ''}${comp}
      ${r.discount != null && !r.unit_price ? `<span class="chip">снижение ${pct(r.discount)}</span>` : ''}${r.unit_price ? '<span class="chip">цена за единицу</span>' : ''}</div></div>
    <div class="r"><b>${money(r.nmck)}</b><span class="muted" style="font-size:12px">${r.status === 'торги впереди' ? 'торги ' + esc(r.bidding) : esc(r.date)}, ${esc(r.region)}</span></div></div>`;
}

/* ---------------- карточка закупки ---------------- */
async function purchase(reg) {
  const d = await api('/api/purchase/' + reg);
  const a = d.analysis, c = d.conditions;
  const fact = d.bids.length ? `
    <div class="card">
      <h3>Как прошли торги на самом деле</h3><div class="sub">Проверка модели: сравните реальное снижение победителя с рекомендованным</div>
      <table style="margin-top:12px"><thead><tr><th>Место</th><th class="num">Цена</th><th class="num">Снижение</th></tr></thead><tbody>
      ${d.bids.map(b => `<tr class="${b.win ? 'win' : ''}"><td>${b.rating ?? '–'}${b.win ? ' <span class="chip" style="margin-left:6px"><span class="pt iri"></span>победитель</span>' : ''}</td><td class="num">${money(b.price, false)}</td><td class="num">${d.unit_price ? '–' : pct(b.discount)}</td></tr>`).join('')}
      </tbody></table></div>` : '';
  view.innerHTML = `
    <div class="row" style="gap:14px;margin:8px 0 22px"><button class="back" onclick="history.length>1?history.back():location.hash='#/purchases'">${ICON.back}</button>
      <div class="badge"><span>№ ${esc(d.reg)}</span><span><i class="dot"></i>${esc(d.status)}</span></div></div>
    <h2 style="font-size:30px;line-height:1.2;max-width:900px">${esc(d.object)}</h2>
    <p class="ink2" style="margin:10px 0 26px">${esc(d.customer)}</p>
    <div class="row wrap" style="gap:8px;margin-bottom:26px">
      <span class="chip dark">НМЦК ${money(d.nmck)}</span><span class="chip">${esc(d.group_name)}</span><span class="chip">${esc(d.region)}</span>
      ${c.msp_only ? '<span class="chip"><span class="pt iri"></span>только для МСП</span>' : ''}
      ${c.ban_foreign ? '<span class="chip">запрет иностранных товаров</span>' : ''}${c.restrict_foreign ? '<span class="chip">ограничение иностранных</span>' : ''}${c.pref_rf ? '<span class="chip">преимущество РФ</span>' : ''}
      <span class="chip">${esc(c.etp)}</span>
    </div>
    <div id="an"></div>
    <section class="section" style="margin-top:40px">
      <div class="grid g2" style="align-items:start">
        <div class="card"><h3>Документы закупки</h3><div class="sub">проект контракта, описание объекта закупки и другие файлы из ЕИС</div><div class="files" id="pfiles" style="margin-top:8px"><div class="skeleton" style="height:60px"></div></div></div>
        <div class="drop" id="pdrop"><div class="ic">${ICON.upload}</div><b class="mont">Загрузите ТЗ или проект контракта</b><p class="ink2" style="font-size:13.5px;margin:6px 0 0">Перетащите файл сюда или нажмите. Подойдут .docx, .pdf, .txt</p><input type="file" id="pfile" accept=".docx,.pdf,.txt" hidden></div>
      </div>
      <div id="pdoc" style="margin-top:18px"></div>
    </section>
    <section class="section" style="margin-top:40px">
      <div class="grid ${fact ? 'g2' : ''}">
        <div class="card"><h3>Позиции закупки</h3><div class="sub">${d.items.length} ${plural(d.items.length, 'позиция', 'позиции', 'позиций')}</div>
          <div style="max-height:420px;overflow:auto;margin-top:10px"><table><thead><tr><th>Наименование</th><th>ОКПД2</th><th class="num">Кол-во</th><th class="num">Сумма</th></tr></thead><tbody>
          ${d.items.map(i => `<tr><td>${esc(i.name)}${i.ktru ? `<div class="muted" style="font-size:11.5px">КТРУ ${esc(i.ktru)}</div>` : ''}</td><td class="muted">${esc(i.okpd2)}</td><td class="num">${i.qty != null ? nf(i.qty, i.qty % 1 ? 2 : 0) + ' ' + esc(i.unit || '') : '–'}</td><td class="num">${money(i.sum)}</td></tr>`).join('')}
          </tbody></table></div></div>
        ${fact}
      </div>
    </section>`;
  renderAnalysis($('#an'), a, { unit_price: d.unit_price });
  const fl = await api('/api/docs/' + reg);
  $('#pfiles').innerHTML = !fl.files.length && !fl.local.length ? '<p class="ink2" style="font-size:14px">Список документов появится после обновления таблиц ЕИС (attachments.csv).</p>' :
    fl.files.map(f => {
      const ext = (f.name.split('.').pop() || '').trim();
      const here = fl.local.find(x => x.replace(/_/g, ' ').trim() === f.name.replace(/[\\/:*?"<>|]+/g, '_').replace(/_/g, ' ').trim());
      return `<div class="f"><div class="ext">${esc(ext.slice(0, 4))}</div><div class="n"><b>${esc(f.name)}</b><span>${esc(f.kind_name)}</span></div>
        ${here ? `<button class="chip btn on" data-local="${esc(here)}">Разобрать</button>` : `<a class="chip btn" href="${esc(f.url)}" target="_blank" rel="noopener" data-tip="Откроется на сайте ЕИС">Скачать</a>`}</div>`;
    }).join('') + fl.local.filter(x => !fl.files.some(f => f.name.replace(/[\\/:*?"<>|]+/g, '_').trim() === x)).map(x =>
      `<div class="f"><div class="ext">${esc(x.split('.').pop().slice(0, 4))}</div><div class="n"><b>${esc(x)}</b><span>загружен вручную</span></div><button class="chip btn on" data-local="${esc(x)}">Разобрать</button></div>`).join('');
  $('#pfiles').onclick = async e => {
    const b = e.target.closest('[data-local]'); if (!b) return;
    $('#pdoc').innerHTML = '<div class="skeleton"></div>';
    renderDoc($('#pdoc'), await api('/api/doc_local?' + new URLSearchParams({ reg, name: b.dataset.local })));
  };
  setupDrop($('#pdrop'), $('#pfile'), async file => {
    $('#pdoc').innerHTML = '<div class="skeleton"></div>';
    renderDoc($('#pdoc'), await upload(file, reg));
  });
}

/* ---------------- анализ документов ---------------- */
async function upload(file, reg = '') {
  const r = await fetch('/api/doc_upload?' + new URLSearchParams({ name: file.name, reg }), { method: 'POST', body: file });
  return r.json();
}
function setupDrop(zone, input, onFile) {
  zone.onclick = () => input.click();
  input.onchange = () => input.files[0] && onFile(input.files[0]);
  zone.ondragover = e => { e.preventDefault(); zone.classList.add('over'); };
  zone.ondragleave = () => zone.classList.remove('over');
  zone.ondrop = e => { e.preventDefault(); zone.classList.remove('over'); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); };
}
async function docsPage() {
  view.innerHTML = `
    <div class="section-head" style="margin-top:12px"><div class="badge" style="margin-bottom:16px"><span>NLP</span><span><i class="dot"></i>извлечение информации из текста</span></div>
      <h2 style="font-size:36px">Анализ тендерной документации</h2><p>Система прочитает проект контракта или ТЗ и найдет сроки, оплату, штрафы, обеспечение, гарантию, требования к товару и характеристики. К каждому факту – цитата из документа.</p></div>
    <div class="drop" id="ddrop" style="max-width:760px;margin:0 auto"><div class="ic">${ICON.upload}</div><b class="mont" style="font-size:17px">Перетащите документ сюда</b><p class="ink2" style="font-size:14px;margin:6px 0 0">или нажмите, чтобы выбрать файл: .docx, .pdf, .txt</p><input type="file" id="dfile" accept=".docx,.pdf,.txt" hidden></div>
    <div class="row" style="justify-content:center;gap:10px;margin:16px 0 30px"><span class="ink2" style="font-size:13px">Номер закупки (необязательно), чтобы пересчитать выгоду с условиями документа</span><input class="inp" id="dreg" style="width:230px" placeholder="0373200..."></div>
    <div id="dres"></div>`;
  setupDrop($('#ddrop'), $('#dfile'), async file => {
    $('#dres').innerHTML = '<div class="skeleton"></div>';
    renderDoc($('#dres'), await upload(file, $('#dreg').value.trim()));
  });
}

function renderDoc(el, f) {
  if (!f.ok) { el.innerHTML = `<div class="card soft"><h3>Не получилось разобрать файл</h3><p class="ink2">${esc(f.error)}</p></div>`; return; }
  const fact = (label, value, q) => `<div class="fact"><div class="top"><span>${label}</span><b>${value}</b></div>${q ? `<div class="qt">${esc(q)}</div>` : ''}</div>`;
  const d = f.delivery, days = x => `${x.days} ${x.kind} ${plural(x.days, 'день', 'дня', 'дней')}`;
  const terms = [
    d.days[0] ? fact('Срок поставки', days(d.days[0]), d.days[0].quote) : d.dates[0] ? fact('Срок поставки', 'до ' + d.dates[0].date, d.dates[0].quote) : fact('Срок поставки', 'не найден', ''),
    d.by_request ? fact('Порядок поставки', 'партиями по заявкам', '') : '',
    f.place[0] ? fact('Место поставки', esc(f.place[0].text), '') : '',
    f.acceptance[0] ? fact('Приемка', days(f.acceptance[0]), f.acceptance[0].quote) : '',
    f.payment[0] ? fact('Оплата', days(f.payment[0]), f.payment[0].quote) : fact('Оплата', 'не найдена', ''),
    f.warranty[0] ? fact('Гарантийный срок', f.warranty[0].months + ' мес.', f.warranty[0].quote) : '',
    f.security.contract ? fact('Обеспечение контракта', nf(f.security.contract.percent, f.security.contract.percent % 1 ? 1 : 0) + '%', f.security.contract.quote) : '',
    f.security.warranty ? fact('Обеспечение гарантии', nf(f.security.warranty.percent, f.security.warranty.percent % 1 ? 1 : 0) + '%', f.security.warranty.quote) : '',
  ].join('');
  const lvl = f.risk.level;
  el.innerHTML = `
  <div class="grid bento">
    <div class="card">
      <div class="row between wrap" style="gap:10px"><div><span class="chip">${esc(f.kind)}</span><h3 style="margin-top:12px;word-break:break-word">${esc(f.file)}</h3></div>
        <div class="verdict ${lvl === 'высокий' ? 'no' : ''}"><span class="ring"></span>Риск ${esc(lvl)}</div></div>
      ${f.risk.notes.length ? `<ul class="ink2" style="font-size:14px;margin:14px 0 0;padding-left:18px">${f.risk.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : '<p class="ink2" style="font-size:14px">Особых рисков в тексте не найдено.</p>'}
      <div style="margin-top:14px">${terms}</div>
    </div>
    <div class="grid" style="gap:18px;align-content:start">
      ${f.recalc ? `<div class="card"><div class="muted" style="font-size:12px">пересчет с условиями документа</div>
        <div class="row" style="align-items:flex-end;gap:14px;margin-top:6px"><div class="big-num iri-text">${f.recalc.s}%</div><div style="margin-bottom:8px" class="ink2">оптимальное снижение</div></div>
        <div class="stat"><span>Вероятность победы</span><b>${pct(f.recalc.p)}</b></div><div class="stat"><span>Ожидаемая выгода</span><b>${money(f.recalc.e)}</b></div>
        <div class="stat"><span>Деньги заморожены в обеспечении</span><b>${f.recalc.contract_days} дн.</b></div></div>` : ''}
      <div class="card"><h3>Деньги в обеспечении</h3><div class="sub">поставка + приемка + оплата</div>
        <div class="row" style="align-items:flex-end;gap:12px;margin-top:10px"><div class="big-num">${f.calc_hint.contract_days ?? '–'}</div><div class="mont" style="font-weight:700;margin-bottom:6px">дней</div></div>
        <p class="ink2" style="font-size:13px;margin:8px 0 0">${f.calc_hint.parts.map(esc).join(', ')}</p></div>
      <div class="card soft"><h3 style="font-size:15px">Как извлечено</h3><p class="ink2" style="font-size:13px;margin:8px 0 0">Текст (${nf(f.n_chars)} знаков) нормализован и разбит на ${nf(f.n_sentences)} предложений. Факты найдены по шаблонам на русском языке: ключевые слова, числа, единицы и прописи вроде «15 (пятнадцати) рабочих дней».</p></div>
    </div>
  </div>
  <div class="grid g2" style="margin-top:18px;align-items:start">
    <div class="card"><h3>Штрафы и пени</h3><div class="sub">${f.penalties.length ? 'найдено ' + f.penalties.length : 'не найдено'}</div>
      ${f.penalties.map(p => fact(p.rule ? 'Пеня' : 'Штраф', p.rule ? '1/300 ставки ЦБ в день' : p.percents ? p.percents.map(x => nf(x, x % 1 ? 1 : 0) + '%').join(', ') : p.amounts ? p.amounts.map(x => money(x, false)).join(', ') : '–', p.quote)).join('')}</div>
    <div class="card"><h3>Требования к товару и поставщику</h3><div class="sub">что придется соблюсти</div>
      ${f.requirements.map(r => fact(esc(r.label), r.value ? esc(r.value) : '<span class="pt"></span>да', r.quote)).join('')}
      ${f.duties.map(r => fact(esc(r.label), 'да', r.quote)).join('')}</div>
  </div>
  ${f.characteristics.length || f.links.length ? `<div class="grid g2" style="margin-top:18px;align-items:start">
    ${f.characteristics.length ? `<div class="card"><h3>Характеристики товара</h3><div class="sub">из таблиц и текста документа</div><table style="margin-top:10px"><tbody>
      ${f.characteristics.map(c => `<tr><td>${esc(c.name)}</td><td class="num"><b>${esc(c.value)}</b> ${esc(c.unit)}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${f.links.length ? `<div class="card"><h3>Товары и коды ОКПД2</h3><div class="sub">сопоставление со справочником закупок (поиск похожих)</div>
      ${f.links.map(l => fact(esc(l.name), esc(l.okpd2 || '–'), 'похоже на «' + l.match + '», ' + l.group + ', в ' + l.n + ' ' + plural(l.n, 'закупке', 'закупках', 'закупках'))).join('')}</div>` : ''}
  </div>` : ''}`;
}

/* ---------------- блок анализа (общий для закупки и расчета) ---------------- */
function renderAnalysis(el, a, { unit_price = 0 } = {}) {
  if (!a.ok) { el.innerHTML = `<div class="card soft">Для расчета нужна НМЦК.</div>`; return; }
  const st = a.stats, b = a.best;
  el.innerHTML = `
  <div class="grid bento">
    <div class="card">
      <div class="row between wrap" style="gap:12px">
        <div class="verdict ${a.participate ? '' : 'no'}"><span class="ring"></span>${a.participate ? 'Рекомендуем участвовать' : 'Участие не рекомендуется'}</div>
        <span class="muted" style="font-size:12.5px">по ${nf(st.n_ref)} ${plural(st.n_ref, 'похожему аукциону', 'похожим аукционам', 'похожим аукционам')}</span>
      </div>
      ${a.reasons.length ? `<p class="ink2" style="font-size:13.5px;margin:14px 0 0">${a.reasons.map(esc).join('; ')}</p>` : ''}
      <div class="grid g3" style="margin-top:26px;gap:14px">
        <div><div class="muted" style="font-size:12px">оптимальное снижение s*</div><div class="big-num iri-text">${b.s}%</div></div>
        <div><div class="muted" style="font-size:12px">цена заявки</div><div class="mont" style="font-size:24px;font-weight:700;margin-top:10px">${money(b.price)}</div></div>
        <div><div class="muted" style="font-size:12px">вероятность победы</div><div class="mont" style="font-size:24px;font-weight:700;margin-top:10px">${pct(b.p)}</div></div>
      </div>
      <div style="margin-top:30px">
        <div class="row between"><span style="font-weight:600">Проверьте другое снижение</span><span class="chip dark" id="sv">${b.s}%</span></div>
        <input type="range" class="slider" id="sl" min="0" max="${a.curve.length - 1}" value="${b.s}" style="margin-top:14px">
        <div class="grid g4" style="margin-top:18px;gap:10px" id="selv"></div>
      </div>
    </div>
    <div class="grid" style="gap:18px">
      <div class="card"><h3>Вероятность победы P(s)</h3><div class="sub">линия – модель, точки – доля выигранных похожих аукционов</div><div id="cp" style="margin-top:10px"></div></div>
      <div class="card"><h3>Ожидаемая выгода Э(s)</h3><div class="sub">цветная точка – максимум, s*</div><div id="ce" style="margin-top:10px"></div></div>
    </div>
  </div>
  <div class="grid g2" style="margin-top:18px">
    <div class="card">
      <h3>Конкуренция в похожих аукционах</h3><div class="sub">${st.steps.map(esc).join(', ')}</div>
      <div class="stat" style="margin-top:12px"><span>С одним участником</span><b>${pct(st.single_share)}</b></div>
      <div class="stat"><span>Участников в среднем</span><b>${nf(st.avg_apps, 1)}</b></div>
      <div class="stat"><span>Медианное снижение победителя</span><b>${pct(st.median_discount)}</b></div>
      <div class="stat"><span>В 75% случаев снижение не больше</span><b>${pct(st.p75_discount)}</b></div>
      <div style="margin-top:12px">${barsSVG(st.hist.map((v, i) => ({ label: `${i * 5}`, value: v, hi: i * 5 <= b.s && b.s < i * 5 + 5 })), { h: 120, fmt: v => v || '' })}</div>
      <div class="muted" style="font-size:12px;text-align:center">распределение снижения победителей, % от НМЦК</div>
    </div>
    <div class="card">
      <h3>Как посчитано</h3><div class="sub">все формулы и исходные значения</div>
      <div class="formula" style="margin-top:14px">P(s) = 1 / (1 + e<sup>–(${nf(a.b0, 2)} + ${nf(a.b1, 3)}·s)</sup>)</div>
      <div class="formula" style="margin-top:10px">Э(s) = P(s)·(НМЦК·(1 – s) – С – Зк) – Зуч</div>
      <div class="formula" style="margin-top:10px">Зуч = t·w + О·r·T/365 + Зпр = ${money(a.z_uch, false)}</div>
      <div class="stat" style="margin-top:10px"><span>НМЦК</span><b>${money(a.nmck, false)}</b></div>
      <div class="stat"><span>Себестоимость С (${pct(a.settings.cost_ratio)} от НМЦК)</span><b>${money(a.cost, false)}</b></div>
      <div class="stat"><span>Подготовка заявки t·w</span><b>${money(a.z_parts.prep, false)}</b></div>
      <div class="stat"><span>Стоимость денег в обеспечении заявки</span><b>${money(a.z_parts.money, false)}</b></div>
      <div class="stat"><span>Обеспечение контракта</span><b>${money(a.contract_guarantee, false)}${b.s >= 25 ? ' ×1,5' : ''}</b></div>
      <div class="stat"><span>Прибыль при победе на s*</span><b>${money(b.profit_win, false)}</b></div>
    </div>
  </div>`;
  const upd = k => {
    const c = a.curve[k];
    $('#sv', el).textContent = k + '%';
    $('#selv', el).innerHTML = [['цена', money(c.price)], ['P(s)', pct(c.p)], ['прибыль при победе', money(c.profit_win)], ['Э(s)', money(c.e)]]
      .map(([l, v]) => `<div class="kpi" style="padding:12px 14px"><span>${l}</span><b style="font-size:17px">${v}</b></div>`).join('');
    $('#cp', el).innerHTML = curveSVG(a.curve, 'p', { sel: k, best: b, emp: a.empirical, fmt: v => pct(v) });
    $('#ce', el).innerHTML = curveSVG(a.curve, 'e', { sel: k, best: b, zero: true, fmt: v => money(v).replace(' ₽', '') });
  };
  $('#sl', el).oninput = e => upd(+e.target.value);
  upd(b.s);
}

/* ---------------- похожие товары ---------------- */
let simQ = 'блок питания 24В';
async function similar() {
  const s = await api('/api/settings');
  view.innerHTML = `
    <div class="section-head" style="margin-top:12px"><div class="badge" style="margin-bottom:16px"><span>Поиск</span><span><i class="dot"></i>по смыслу и по словам</span></div>
      <h2 style="font-size:36px">Один товар – разные названия и коды</h2><p>Система находит товар в закупках, даже если заказчик назвал его иначе и выбрал другой код ОКПД2.</p></div>
    <div class="search" style="max-width:760px;margin:0 auto">${ICON.search}<input id="sq" value="${esc(simQ)}"><button class="cta" id="sgo">Найти</button></div>
    <div class="row wrap" style="justify-content:center;gap:8px;margin:16px 0 8px">
      ${['блок питания 24В', 'ИБП', 'автомат 16А', 'светильник светодиодный', 'кабель ВВГ', 'аккумулятор 12В'].map(x => `<button class="chip btn ex">${x}</button>`).join('')}
    </div>
    <div class="row" style="justify-content:center;gap:12px;margin:14px 0 30px;font-size:13px">
      <span class="ink2" data-tip="Вес смысловой близости в оценке S">α</span><input type="range" class="slider" id="alpha" min="0" max="1" step="0.1" value="${s.alpha}" style="width:200px"><b id="av">${nf(s.alpha, 1)}</b>
    </div>
    <div id="sres"><div class="skeleton"></div></div>`;
  const run = async () => {
    simQ = $('#sq').value.trim();
    if (!simQ) return;
    const r = await api('/api/similar?' + new URLSearchParams({ q: simQ, alpha: $('#alpha').value }));
    const max = Math.max(...r.items.map(i => i.score), 1e-9);
    $('#sres').innerHTML = !r.items.length ? '<div class="card soft" style="text-align:center">Ничего похожего не нашлось.</div>' : `
      <div class="grid bento">
        <div class="card">
          <div class="row between"><h3>Найдено ${r.items.length} ${plural(r.items.length, 'вариант', 'варианта', 'вариантов')}</h3><span class="muted" style="font-size:12px">S = α·Sсем + (1 – α)·Sлекс</span></div>
          <div class="sub">Запрос с синонимами: ${esc(r.expanded)}</div>
          <table style="margin-top:12px"><thead><tr><th>Название в закупках</th><th>ОКПД2</th><th>Близость</th><th></th></tr></thead><tbody>
          ${r.items.map((i, k) => `<tr><td><b style="font-weight:600">${esc(i.name)}</b><div class="muted" style="font-size:11.5px">${esc(i.group)}, в ${i.n} ${plural(i.n, 'закупке', 'закупках', 'закупках')}${i.price ? ', ~' + money(i.price) + ' за ед.' : ''}</div></td>
            <td class="muted" style="white-space:nowrap">${esc(i.okpd2 || '–')}</td>
            <td style="width:120px" data-tip="смысл ${nf(i.s_sem, 2)}, слова ${nf(i.s_lex, 2)}"><div class="bar"><i class="iri" style="width:${i.score / max * 100}%"></i></div></td>
            <td><button class="chip btn learn" data-k="${k}" ${i.learned ? 'disabled' : ''}>${i.learned ? 'в словаре' : 'то же'}</button></td></tr>`).join('')}
          </tbody></table>
        </div>
        <div class="grid" style="gap:18px;align-content:start">
          <div class="card">
            <div class="muted" style="font-size:12px">один товар встречается под</div>
            <div class="row" style="align-items:flex-end;gap:12px"><div class="big-num iri-text">${r.codes.length}</div><div class="mont" style="font-weight:700;font-size:18px;margin-bottom:6px">${plural(r.codes.length, 'кодом', 'кодами', 'кодами')} ОКПД2</div></div>
            <p class="ink2" style="font-size:13.5px">Поиск только по одному коду пропустил бы остальные закупки.</p>
            ${r.codes.map(c => `<div class="stat"><span style="font-size:13px">${esc(c.name || '')}</span><b>${esc(c.code)}</b></div>`).join('')}
          </div>
          <div class="card soft"><h3 style="font-size:15px">Самообучающийся словарь</h3><p class="ink2" style="font-size:13.5px;margin:8px 0 0">Нажмите «то же» у названия, которое означает этот же товар. Система запомнит пару и в следующий раз поднимет ее выше.</p></div>
        </div>
      </div>`;
    $('#sres').querySelectorAll('.learn').forEach(b => b.onclick = async () => {
      const it = r.items[+b.dataset.k];
      await api('/api/learn', { query: simQ, name: it.name });
      b.textContent = 'в словаре'; b.disabled = true; toast('Добавлено в словарь');
    });
  };
  $('#sgo').onclick = run;
  $('#sq').onkeydown = e => { if (e.key === 'Enter') run(); };
  $('#alpha').oninput = e => { $('#av').textContent = nf(+e.target.value, 1); };
  $('#alpha').onchange = run;
  view.querySelectorAll('.ex').forEach(b => b.onclick = () => { $('#sq').value = b.textContent; run(); });
  await run();
}

/* ---------------- ручной расчет ---------------- */
const cState = { nmck: 1500000, group: '27.90', msp: 1, app_guarantee: '', contract_guarantee: '', cost: '' };
async function calc() {
  const groups = await api('/api/groups');
  view.innerHTML = `
    <div class="section-head" style="margin-top:12px"><div class="badge" style="margin-bottom:16px"><span>Расчет</span><span><i class="dot"></i>для новой закупки</span></div>
      <h2 style="font-size:36px">Расчет цены заявки</h2><p>Введите данные закупки из извещения. Система подберет похожие аукционы и посчитает оптимальное снижение.</p></div>
    <div class="grid" style="grid-template-columns:340px 1fr;gap:18px;align-items:start" id="cgrid">
      <div class="card">
        <div class="field"><label>НМЦК, руб.</label><input class="inp" id="c_nmck" type="number" value="${cState.nmck}"></div>
        <div class="field"><label>Группа товара (ОКПД2)</label><select class="inp" id="c_group">${groups.map(g => `<option value="${g.code}" ${g.code === cState.group ? 'selected' : ''}>${g.code} ${esc(g.name)}</option>`).join('')}</select></div>
        <div class="field"><label>Закупка только для МСП</label><div class="switch" id="c_msp"><button data-v="1" class="${cState.msp ? 'on' : ''}">Да</button><button data-v="0" class="${cState.msp ? '' : 'on'}">Нет</button></div></div>
        <div class="field"><label>Обеспечение заявки, руб.</label><input class="inp" id="c_app_guarantee" type="number" placeholder="обычно 0,5–1% НМЦК" value="${cState.app_guarantee}"></div>
        <div class="field"><label>Обеспечение контракта, руб.</label><input class="inp" id="c_contract_guarantee" type="number" placeholder="обычно 5–10% НМЦК" value="${cState.contract_guarantee}"></div>
        <div class="field"><label>Себестоимость поставки, руб.</label><input class="inp" id="c_cost" type="number" placeholder="пусто – доля из параметров" value="${cState.cost}"><small>Можно взять из прайс-листа поставщика</small></div>
        <button class="cta" id="cgo" style="width:100%;justify-content:center;margin-top:6px">Рассчитать ${ICON.arrow}</button>
      </div>
      <div id="cres"><div class="skeleton"></div></div>
    </div>`;
  if (innerWidth < 960) $('#cgrid').style.gridTemplateColumns = '1fr';
  $('#c_msp').onclick = e => { const b = e.target.closest('button'); if (!b) return; cState.msp = +b.dataset.v; $('#c_msp').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); };
  const go = async () => {
    ['nmck', 'group', 'app_guarantee', 'contract_guarantee', 'cost'].forEach(k => cState[k] = $('#c_' + k).value);
    const a = await api('/api/analyze', cState);
    renderAnalysis($('#cres'), a);
    $('#cres .bento') && ($('#cres .bento').style.gridTemplateColumns = '1fr');
  };
  $('#cgo').onclick = go;
  await go();
}

/* ---------------- параметры ---------------- */
async function settings() {
  const [s, groups] = await Promise.all([api('/api/settings'), api('/api/groups')]);
  const F = (k, label, hint, step = 'any') => `<div class="field"><label>${label}</label><input class="inp" data-k="${k}" type="number" step="${step}" value="${s[k]}"><small>${hint}</small></div>`;
  view.innerHTML = `
    <div class="section-head" style="margin-top:12px"><div class="badge" style="margin-bottom:16px"><span>Компания</span><span><i class="dot"></i>${esc(s.company)}</span></div>
      <h2 style="font-size:36px">Параметры компании</h2><p>Эти значения участвуют в формулах. Пока стоят допущения – в феврале их заменят данные с практики.</p></div>
    <div class="grid g2">
      <div class="card"><h3>Затраты и деньги</h3><div class="sub">для Зуч и себестоимости</div><div style="margin-top:16px">
        ${F('cost_ratio', 'Себестоимость, доля от НМЦК', 'например 0,7 – закупка у поставщика за 70% от НМЦК')}
        ${F('prep_hours', 't – часы на подготовку заявки', 'анализ документации, сбор заявки')}
        ${F('hour_rate', 'w – стоимость часа специалиста, руб.', 'зарплата с налогами / часы')}
        ${F('money_rate', 'r – стоимость денег, годовых', 'например 0,18 – кредит под 18%')}
        ${F('guarantee_days', 'T – дней блокировки обеспечения заявки', 'от подачи заявки до возврата')}
        ${F('contract_days', 'Дней блокировки обеспечения контракта', 'срок исполнения контракта')}
        ${F('other_costs', 'Зпр – прочие затраты на участие, руб.', 'плата площадке, электронная подпись')}
      </div></div>
      <div class="grid" style="gap:18px;align-content:start">
        <div class="card"><h3>Решение и поиск</h3><div style="margin-top:16px">
          ${F('min_p', 'Минимальная вероятность победы', 'ниже этого порога система советует не участвовать')}
          ${F('alpha', 'α – вес смысловой близости в поиске', 'от 0 (только слова) до 1 (только смысл)')}
          <div class="field"><label>Компания – субъект МСП</label><div class="switch" id="s_msp"><button data-v="1" class="${s.is_msp ? 'on' : ''}">Да</button><button data-v="0" class="${s.is_msp ? '' : 'on'}">Нет</button></div></div>
        </div></div>
        <div class="card"><h3>Группы товаров компании</h3><div class="sub">отмеченные группы подсвечиваются и используются в фильтре закупок</div>
          <div class="row wrap" style="gap:8px;margin-top:14px" id="s_groups">${groups.map(g => `<button class="chip btn ${s.groups.includes(g.code) ? 'on' : ''}" data-c="${g.code}">${g.code} ${esc(g.name)}</button>`).join('')}</div></div>
        <button class="cta" id="ssave" style="justify-content:center">Сохранить параметры</button>
      </div>
    </div>`;
  $('#s_groups').onclick = e => { const b = e.target.closest('button'); if (b) b.classList.toggle('on'); };
  $('#s_msp').onclick = e => { const b = e.target.closest('button'); if (!b) return; $('#s_msp').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); };
  $('#ssave').onclick = async () => {
    const body = {};
    view.querySelectorAll('input[data-k]').forEach(i => body[i.dataset.k] = parseFloat(String(i.value).replace(',', '.')));
    body.groups = [...view.querySelectorAll('#s_groups .on')].map(b => b.dataset.c);
    body.is_msp = $('#s_msp .on').dataset.v === '1';
    await api('/api/settings', body);
    toast('Параметры сохранены');
  };
}

router();
