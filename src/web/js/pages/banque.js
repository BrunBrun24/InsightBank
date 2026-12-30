class BankChartsPage extends Page {
  constructor(params) {
    super(params);
    const year = params.annee ? Number(params.annee) : null, now = Number(App.data.today.slice(0, 4));
    this.state = {
      account: params.compte ? Number(params.compte) : 'all',
      mode1: year ? 'months' : 'years', year1: year || now, range1: 999, detail1: 'total',
      type2: 'expense', mode2: year ? 'months' : 'years', year2: year || now, range2: 999, detail2: 'total',
      type3: 'expense', year3: year || 'all', hidden: {}, year4: year || 'all',
    };
  }

  async load() { this.chart = await Api.call('bank_chart'); this.version = (this.version || 0) + 1; }

  /** Clic : masque ou remet une catégorie. Double-clic : n'affiche qu'elle. */
  toggle(name, all) {
    const hidden = { ...this.state.hidden };
    if (this.pending === name) {
      clearTimeout(this.timer); this.pending = null;
      const alone = !hidden[name] && all.every((n) => n === name || hidden[n]);
      this.set({ hidden: alone ? {} : Object.fromEntries(all.filter((n) => n !== name).map((n) => [n, true])) });
      return;
    }
    clearTimeout(this.timer); this.pending = name;
    this.timer = setTimeout(() => {
      this.pending = null;
      if (hidden[name]) delete hidden[name]; else if (all.filter((n) => !hidden[n]).length > 1) hidden[name] = true;
      this.set({ hidden });
    }, 260);
  }

  render() {
    const S = this.state, { accounts } = App.data;
    const account = accounts.find((a) => a.id === S.account);
    const title = Api.report && account ? `${account.name}${this.params.annee ? ' en ' + this.params.annee : ''}` : 'Graphiques';
    const head = h('div.between.bottom', {}, h('div.stack', {}, h('h1', {}, title), h('p.soft', {}, 'Survolez pour lire les montants. Un clic sur un nom le masque, un double-clic n’affiche que lui.')),
      !Api.report && accounts.length > 1 && Ui.select('Compte', [['all', 'Tous les comptes'], ...accounts.map((a) => [a.id, a.name])], S.account, (v) => this.set({ account: v, hidden: {} })));
    if (!this.chart.rows.length) return [Ui.bankTiles('charts'), head, Ui.empty('Aucune opération pour l’instant', 'Les graphiques apparaîtront dès votre premier relevé.', Ui.link(accounts.length ? 'Importer un relevé' : 'Créer un compte', accounts.length ? 'importer' : 'comptes', 'primary'))];

    const currency = this.chart.currency, tree = Charts.bankTree(this.chart, S.account);
    const years = [...tree.years].reverse().map((y) => [y, String(y)]);
    const ranges = [[999, 'Toutes les années'], [10, 'Les 10 dernières années'], [5, 'Les 5 dernières années']];
    const details = [['total', 'Total'], ['categories', 'Catégories'], ['subs', 'Sous-catégories']], modes = [['years', 'Années'], ['months', 'Mois']], types = [['expense', 'Dépenses'], ['income', 'Revenus']];
    const set = (key, more) => (value) => this.set({ [key]: value, ...more });
    const period = (n) => [Ui.segments('Période', modes, S['mode' + n], set('mode' + n)),
      S['mode' + n] === 'months' ? Ui.select('Année', years, S['year' + n], set('year' + n)) : Ui.select('Nombre d’années', ranges, S['range' + n], set('range' + n))];
    const allYears = [['all', 'Toutes les années'], ...years], names = tree[S.type3].map((c) => c.name);
    const signature = (...values) => JSON.stringify([this.version, S.account, ...values]);

    return [Ui.bankTiles('charts'), head,
      Ui.card('Revenus et dépenses', { full: true, sub: 'Ligne : ce que vous mettez de côté. Survolez un point pour voir sa progression', controls: [period(1), Ui.segments('Détail', details, S.detail1, set('detail1'))] },
        Charts.box(430, (el) => Charts.incomeAndExpenses(el, tree, { mode: S.mode1, year: S.year1, range: S.range1, detail: S.detail1 }, currency), signature(S.mode1, S.year1, S.range1, S.detail1), 'Revenus et dépenses')),
      Ui.card('Évolution', { full: true, sub: 'Pointillés : moyenne. Ligne orange : variation d’une année à l’autre', controls: [Ui.segments('Type', types, S.type2, set('type2')), period(2), Ui.segments('Détail', details, S.detail2, set('detail2'))] },
        Charts.box(430, (el) => Charts.evolution(el, tree, { type: S.type2, mode: S.mode2, year: S.year2, range: S.range2, detail: S.detail2 }, currency), signature(S.type2, S.mode2, S.year2, S.range2, S.detail2), 'Évolution')),
      Ui.card('Répartition', { full: true, sub: 'Cliquez sur une part pour zoomer dedans', controls: [Ui.segments('Type', types, S.type3, set('type3', { hidden: {} })), Ui.select('Année', allYears, S.year3, set('year3'))] },
        h('div.row', { style: 'gap: 24px' },
          h('div.stack', { style: 'flex: 1 1 250px' }, h('strong', {}, 'Catégories affichées'),
            h('div.chips', {}, names.map((name) => h('button.chip', { type: 'button', key: name, class: S.hidden[name] ? 'off' : '', 'aria-pressed': S.hidden[name] ? 'false' : null, onclick: () => this.toggle(name, names) }, name))),
            h('p.soft', {}, 'Cliquez pour retirer ou remettre une catégorie. Double-cliquez pour ne garder qu’elle.')),
          h('div', { style: 'flex: 3 1 520px; min-width: 0' }, Charts.box(560, (el) => Charts.sunburst(el, tree, { type: S.type3, year: S.year3, hidden: S.hidden }, currency), signature(S.type3, S.year3, S.hidden), 'Répartition')))),
      Ui.card('Le trajet de votre argent', { full: true, sub: 'De gauche à droite : ce qui entre, puis où cela va', controls: Ui.select('Année', allYears, S.year4, set('year4')) },
        Charts.box(660, (el) => Charts.flow(el, tree, S.year4, currency), signature(S.year4), 'Trajet de votre argent'))];
  }
}
