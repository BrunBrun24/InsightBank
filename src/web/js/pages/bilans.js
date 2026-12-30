/** Bilans à télécharger. L'application n'en garde pas de copie : elle retient seulement où sont les derniers. */
class ReportsPage extends Page {
  constructor(params) { super(params); this.state = { kind: 'bank', account: (App.data.accounts[0] || {}).id, portfolio: null, busy: null }; }

  async load() { [this.chart, this.downloads] = await Promise.all([Api.call('bank_chart'), Api.call('downloads')]); }

  async download(year, format) {
    const S = this.state, item = { bank: S.account, stock: S.portfolio, wealth: null }[S.kind];
    this.set({ busy: `${year}${format}` });
    const { ok, result } = await App.change('report', [S.kind, item, year, format], { reload: false });
    if (ok && result) { App.say(`« ${result} » est téléchargé.`); this.downloads = await Api.call('downloads'); }
    this.set({ busy: null });
  }

  /** Carte d'un bilan, avec ses deux formats. */
  report(title, note, year, kind, { big = false } = {}) {
    const busy = this.state.busy;
    const button = (format, text, label) => Ui.button(busy === `${year}${format}` ? 'En cours…' : text, () => this.download(year, format), 'white', { disabled: !!busy, 'aria-label': `Télécharger ${title} ${label}` });
    const buttons = h('div.line', { style: big ? null : 'margin-top: auto; padding-top: 14px' }, button('html', 'Page web', 'en page web'), button('xlsx', 'Excel', 'en Excel'));
    const text = h('div', {}, h('h2', { style: 'font-size: 30px' }, title), h('span', {}, note));
    return h('section.card', { key: title, class: kind, style: big ? null : 'flex: 1 1 260px; gap: 4px' }, big ? h('div.between', {}, text, buttons) : [text, buttons]);
  }

  bank() {
    const years = [...new Set(this.chart.rows.filter((r) => r[0] === this.state.account).map((r) => r[4]))].sort((a, b) => b - a), now = Number(App.data.today.slice(0, 4));
    if (!years.length) return Ui.empty('Aucune opération sur ce compte', null, Ui.link('Importer un relevé', 'importer', 'primary'));
    const kinds = ['mint', 'yellow', 'tint'];
    return [years.length > 1 && this.report('Toutes les années', `De ${years.at(-1)} à ${years[0]}, pour les comparer entre elles`, null, 'main', { big: true }),
      h('h2', { key: 'years' }, 'Année par année'),
      h('div.row', { key: 'list' }, years.map((y, i) => this.report(String(y), y === now ? 'Depuis le 1er janvier' : 'Année complète', y, kinds[i % 3])))];
  }

  render() {
    const S = this.state, { accounts, portfolios } = App.data, placement = portfolios.find((p) => p.id === S.portfolio);
    let content;
    if (S.kind === 'bank') content = this.bank();
    else if (S.kind === 'stock') content = portfolios.length ? this.report(placement ? placement.name : 'Tous les placements', 'Performance, titres, transactions et corrélations', null, 'mint', { big: true }) : Ui.empty('Aucun placement', null, Ui.link('Créer un placement', 'comptes', 'primary'));
    else content = this.report('Patrimoine', 'Tous vos comptes et placements réunis', null, 'yellow', { big: true });

    return [h('div.stack', {}, h('h1', {}, 'Téléchargez vos bilans.'), h('p.soft', {}, 'Choisissez un format, puis l’endroit où l’enregistrer. La page web est interactive et s’ouvre sans Internet.')),
      h('div.between', {}, Ui.segments('Type de bilan', [['bank', 'Banque'], ['stock', 'Bourse'], ['wealth', 'Patrimoine']], S.kind, (kind) => this.set({ kind })),
        S.kind === 'bank' && accounts.length > 1 && Ui.select('Compte', accounts.map((a) => [a.id, a.name]), S.account, (account) => this.set({ account })),
        S.kind === 'stock' && portfolios.length > 1 && Ui.select('Placement', [['', 'Tous les placements'], ...portfolios.map((p) => [p.id, p.name])], S.portfolio || '', (id) => this.set({ portfolio: id || null }))),
      content,
      this.downloads.length > 0 && Ui.card('Derniers fichiers téléchargés', {}, h('div.list', {}, this.downloads.map((f, i) => this.file(f, i))))];
  }

  file(f, i) {
    const open = (inFolder) => App.change('download_open', [i, inFolder], { reload: false });
    return h('div.item', { key: f.folder + f.name }, h('span', { style: 'flex: 1 1 300px; min-width: 0; overflow-wrap: anywhere' }, h('strong', {}, f.name), h('br'), h('span.soft.small', {}, `${Format.short(f.date.slice(0, 10))}, ${f.folder}`)),
      f.exists ? h('span.line', {}, Ui.button('Ouvrir', () => open(false)), Ui.button('Afficher dans le dossier', () => open(true))) : h('span.soft', {}, 'Déplacé ou supprimé'));
  }
}
