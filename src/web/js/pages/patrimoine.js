class WealthPage extends Page {
  constructor(params) { super(params); this.state = { period1: 'tout', period2: 'tout', unit: 'pct', span: null }; this.elements = {}; }

  async load() { this.wealth = await Api.call('wealth_chart'); this.version = (this.version || 0) + 1; }

  periods(name) {
    const options = [['1m', '1 mois'], ['3m', '3 mois'], ['an', App.data.today.slice(0, 4)], ['1a', '1 an'], ['3a', '3 ans'], ['tout', 'Tout']];
    return Ui.segments('Période', options, this.state[name], (period) => { this.set({ [name]: period }); Charts.zoom(this.elements[name], period, App.data.today); });
  }

  render() {
    const w = this.wealth, S = this.state;
    if (!w) return [h('h1', {}, 'Patrimoine'), Ui.empty('Rien à afficher pour l’instant', 'Votre patrimoine réunit vos comptes et vos placements.', Ui.link('Créer un compte', 'comptes', 'primary'))];
    const total = w.total.at(-1), since = w.since_january, change = Charts.delta(w.total, w.start, ...(S.span || []));
    const chart = (height, paint, values, label, period) => Charts.box(height, (el) => { if (period) this.elements[period] = el; paint(el); if (period && S[period] !== 'tout') Charts.zoom(el, S[period], App.data.today); }, JSON.stringify([this.version, ...values]), label);
    return [h('div.between.bottom', {}, h('div.stack', {}, h('h1', { style: 'max-width: 860px' }, `Vous possédez ${Format.round(total, w.currency)}, soit ${Format.round(Math.abs(since), w.currency)} de ${since >= 0 ? 'plus' : 'moins'} qu’en janvier.`), h('p.soft', {}, 'Survolez une courbe pour lire la date et le montant. Glissez la souris sur une période pour zoomer.')),
      !Api.report && Ui.select('Devise', Format.currencies(), w.currency, (currency) => App.change('settings_save', [{ currency }]))),
    Ui.card('Patrimoine total', { full: true, sub: [h('strong', { class: Format.sign(change.value) }, Format.money(change.value, w.currency, { sign: true })), ` ${change.text}`], controls: this.periods('period1') }, chart(420, (el) => Charts.wealth.total(el, w, (min, max) => this.set({ span: [min, max] })), [], 'Patrimoine total', 'period1')),
    h('div.row', {}, Ui.card('Gagné chaque année', { full: true, flex: '1 1 460px', controls: Ui.segments('Unité', [['pct', 'En %'], ['money', `En ${Format.symbol(w.currency)}`]], S.unit, (unit) => this.set({ unit })) }, chart(360, (el) => Charts.wealth.years(el, w, S.unit), [S.unit], 'Gagné chaque année')),
      Ui.card('Où se trouve votre argent', { full: true, flex: '1 1 460px' }, chart(372, (el) => Charts.wealth.split(el, w), [], 'Où se trouve votre argent'))),
    Ui.card('Compte par compte', { full: true, sub: 'Double-cliquez sur un compte pour n’afficher que lui', controls: this.periods('period2') }, chart(400, (el) => Charts.wealth.accounts(el, w), [], 'Compte par compte', 'period2'))];
  }
}
