/** Pages de graphiques de la bourse : choix du placement et des périodes. */
class StockPage extends Page {
  constructor(params) { super(params); this.portfolio = params.placement ? Number(params.placement) : null; this.elements = {}; }

  async load() {
    // Avec un seul placement, on l'affiche dans sa devise plutôt que « tous »
    if (!this.portfolio && App.data.portfolios.length === 1) this.portfolio = App.data.portfolios[0].id;
    this.stock = await Api.call('stock_chart', this.portfolio);
    this.version = (this.version || 0) + 1;
  }

  periods(name, elementName) {
    const options = [['1m', '1 mois'], ['3m', '3 mois'], ['an', 'YTD'], ['1a', '1 an'], ['3a', '3 ans'], ['tout', 'Tout']];
    return Ui.segments('Période', options, this.state[name], (period) => { this.set({ [name]: period }); Charts.zoom(this.elements[elementName], period, App.data.today); });
  }

  /** Graphique qu'on pourra zoomer plus tard, et qui garde la période choisie quand il est redessiné. */
  chart(name, height, paint, values, label, period) {
    return Charts.box(height, (el) => { this.elements[name] = el; paint(el); if (period && this.state[period] !== 'tout') Charts.zoom(el, this.state[period], App.data.today); }, JSON.stringify([this.version, this.portfolio, ...values]), label);
  }

  head(title) {
    const { portfolios } = App.data;
    return h('div.between.bottom', {}, h('div.stack', {}, h('h1', {}, title), h('p.soft', {}, 'Survolez une courbe pour lire la date et le montant. Glissez la souris sur une période pour zoomer.')),
      !Api.report && h('div.line', {}, portfolios.length > 1 && Ui.select('Placement', [['', 'Tous les placements'], ...portfolios.map((p) => [p.id, p.name])], this.portfolio || '', (id) => App.busy(async () => { this.portfolio = id || null; await this.load(); App.draw(); })), Ui.button(App.refreshing ? 'Mise à jour…' : 'Mettre à jour les cours', () => App.refreshPrices(true), '', { disabled: App.refreshing })));
  }

  nothing(tile) {
    const { portfolios } = App.data;
    return [Ui.stockTiles(tile), this.head('Bourse'), Ui.empty('Aucun titre pour l’instant', 'Vos graphiques apparaîtront dès votre premier achat.', portfolios.length ? [Ui.link('Importer des transactions', 'bourse-importer', 'primary'), Ui.link('Ajouter une opération', 'bourse-ajouter')] : Ui.link('Créer un placement', 'comptes', 'primary'))];
  }

  warnings() {
    const s = this.stock;
    return [s.missing.length > 0 && h('div.banner', { key: 'missing' }, `Cours introuvables pour ${s.missing.join(', ')} : ${s.missing.length > 1 ? 'ils sont comptés' : 'ce titre est compté'} à votre dernier prix d’achat.`),
      s.summary.cash < -1 && h('div.banner', { key: 'cash' }, h('span', { style: 'flex: 1 1 400px' }, `Il manque des dépôts : vos achats dépassent de ${Format.money(-s.summary.cash, s.currency)} l’argent versé.`), !Api.report && Ui.link('Ajouter un dépôt', 'bourse-ajouter', 'white'))];
  }
}

class StockChartsPage extends StockPage {
  constructor(params) { super(params); this.state = { period1: 'tout', unit: 'pct', period2: 'tout', form: 'ring', span: null, year: null }; }

