/* Graphiques interactifs (Highcharts). */
const Charts = (function () {
  'use strict';
  const H = Highcharts, DAY = 864e5;
  const INK = '#1F1B3A', SOFT = '#5D5878', LINE = '#E8E6F4', MAIN = '#4540CC', GREEN = '#1E8A66', DEEP = '#12664A', RED = '#C2412D', ORANGE = '#E08A1E', MINT = '#6CC9A3';
  const PALETTE = [MAIN, GREEN, ORANGE, '#FF8A66', '#8E8AF0', '#D9538A', '#2D8FD5', '#A5752F', MINT, SOFT, '#F5B93A', '#7B5EA7'];
  const MONTHS = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc'];
  const TODO = '#8D89A6';

  const sum = (list) => list.reduce((total, value) => total + value, 0);
  const cents = (value) => Math.round(value * 100) / 100;
  /** Couleur lisible sur le fond sombre des bulles. */
  const light = (color) => ({ [MAIN]: '#A9A6FF', [INK]: '#C9C6E4', [DEEP]: '#7FE0B8', [GREEN]: '#7FE0B8', [SOFT]: '#C9C6E4' }[color] || color);
  const dot = (color) => `<span style="color:${light(color)}">●</span> `;
  const esc = (text) => String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;');

  H.setOptions({
    colors: PALETTE,
    lang: { decimalPoint: ',', thousandsSep: ' ', resetZoom: 'Voir toute la période', resetZoomTitle: 'Annuler le zoom', months: ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'], shortMonths: ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'], weekdays: ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'] },
    chart: { backgroundColor: 'transparent', style: { fontFamily: "'Bricolage Grotesque', 'Segoe UI', sans-serif" }, animation: { duration: 300 }, spacing: [8, 4, 6, 4], resetZoomButton: { position: { align: 'right', x: -4, y: 4 }, theme: { fill: INK, stroke: INK, r: 16, padding: 9, style: { color: '#fff', fontSize: '14px', fontWeight: '600' }, states: { hover: { fill: MAIN, style: { color: '#fff' } } } } } },
    title: { text: null }, credits: { enabled: false }, accessibility: { enabled: false },
    xAxis: { lineColor: LINE, tickColor: LINE, labels: { style: { color: SOFT, fontSize: '14px' } } },
    yAxis: { gridLineColor: LINE, title: { text: null }, labels: { style: { color: SOFT, fontSize: '14px' } } },
    legend: { itemStyle: { color: INK, fontSize: '15px', fontWeight: '600' }, itemHoverStyle: { color: MAIN }, itemHiddenStyle: { color: TODO, textDecoration: 'line-through' }, itemDistance: 22, symbolRadius: 5, itemMarginTop: 4, itemMarginBottom: 4 },
    tooltip: { backgroundColor: INK, borderWidth: 0, borderRadius: 14, padding: 14, shadow: false, style: { color: '#fff', fontSize: '15px' } },
    plotOptions: { series: { animation: { duration: 400 }, marker: { enabled: false, symbol: 'circle' }, states: { inactive: { opacity: 0.35 } } }, column: { borderWidth: 0, borderRadius: 6 }, area: { threshold: null } },
  });

  /** Légende : un clic masque une série, un double-clic n'affiche qu'elle. */
  const legend = { events: { itemClick(event) {
    const series = event.legendItem, chart = series.chart;
    const listed = () => chart.series.filter((s) => s.options.showInLegend !== false);
    const after = () => chart.recompute && chart.recompute();
    if (chart.pending && chart.pendingSeries === series) {
      clearTimeout(chart.pending); chart.pending = null;
      const alone = series.visible && listed().every((s) => s === series || !s.visible);
      listed().forEach((s) => s.setVisible(alone || s === series, false));
      chart.redraw(); after();
    } else {
      clearTimeout(chart.pending); chart.pendingSeries = series;
      chart.pending = setTimeout(() => { chart.pending = null; series.setVisible(!series.visible); after(); }, 260);
    }
    return false;
  } } };

  function draw(element, options) {
    if (element.chart) element.chart.destroy();
    element.chart = H.chart(element, H.merge({ legend }, options));
    return element.chart;
  }

  /** Emplacement d'un graphique. Il n'est redessiné que si `signature` change. */
  const box = (height, paint, signature, label) => h('div.chart', {
    style: `height: ${height}px`, role: 'group', 'aria-label': label, paint: { signature, draw: paint },
    removed: (element) => { if (element.chart) { element.chart.destroy(); element.chart = null; } },
  });

  // ---------------------------------------------------------------- formats
  const axis = (currency) => function () { return Format.round(this.value, currency); };
  const axisPercent = function () { return Format.number(this.value, 1) + ' %'; };
  const fullDate = (x) => Format.capital(H.dateFormat('%A %e %B %Y', x).replace(/ +/g, ' '));

  // ---------------------------------------------------------------- banque

  /** Range les totaux mensuels par type, catégorie et sous-catégorie, pour un compte ou pour tous. */
  function bankTree(chart, account) {
    const tree = { expense: new Map(), income: new Map() };
    const years = new Set();
    for (const [accountId, type, categoryId, subId, year, month, amount] of chart.rows) {
      years.add(year);
      if (account !== 'all' && accountId !== account) continue;
      const category = Categories.all().find((c) => c.id === categoryId);
      const name = category ? category.name : type === 'income' ? 'Revenus à classer' : 'À classer';
      if (!tree[type].has(name)) tree[type].set(name, { name, color: category ? category.color : TODO, subs: new Map() });
      const subs = tree[type].get(name).subs, child = category && category.children.find((s) => s.id === subId);
      const subName = child ? child.name : 'À classer';
      if (!subs.has(subName)) subs.set(subName, { name: subName, years: {} });
      const store = subs.get(subName).years;
      (store[year] = store[year] || Array(12).fill(0))[month - 1] += amount;
    }
    const total = (sub, year) => (year === 'all' ? sum(Object.values(sub.years).map(sum)) : sum(sub.years[year] || []));
    // Dans l'ordre choisi par l'utilisateur, « À classer » en dernier
    const rank = (c) => { const i = Categories.all().findIndex((x) => x.name === c.name); return i < 0 ? 1e6 : i; };
    const list = (type) => [...tree[type].values()].sort((a, b) => rank(a) - rank(b)).map((c) => ({ ...c, subs: [...c.subs.values()] }));
    const first = Math.min(...years), last = Math.max(...years);
    return { expense: list('expense'), income: list('income'), total, years: years.size ? Array.from({ length: last - first + 1 }, (_, i) => first + i) : [] };
  }

  /** Colonnes d'un graphique : des années, ou les douze mois d'une année. */
  function frameOf(tree, options) {
    const yearly = options.mode === 'years';
    const labels = yearly ? tree.years.slice(-options.range) : MONTHS;
    const before = labels[0] - 1;
    return {
      yearly, labels, zero: () => labels.map(() => 0),
      pick: (sub) => labels.map((label, i) => (yearly ? tree.total(sub, label) : (sub.years[options.year] || [])[i] || 0)),
      /** Valeur juste avant la première colonne, pour calculer sa progression ; null si on ne la connaît pas. */
      previous: (sub) => (yearly ? (tree.years.includes(before) ? tree.total(sub, before) : null) : tree.years.includes(options.year - 1) ? (sub.years[options.year - 1] || [])[11] || 0 : null),
      when: (point) => (yearly ? String(labels[point.index]) : `${MONTHS[point.index]} ${options.year}`),
      last: yearly ? 'l’année précédente' : 'le mois précédent',
    };
  }

  const plus = (a, b) => a.map((value, i) => value + b[i]);
  const plusMaybe = (a, b) => (a === null || b === null ? null : a + b);
  /** Variation en %, impossible à dire quand on part de zéro ou d'un montant négatif. */
  const growth = (values, i, previous) => { const from = i ? values[i - 1] : previous; return from === null || from <= 0 ? null : ((values[i] - from) / from) * 100; };

  function seriesOf(tree, type, options, frame) {
    const result = [];
    let all = frame.zero(), before = 0;
    for (const category of tree[type]) {
      let values = frame.zero(), previous = 0, shade = 0;
      for (const sub of category.subs) {
        const data = frame.pick(sub), last = frame.previous(sub);
        values = plus(values, data); previous = plusMaybe(previous, last);
        if (options.detail === 'subs' && data.some(Boolean)) result.push({ name: sub.name, stack: type, color: H.color(category.color).brighten(shade++ * 0.13).get(), data: data.map(cents), custom: { category: category.name, previous: last }, borderWidth: 1, borderColor: '#fff' });
      }
      if (options.detail === 'categories' && values.some(Boolean)) result.push({ name: category.name, stack: type, color: category.color, data: values.map(cents), custom: { previous } });
      all = plus(all, values); before = plusMaybe(before, previous);
    }
    if (options.detail === 'total') result.push({ name: type === 'expense' ? 'Dépenses' : 'Revenus', stack: type, color: type === 'expense' ? MAIN : MINT, data: all.map(cents), custom: { previous: before } });
    return result;
  }

  const columnTip = (point, frame, currency) => {
    const custom = point.series.options.custom;
    return `<b>${frame.when(point)}</b><br/>${dot(point.series.color)}${esc(point.series.name)} : <b>${Format.money(point.y, currency)}</b>${custom && custom.category ? `<br/>Catégorie : ${esc(custom.category)}` : ''}`;
  };

  /** Revenus et dépenses, avec la ligne de ce qui est mis de côté. */
  function incomeAndExpenses(element, tree, options, currency) {
    const frame = frameOf(tree, options);
    const series = [...seriesOf(tree, 'expense', options, frame), ...seriesOf(tree, 'income', options, frame)], count = series.length;
    series.push({ name: 'Mis de côté', type: 'line', color: DEEP, showInLegend: false, data: frame.zero(), lineWidth: 3, zIndex: 5, marker: { enabled: true, radius: 5, lineWidth: 2, lineColor: '#fff' }, zones: [{ value: 0, color: RED }, { color: DEEP }] });
    const chart = draw(element, {
      chart: { type: 'column' }, xAxis: { categories: frame.labels.map(String), crosshair: { color: 'rgba(69,64,204,.07)' } }, yAxis: { labels: { formatter: axis(currency) } },
      plotOptions: { column: { stacking: 'normal', maxPointWidth: 46 } }, series,
      tooltip: { formatter() {
        const point = this.point || this;
        if (point.series.index !== count) return columnTip(point, frame, currency);
        return `<b>${frame.when(point)}</b><br/>${dot(point.y < 0 ? RED : DEEP)}Mis de côté : <b>${Format.money(point.y, currency)}</b>${point.growth === null ? '' : `<br/>Progression : <b>${Format.percent(point.growth)}</b> par rapport à ${frame.last}`}`;
      } },
    });
    chart.recompute = () => {
      const saved = frame.zero();
      let before = 0;
      chart.series.slice(0, count).filter((s) => s.visible).forEach((s) => {
        const sign = s.options.stack === 'income' ? 1 : -1;
        s.points.forEach((p, i) => { saved[i] += sign * p.y; });
        before = plusMaybe(before, s.options.custom.previous === null ? null : sign * s.options.custom.previous);
      });
      chart.series[count].setData(saved.map((value, i) => ({ y: cents(value), growth: value < 0 ? null : growth(saved, i, before) })), true, undefined, false);
    };
    chart.recompute();
  }

  /** Dépenses ou revenus dans le temps, avec la moyenne et la variation annuelle. */
  function evolution(element, tree, options, currency) {
    const frame = frameOf(tree, options);
    const series = seriesOf(tree, options.type, options, frame).map(({ stack, ...s }) => s), count = series.length;
    series.push({ name: 'Moyenne', type: 'line', data: frame.zero(), color: INK, dashStyle: 'Dash', lineWidth: 2, showInLegend: false });
    if (frame.yearly) series.push({ name: 'Variation', type: 'line', yAxis: 1, data: frame.zero(), color: ORANGE, lineWidth: 3, showInLegend: false, marker: { enabled: true, radius: 5, lineWidth: 2, lineColor: '#fff' } });
    const chart = draw(element, {
      chart: { type: 'column' }, xAxis: { categories: frame.labels.map(String) }, plotOptions: { column: { stacking: 'normal', maxPointWidth: 60 } }, series,
      yAxis: [{ labels: { formatter: axis(currency) } }, { visible: frame.yearly, opposite: true, softMin: 0, gridLineWidth: 0, labels: { formatter: axisPercent } }],
      tooltip: { formatter() {
        const point = this.point || this, name = point.series.name;
        if (point.series.index < count) return columnTip(point, frame, currency);
        if (name === 'Moyenne') return `<b>Sur la période</b><br/>${dot(INK)}Moyenne : <b>${Format.money(point.y, currency)}</b>`;
        return `<b>${frame.when(point)}</b><br/>${dot(ORANGE)}Par rapport à l’année précédente : <b>${Format.percent(point.y)}</b>`;
      } },
    });
    chart.recompute = () => {
      const totals = frame.zero();
      let before = 0;
      chart.series.slice(0, count).filter((s) => s.visible).forEach((s) => { s.points.forEach((p, i) => { totals[i] += p.y; }); before = plusMaybe(before, s.options.custom.previous); });
      const average = cents(sum(totals) / totals.length);
      chart.series[count].setData(totals.map(() => average), false, undefined, false);
      if (frame.yearly) chart.series[count + 1].setData(totals.map((_, i) => growth(totals, i, before)), false, undefined, false);
      chart.redraw();
    };
    chart.recompute();
  }

  /** Répartition en anneaux : catégories au centre, sous-catégories autour. */
  function sunburst(element, tree, { type, year, hidden }, currency) {
    const data = [{ id: 'root', parent: '', name: type === 'expense' ? 'Dépenses' : 'Revenus', color: '#F2F1FA' }];
    let total = 0;
    tree[type].filter((c) => !hidden[c.name]).forEach((category) => {
      const subs = category.subs.map((sub) => [sub.name, cents(tree.total(sub, year))]).filter(([, value]) => value > 0);
      if (!subs.length) return;
      data.push({ id: category.name, parent: 'root', name: category.name, color: category.color });
      subs.forEach(([name, value], i) => { total += value; data.push({ id: `${category.name}|${name}`, parent: category.name, name, value, color: H.color(category.color).brighten(0.08 + i * 0.06).get() }); });
    });
    const valueOf = (point) => point.value || (point.node && point.node.val) || total;
    draw(element, {
      chart: { type: 'sunburst' },
      tooltip: { formatter() { const p = this.point || this, v = valueOf(p); return `<b>${esc(p.name)}</b><br/>${Format.money(v, currency)}, soit <b>${Format.percent((v / total) * 100, 1, false)}</b>`; } },
      series: [{
        type: 'sunburst', data, allowTraversingTree: true, cursor: 'pointer', borderRadius: 5, borderWidth: 2, borderColor: '#fff', breadcrumbs: { buttonTheme: { style: { color: MAIN, fontSize: '15px' } } },
        dataLabels: { style: { fontSize: '14px', fontWeight: '600', textOutline: 'none' }, filter: { property: 'innerArcLength', operator: '>', value: 26 }, formatter() { const p = this.point || this; return p.id === 'root' ? `<b>${Format.round(total, currency)}</b>` : esc(p.name); } },
        levels: [{ level: 1, levelSize: { unit: 'percentage', value: 26 }, dataLabels: { filter: { property: 'outerArcLength', operator: '>', value: 64 }, style: { color: INK, fontSize: '22px' }, rotationMode: 'parallel' } }, { level: 2 }, { level: 3 }],
      }],
    });
  }

  /** Trajet de l'argent : revenus, puis catégories, puis sous-catégories. */
  function flow(element, tree, year, currency) {
    const links = [], nodes = [{ id: 'all', name: 'Revenus', color: DEEP }];
    const totals = (type) => tree[type].map((c) => ({ ...c, subs: c.subs.map((s) => [s.name, cents(tree.total(s, year))]).filter(([, v]) => v > 0) })).map((c) => ({ ...c, value: sum(c.subs.map(([, v]) => v)) })).filter((c) => c.value > 0).sort((a, b) => b.value - a.value);
    let income = 0, expense = 0;
    totals('income').forEach((c) => c.subs.forEach(([name, value]) => { income += value; nodes.push({ id: `in|${c.name}|${name}`, name, color: MINT }); links.push({ from: `in|${c.name}|${name}`, to: 'all', weight: value, color: MINT }); }));
    totals('expense').forEach((c) => {
      expense += c.value;
      nodes.push({ id: `out|${c.name}`, name: c.name, color: c.color }); links.push({ from: 'all', to: `out|${c.name}`, weight: cents(c.value), color: c.color });
      c.subs.forEach(([name, value]) => { nodes.push({ id: `out|${c.name}|${name}`, name, color: c.color }); links.push({ from: `out|${c.name}`, to: `out|${c.name}|${name}`, weight: value, color: c.color }); });
    });
    if (income > expense) { nodes.push({ id: 'saved', name: 'Mis de côté', color: ORANGE }); links.push({ from: 'all', to: 'saved', weight: cents(income - expense), color: ORANGE }); }
    if (expense > income) { nodes.push({ id: 'reserve', name: 'Pris sur vos réserves', color: RED }); links.push({ from: 'reserve', to: 'all', weight: cents(expense - income), color: RED }); }
    draw(element, {
      chart: { type: 'sankey', marginRight: 170, marginLeft: 6 },
      tooltip: { formatter() { const p = this.point || this; return p.isNode ? `<b>${esc(p.name)}</b><br/>${Format.money(p.sum, currency)}` : `${esc(p.fromNode.name)} vers ${esc(p.toNode.name)}<br/><b>${Format.money(p.weight, currency)}</b>`; } },
      series: [{ type: 'sankey', data: links, nodes, nodeWidth: 16, nodePadding: 12, borderRadius: 5, linkOpacity: 0.32, dataLabels: { nodeFormatter() { return esc((this.point || this).name); }, align: 'left', x: 20, crop: false, overflow: 'allow', padding: 0, style: { color: INK, fontSize: '14px', fontWeight: '600', textOverflow: 'none', textOutline: 'none', whiteSpace: 'nowrap' } } }],
    });
  }

  // ---------------------------------------------------------------- courbes dans le temps

  const points = (start, values) => { const t0 = Date.parse(start); return values.map((v, i) => [t0 + i * DAY, v]); };

  /** Courbes quotidiennes : zoom à la souris, date et montants au survol. */
  function lines(element, series, format, axisFormat, { onrange, zero = false, extra = {} } = {}) {
    return draw(element, H.merge({
      chart: { zooming: { type: 'x', mouseWheel: { enabled: false } } }, series,
      tooltip: { shared: true, formatter() { return `<b>${fullDate(this.x)}</b><br/>${(this.points || [this.point]).map((p) => `${dot(p.series.color)}${esc(p.series.name)} : <b>${format(p.y)}</b>`).join('<br/>')}`; } },
      xAxis: { type: 'datetime', maxPadding: 0, minPadding: 0, crosshair: { color: INK, dashStyle: 'Dash', width: 1 }, minRange: 7 * DAY, dateTimeLabelFormats: { month: '%b %Y', year: '%Y', week: '%e %b', day: '%e %b' }, events: { afterSetExtremes(e) { if (onrange) onrange(e.min, e.max); } } },
      yAxis: { startOnTick: false, endOnTick: false, labels: { formatter: axisFormat }, plotLines: zero ? [{ value: 0, color: SOFT, width: 1 }] : [] },
    }, extra));
  }

  /** Affiche les derniers mois ou années d'une courbe. */
  function zoom(element, period, today) {
    if (!element || !element.chart) return;
    const end = Date.parse(today), days = { '1m': 30, '3m': 91, '1a': 365, '3a': 1096 }[period];
    if (period === 'tout') element.chart.xAxis[0].setExtremes(null, null);
    else element.chart.xAxis[0].setExtremes(period === 'an' ? Date.parse(`${today.slice(0, 4)}-01-01`) : end - days * DAY, end);
  }

  const money = (currency, sign = false) => (value) => Format.money(value, currency, { sign });
  const colorOf = (i) => PALETTE[i % PALETTE.length];

  /** Nom sans sa forme juridique : « Amazon.com, Inc. » devient « Amazon.com ». */
  const shortName = (name) => name.replace(/,? (Inc\.?|Incorporated|Corporation|Corp\.?|Company|N\.V\.|A\/S|S\.?A\.?|SE|AG|plc|Ltd\.?)$/i, '');

  /** Ordre des titres : le plus lié aux autres d'abord, puis à chaque fois le plus proche du précédent. */
  function similarFirst(values) {
    const left = values.map((row, i) => ({ i, score: sum(row) })).sort((a, b) => b.score - a.score).map(({ i }) => i);
    const order = [left.shift()];
    while (left.length) {
      const row = values[order.at(-1)], next = left.reduce((best, i) => (row[i] > row[best] ? i : best));
      order.push(...left.splice(left.indexOf(next), 1));
    }
    return order;
  }

  const stock = {
    value: (el, s, onrange) => lines(el, [
      { name: 'Valeur totale', type: 'area', data: points(s.start, s.gross), color: GREEN, fillOpacity: 0.16, lineWidth: 3 },
      { name: 'Valeur des titres', data: points(s.start, s.values), color: MAIN, lineWidth: 2 },
      { name: 'Argent versé', data: points(s.start, s.deposits), color: ORANGE, step: 'left', dashStyle: 'ShortDash', lineWidth: 2 }], money(s.currency), axis(s.currency), { onrange }),
    performance(el, s, unit) {
      const percent = unit === 'pct', [own, index] = percent ? [s.gains_pct, s.benchmark_pct] : [s.gains, s.benchmark_gains];
      const series = [{ name: percent ? 'Portefeuille' : 'Gains du portefeuille', type: 'area', data: points(s.start, own), color: GREEN, negativeColor: RED, threshold: 0, fillOpacity: 0.18, lineWidth: 3 }];
      if (index) series.push({ name: percent ? s.benchmark : `Gains avec le ${s.benchmark}`, data: points(s.start, index), color: ORANGE, lineWidth: 2.5 });
      return lines(el, series, percent ? (v) => Format.percent(v) : money(s.currency, true), percent ? axisPercent : axis(s.currency), { zero: true });
    },
    /** Rendements d'une année, mois par mois, ou de toutes les années à la suite. */
    monthly(el, s, year) {
      const tooltip = { formatter() { const p = this.point || this; return `<b>${Format.capital(H.dateFormat('%B %Y', p.day))}</b><br/>Rendement : <b>${Format.percent(p.y)}</b>`; } };
      const common = { legend: { enabled: false }, yAxis: { labels: { formatter: axisPercent }, plotLines: [{ value: 0, color: SOFT, width: 1, zIndex: 4 }] }, tooltip };
      const colors = { name: 'Rendement', color: GREEN, negativeColor: RED };
      const rows = s.monthly.map(([day, value]) => ({ day: Date.parse(day), month: Number(day.slice(5, 7)) - 1, year: day.slice(0, 4), y: value }));
      if (year === 'all') return draw(el, H.merge(common, { chart: { type: 'column', zooming: { type: 'x' } }, xAxis: { type: 'datetime', dateTimeLabelFormats: { month: '%b %Y', year: '%Y' } }, series: [{ ...colors, borderRadius: 3, data: rows.map(({ day, y }) => ({ x: day, day, y })) }] }));
      return draw(el, H.merge(common, {
        chart: { type: 'column' }, yAxis: { minPadding: 0.12, maxPadding: 0.12 }, xAxis: { categories: MONTHS, min: 0, max: 11, labels: { step: 1 } }, plotOptions: { column: { maxPointWidth: 46 } },
        series: [{ ...colors, data: rows.filter((r) => r.year === year).map(({ day, month, y }) => ({ x: month, day, y })), dataLabels: { enabled: true, crop: false, overflow: 'allow', style: { color: INK, fontSize: '13px', fontWeight: '600', textOutline: 'none' }, formatter() { const p = this.point || this; return Format.number(p.y, 1); } } }],
      }));
    },
    split(el, s, form) {
      const data = s.tickers.map((t, i) => ({ name: t.name, amount: t.value, color: colorOf(i) })).filter((t) => t.amount > 0), total = sum(data.map((t) => t.amount));
      return parts(el, data, total, s.currency, form);
    },
    dividends: (el, s) => lines(el, [{ name: 'Dividendes cumulés', type: 'area', step: 'left', data: points(s.start, s.dividends), color: ORANGE, fillColor: 'rgba(255,215,110,.45)', lineWidth: 3 }], money(s.currency), axis(s.currency), { extra: { legend: { enabled: false } } }),
    /** Hauteur de ligne adaptée au nombre de titres, plus la place des noms en bas. */
    correlationHeight(s) {
      const rows = s.correlation.names.length - 1;
      return Math.max(300, rows * (rows <= 7 ? 48 : rows <= 25 ? 34 : 24) + 130);
    },

    /** Chaque paire de titres n'apparaît qu'une fois, et les titres qui se ressemblent sont côte à côte. */
    correlation(el, s) {
      const { names, values } = s.correlation, order = similarFirst(values), n = order.length;
      const short = (i) => { const name = shortName(names[i]); return esc(name.length > 24 ? name.slice(0, 23).trim() + '…' : name); };
      const data = [];
      for (let y = 1; y < n; y += 1) for (let x = 0; x < y; x += 1) {
        const value = values[order[y]][order[x]], strong = Math.abs(value) > 0.55 && value > 0;
        data.push({ x, y: y - 1, value, color: H.color('#F2F1FA').tweenTo(H.color(value >= 0 ? MAIN : ORANGE), Math.min(1, Math.abs(value))), dataLabels: { color: strong ? '#fff' : INK } });
      }
      const labels = { step: 1, style: { color: INK, fontSize: n > 26 ? '12px' : '14px', textOverflow: 'none', whiteSpace: 'nowrap' } };
      return draw(el, {
        chart: { type: 'heatmap' }, legend: { enabled: false },
        xAxis: { categories: order.slice(0, -1).map(short), lineWidth: 0, tickLength: 0, labels: { ...labels, rotation: n > 6 ? -45 : 0 } },
        yAxis: { categories: order.slice(1).map(short), title: null, reversed: true, gridLineWidth: 0, labels },
        tooltip: { formatter() { const p = this.point || this, value = p.value; return `<b>${esc(names[order[p.x]])}</b><br/><b>${esc(names[order[p.y + 1]])}</b><br/>${value >= 0.7 ? 'Très liés' : value >= 0.4 ? 'Assez liés' : value > -0.2 ? 'Peu ou pas liés' : 'En sens inverse'} : <b>${Format.number(value)}</b>`; } },
        series: [{
          data, borderWidth: 2, borderColor: '#fff', borderRadius: 5, marker: { enabled: true, symbol: 'rect', states: { hover: { enabled: true } } },
          dataLabels: {
            enabled: true, padding: 0, allowOverlap: true, style: { fontSize: n > 14 ? '13px' : '15px', fontWeight: '600', textOutline: 'none' },
            // Dans une case trop petite, la couleur suffit : le chiffre est dans la bulle
            formatter() { const { chart } = this.series, rows = n - 1; return chart.plotWidth / rows < 34 || chart.plotHeight / rows < 18 ? '' : Format.number((this.point || this).value); },
          },
        }],
      });
    },

    /** Une courbe par titre ; elle s'arrête quand il est entièrement vendu. */
    titles(el, s, measure, positions) {
      const value = {
        value: (t, i) => t.values[i], invested: (t, i) => t.investments[i], gain: (t, i) => t.values[i] - t.investments[i],
        gain_pct: (t, i) => ((t.values[i] - t.investments[i]) / t.investments[i]) * 100,
      }[measure];
      const series = s.tickers.map((t, k) => ({ t, k })).filter(({ t }) => positions === 'all' || (positions === 'open') === t.open).map(({ t, k }) => ({
        name: t.name, color: colorOf(k), lineWidth: 2.5, step: measure === 'invested' ? 'left' : undefined,
        data: points(s.start, t.investments.map((invested, i) => (invested > 0 ? cents(value(t, i)) : null))).filter((p, i, all) => p[1] !== null || (all[i - 1] && all[i - 1][1] !== null)),
      }));
      const percent = measure === 'gain_pct', gain = measure.startsWith('gain');
      return lines(el, series, percent ? (v) => Format.percent(v) : money(s.currency, gain), percent ? axisPercent : axis(s.currency), { zero: gain });
    },
    dividendsByTitle: (el, s, positions) => lines(el, s.tickers.map((t, k) => ({ t, k })).filter(({ t }) => t.dividends.at(-1) > 0 && (positions === 'all' || (positions === 'open') === t.open)).map(({ t, k }) => ({ name: t.name, step: 'left', color: colorOf(k), lineWidth: 3, data: points(s.start, t.dividends) })), money(s.currency), axis(s.currency)),

    /** Le chemin d'un titre depuis un achat, face à l'indice. */
    compare(el, s, ticker, from) {
      const title = s.tickers.find((t) => t.ticker === ticker), index = (date) => Math.round((Date.parse(date) - Date.parse(s.start)) / DAY), begin = index(from);
      let end = title.prices.length - 1;
      if (!title.open) while (end > begin && title.investments[end] <= 0) end -= 1;
      const change = (prices) => points(from, prices.slice(begin, end + 1).map((p) => cents((p / prices[begin] - 1) * 100)));
      const own = change(title.prices), marks = (type) => s.trades.filter((t) => t.ticker === ticker && t.type === type && index(t.date) >= begin).map((t) => ({ x: Date.parse(t.date), y: own[Math.min(index(t.date) - begin, own.length - 1)][1], amount: t.amount }));
      const mark = (name, type, color, symbol) => ({ name, type: 'scatter', showInLegend: false, data: marks(type), color, zIndex: 6, marker: { enabled: true, symbol, radius: 8, lineColor: '#fff', lineWidth: 2 } });
      const series = [{ name: title.name, data: own, color: MAIN, lineWidth: 3 }];
      if (s.benchmark_prices) series.push({ name: s.benchmark, data: change(s.benchmark_prices), color: ORANGE, lineWidth: 2 });
      return lines(el, [...series, mark('Achat', 'buy', GREEN, 'triangle'), mark('Vente', 'sell', RED, 'triangle-down')], (v) => Format.percent(v), axisPercent, {
        zero: true, extra: { tooltip: { formatter() { return `<b>${fullDate(this.x)}</b><br/>${(this.points || [this.point]).map((p) => `${dot(p.series.color)}${esc(p.series.name)} : <b>${p.series.type === 'scatter' ? Format.money((p.point || p).amount, s.currency) : Format.percent(p.y)}</b>`).join('<br/>')}`; } } },
      });
    },
  };

  /** Parts d'un tout, en anneau ou en blocs. */
  function parts(element, data, total, currency, form) {
    const tooltip = { formatter() { const p = this.point || this; return `<b>${esc(p.name)}</b><br/>${Format.money(p.amount, currency)}, soit <b>${Format.percent((p.amount / total) * 100, 1, false)}</b>`; } };
    if (form === 'blocks') return draw(element, { chart: { type: 'treemap' }, tooltip, series: [{ type: 'treemap', layoutAlgorithm: 'squarified', borderColor: '#fff', borderWidth: 4, borderRadius: 14, dataLabels: { style: { fontSize: '15px', textOutline: 'none' } }, data: data.map((d) => ({ ...d, name: esc(d.name), value: d.amount })) }] });
    return draw(element, { chart: { type: 'pie' }, tooltip, plotOptions: { pie: { innerSize: '58%', borderRadius: 8, borderWidth: 3, borderColor: '#fff', allowPointSelect: true, cursor: 'pointer', dataLabels: { style: { color: INK, fontSize: '14px', fontWeight: '600', textOutline: 'none' }, formatter() { const p = this.point || this; return `${esc(p.name)}<br/>${Format.percent(p.percentage, 1, false)}`; } } } }, series: [{ data: data.map((d) => ({ ...d, y: d.amount })) }] });
  }

  const wealth = {
    total: (el, w, onrange) => lines(el, [{ name: 'Patrimoine', type: 'area', data: points(w.start, w.total), color: MAIN, fillOpacity: 0.14, lineWidth: 3 }], money(w.currency), axis(w.currency), { onrange, extra: { legend: { enabled: false } } }),
    accounts: (el, w) => lines(el, w.accounts.map((a, i) => ({ name: a.name, data: points(w.start, a.values).filter((p) => p[1] !== null), color: colorOf(i), lineWidth: 2.5 })), money(w.currency), axis(w.currency)),
    years: (el, w, unit) => draw(el, {
      chart: { type: 'column' }, legend: { enabled: false }, xAxis: { categories: w.years.map((y) => y.year) }, yAxis: { labels: { formatter: unit === 'pct' ? axisPercent : axis(w.currency) } }, plotOptions: { column: { maxPointWidth: 64, borderRadius: 12 } },
      tooltip: { formatter() { const y = w.years[(this.point || this).index]; return `<b>${y.year}</b><br/>${Format.money(y.gain, w.currency, { sign: true })}${y.pct === null ? '' : `<br/>${Format.percent(y.pct)}`}`; } },
      series: [{ data: w.years.map((y) => ({ y: unit === 'pct' ? y.pct : y.gain, color: y.gain >= 0 ? '#FFD76E' : '#FF8A66' })) }],
    }),
    split: (el, w) => { const data = w.accounts.map((a, i) => ({ name: a.name, amount: a.amount, color: colorOf(i) })).filter((a) => a.amount > 0); return parts(el, data, sum(data.map((a) => a.amount)), w.currency, 'ring'); },
  };

  /** Petite courbe pour l'accueil : la dernière année en bourse, ou le patrimoine depuis janvier. */
  const spark = (el, s, name, color, fill) => {
    const all = points(s.start, s.gross || s.total), january = Date.parse(App.data.today.slice(0, 4) + '-01-01');
    const data = s.gross ? all.slice(-365) : all.filter(([day]) => day >= january - DAY);
    return lines(el, [{ name, type: 'area', data, color, fillColor: fill, fillOpacity: 0.15, lineWidth: 3 }], money(s.currency), axis(s.currency), { extra: { chart: { spacing: [4, 0, 0, 0], zooming: { type: null } }, legend: { enabled: false }, xAxis: { visible: false }, yAxis: { visible: false } } });
  };

  /** Variation d'une série entre deux dates, en toutes lettres. */
  function delta(data, start, min, max) {
    const t0 = Date.parse(start), clamp = (t) => Math.max(0, Math.min(data.length - 1, Math.round((t - t0) / DAY)));
    const i = min ? clamp(min) : 0, j = max ? clamp(max) : data.length - 1, day = (n) => new Date(t0 + n * DAY).toISOString().slice(0, 10);
    return { value: data[j] - data[i], text: `du ${Format.short(day(i))} au ${Format.short(day(j))}` };
  }

  return { INK, DEEP, box, bankTree, incomeAndExpenses, evolution, sunburst, flow, stock, wealth, spark, zoom, delta };
}());