  render() {
    const s = this.stock, S = this.state;
    if (!s) return this.nothing('charts');
    const { summary, risk, currency } = s, change = Charts.delta(s.gross, s.start, ...(S.span || []));
    const figure = (kind, label, value, note) => h('div.card', { class: kind, style: 'flex: 1 1 260px; gap: 2px' }, h('span', { style: 'font-size: 18px; font-weight: 600' }, label), h('span.big', {}, value), h('span', {}, note));
    const line = (question, value, name) => h('div.item', { style: 'flex-wrap: nowrap' }, h('span', {}, h('strong', {}, question), h('br'), h('span.soft.small', {}, name)), h('strong.nowrap', { style: 'font-size: 22px' }, value));
    const held = s.tickers.filter((t) => t.open).sort((a, b) => b.value - a.value), up = summary.gain >= 0;
    const years = [...new Set(s.monthly.map(([day]) => day.slice(0, 4)))].reverse(), year = S.year || years[0];
    const many = s.correlation.names.length > 8; // au-delà, le tableau des corrélations a besoin de toute la largeur
    const verb = up ? 'gagné' : 'perdu';
    return [Ui.stockTiles('charts'), this.head(`Vos placements ont ${verb} ${Format.percent(Math.abs(summary.gain_pct), 1, false)} depuis le début.`), this.warnings(),
      h('div.row', {}, figure('mint', 'Valeur du portefeuille', Format.money(summary.value, currency), `${Format.money(summary.invested, currency)} investis${summary.cash >= 1 ? `, ${Format.money(summary.cash, currency)} disponibles` : ''}`),
        figure('mint', up ? 'Plus-value' : 'Moins-value', h('span', { class: Format.sign(summary.gain) }, Format.money(summary.gain, currency, { sign: true })), summary.benchmark_gain === null ? 'ventes comprises, hors dividendes' : `contre ${Format.money(summary.benchmark_gain, currency, { sign: true })} avec le ${s.benchmark}`),
        figure('yellow', 'Dividendes reçus', Format.money(summary.dividends, currency), `dont ${Format.money(summary.dividends_year, currency)} en ${App.data.today.slice(0, 4)}`)),
      Ui.card('Évolution du portefeuille', { full: true, sub: [h('strong', { class: Format.sign(change.value) }, Format.money(change.value, currency, { sign: true })), ` versements compris, ${change.text}`], controls: this.periods('period1', 'value') },
        this.chart('value', 400, (el) => Charts.stock.value(el, s, (min, max) => this.set({ span: [min, max] })), [], 'Évolution du portefeuille', 'period1')),
      Ui.card(s.benchmark_pct ? 'Face à l’indice' : 'Performance', { full: true, sub: s.benchmark_pct ? `Les mêmes sommes placées sur le ${s.benchmark}, aux mêmes dates` : 'Mettez à jour les cours pour la comparer à un indice', controls: [Ui.segments('Unité', [['pct', 'En %'], ['money', `En ${Format.symbol(currency)}`]], S.unit, (unit) => this.set({ unit })), this.periods('period2', 'performance')] },
        this.chart('performance', 380, (el) => Charts.stock.performance(el, s, S.unit), [S.unit], 'Performance', 'period2')),
      h('div.row', {}, Ui.card('Rendement de chaque mois', { full: true, flex: '1 1 460px', controls: years.length > 1 && Ui.select('Année', [...years.map((y) => [y, y]), ['all', 'Toutes les années']], year, (value) => this.set({ year: value })) }, this.chart('monthly', 340, (el) => Charts.stock.monthly(el, s, year), [year], 'Rendement de chaque mois')),
        held.length > 0 && Ui.card('Répartition', { full: true, flex: '1 1 460px', controls: Ui.segments('Forme', [['ring', 'Anneau'], ['blocks', 'Blocs']], S.form, (form) => this.set({ form })) }, this.chart('split', 340, (el) => Charts.stock.split(el, s, S.form), [S.form], 'Répartition'))),
      summary.dividends > 0 && Ui.card('Dividendes reçus', { full: true, sub: 'Montant cumulé depuis le premier achat' }, this.chart('dividends', 300, (el) => Charts.stock.dividends(el, s), [], 'Dividendes reçus')),
      h('div.row', {}, s.correlation.names.length > 1 && Ui.card('Vos titres bougent-ils ensemble ?', { full: true, flex: many ? '1 1 100%' : '3 1 540px', sub: 'Plus la case est foncée, plus les deux titres montent et baissent en même temps. Orange : ils vont en sens inverse' }, this.chart('correlation', Charts.stock.correlationHeight(s), (el) => Charts.stock.correlation(el, s), [], 'Corrélation')),
        Ui.card('Le risque, en clair', { flex: many ? '1 1 100%' : '2 1 380px' }, h('div.list', { class: many ? 'columns' : '' }, line('Est-ce que ça bouge beaucoup ?', Format.percent(risk.volatility, 1, false), 'Volatilité sur un an'), line('Le risque est-il payé ?', Format.number(risk.sharpe), 'Ratio de Sharpe'), line('Et en ne comptant que les baisses ?', Format.number(risk.sortino), 'Ratio de Sortino'), s.correlation.names.length > 1 && line('Sont-ils liés entre eux ?', Format.number(risk.correlation), 'Corrélation moyenne pondérée')))),
      held.length > 0 && Ui.card('Vos titres', {}, h('div.scroll', {}, h('table', { style: 'min-width: 620px' }, h('thead', {}, h('tr', {}, ['Titre', 'Quantité', 'Investi', 'Valeur', 'Gain', 'Perf.'].map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', {}, held.map((t) => { const gain = t.value - t.invested; return h('tr', { key: t.ticker }, h('td', {}, h('strong', {}, t.name)), h('td', {}, Format.number(t.shares, 4)), h('td', {}, Format.money(t.invested, currency)), h('td', {}, h('strong', {}, Format.money(t.value, currency))), h('td', { class: Format.sign(gain) }, Format.money(gain, currency, { sign: true })), h('td', { class: Format.sign(gain) }, Format.percent((gain / t.invested) * 100))); })))))];
  }
}

class TitlesPage extends StockPage {
  constructor(params) { super(params); this.state = { measure: 'value', positions1: 'open', period1: 'tout', unit: 'gain_pct', positions2: 'open', positions3: 'open', period2: 'tout', ticker: null, trade: null }; }

  render() {
    const s = this.stock, S = this.state;
    if (!s) return this.nothing('titles');
    const positions = [['open', 'Positions ouvertes'], ['sold', 'Positions vendues'], ['all', 'Toutes les positions']], symbol = Format.symbol(s.currency);
    const bought = s.tickers.filter((t) => s.trades.some((x) => x.ticker === t.ticker && x.type === 'buy'));
    const ticker = bought.some((t) => t.ticker === S.ticker) ? S.ticker : (bought.find((t) => t.open) || bought[0]).ticker;
    const buys = [...new Set(s.trades.filter((t) => t.ticker === ticker && t.type === 'buy').map((t) => t.date))], trade = buys.includes(S.trade) ? S.trade : buys[0];
    const none = (which) => !s.tickers.some((t) => which === 'all' || (which === 'open') === t.open);
    const chart = (n, name, measure, label) => (none(S['positions' + n]) ? h('p.soft', { key: 'none' }, 'Aucun titre dans cette liste.') : this.chart(name, 400, (el) => Charts.stock.titles(el, s, measure, S['positions' + n]), [measure, S['positions' + n]], label, 'period' + n));
    return [Ui.stockTiles('titles'), this.head('Titre par titre'), this.warnings(),
      Ui.card('Valeur de chaque titre', { full: true, sub: 'Double-cliquez sur un titre pour n’afficher que lui', controls: [Ui.segments('Montant', [['value', 'Valeur'], ['invested', 'Investi']], S.measure, (measure) => this.set({ measure })), Ui.select('Positions', positions, S.positions1, (positions1) => this.set({ positions1 })), this.periods('period1', 'titles')] }, chart(1, 'titles', S.measure, 'Valeur de chaque titre')),
      Ui.card('Plus-value de chaque titre', { full: true, controls: [Ui.segments('Unité', [['gain_pct', 'En %'], ['gain', `En ${symbol}`]], S.unit, (unit) => this.set({ unit })), Ui.select('Positions', positions, S.positions2, (positions2) => this.set({ positions2 })), this.periods('period2', 'gains')] }, chart(2, 'gains', S.unit, 'Plus-value de chaque titre')),
      Ui.card('Un achat face à l’indice', { full: true, sub: `Qu’aurait donné la même somme placée sur le ${s.benchmark} ?`, controls: [Ui.select('Titre', bought.map((t) => [t.ticker, t.name]), ticker, (v) => this.set({ ticker: v, trade: null })), Ui.select('Achat', buys.map((d) => [d, 'Achat du ' + Format.short(d)]), trade, (v) => this.set({ ticker, trade: v }))] },
        this.chart('compare', 400, (el) => Charts.stock.compare(el, s, ticker, trade), [ticker, trade], 'Un achat face à l’indice')),
      s.summary.dividends > 0 && Ui.card('Dividendes par titre', { full: true, controls: Ui.select('Positions', positions, S.positions3, (positions3) => this.set({ positions3 })) },
        s.tickers.some((t) => t.dividends.at(-1) > 0 && (S.positions3 === 'all' || (S.positions3 === 'open') === t.open)) ? this.chart('titleDividends', 320, (el) => Charts.stock.dividendsByTitle(el, s, S.positions3), [S.positions3], 'Dividendes par titre') : h('p.soft', { key: 'none' }, 'Aucun dividende dans cette liste.'))];
  }
}
