/**
 * Liste d'opérations, commune à la banque et à la bourse : filtres, sélection, modification, suppression.
 *
 * Les pages filles disent d'où viennent les lignes, comment les filtrer et comment les présenter.
 */
class ListPage extends Page {
  constructor(params) {
    super(params);
    this.state = { query: '', from: '', to: '', limit: 40, selected: {}, editing: null, confirm: false };
  }

  /** Changer un filtre repart du début de la liste, sans sélection. */
  filter(changes) { this.set({ ...changes, limit: 40, selected: {}, editing: null, confirm: false }); }

  matches(row, text) {
    const S = this.state;
    if ((S.from && row.date < S.from) || (S.to && row.date > S.to)) return false;
    const query = Format.plain(S.query.trim());
    if (!query) return true;
    const amounts = [row.amount.toFixed(2), Format.money(Math.abs(row.amount)).replace(/\s/g, '')].join(' ');
    return Format.plain(text).includes(query) || Format.plain(amounts).includes(query.replace(/\s/g, ''));
  }

  async remove(ids) {
    const done = ids.length > 1 ? `${Format.plural(ids.length, 'opération')} supprimées.` : 'Opération supprimée.';
    this.state.selected = {}; this.state.confirm = false; this.state.editing = null;
    await App.change(this.deleteMethod, [ids], { done, undo: true });
  }

  toggle(id) { const selected = { ...this.state.selected }; if (selected[id]) delete selected[id]; else selected[id] = true; this.set({ selected, confirm: false }); }

  dates() {
    const S = this.state;
    return [Ui.field('Du', h('input.input', { type: 'date', value: S.from, onchange: (e) => this.filter({ from: e.target.value }) }), { flex: '1 1 150px' }),
      Ui.field('Au', h('input.input', { type: 'date', value: S.to, onchange: (e) => this.filter({ to: e.target.value }) }), { flex: '1 1 150px' })];
  }

  selectionBar(rows, total, actions) {
    const S = this.state, ids = rows.filter((r) => S.selected[r.id]).map((r) => r.id);
    if (!ids.length) return null;
    return h('div.banner.night.sticky', { key: 'selection', role: 'region', 'aria-label': 'Actions sur la sélection' },
      h('strong', { style: 'font-size: 18px' }, `${Format.plural(ids.length, 'opération sélectionnée')}, ${total}`),
      S.confirm
        ? h('div.line', {}, h('span', {}, 'Les supprimer ?'), h('button.btn', { type: 'button', style: 'background: #FFB59C', onclick: () => this.remove(ids) }, 'Oui, supprimer'), Ui.button('Non, garder', () => this.set({ confirm: false }), 'ghost'))
        : h('div.line', {}, actions && actions(ids), h('button.btn', { type: 'button', style: 'background: #FFB59C', onclick: () => this.set({ confirm: true }) }, 'Supprimer'), Ui.button('Annuler', () => this.set({ selected: {} }), 'ghost')));
  }

  /** Lignes regroupées par jour. */
  days(rows, summary, line, form, alwaysYear) {
    const S = this.state, all = rows.length > 0 && rows.every((r) => S.selected[r.id]);
    if (!rows.length) return Ui.empty('Aucune opération ne correspond à ces filtres.', null, Ui.button('Effacer les filtres', () => this.filter(this.noFilter), 'primary'));
    const groups = [];
    for (const row of rows.slice(0, S.limit)) { if (!groups.length || groups.at(-1).date !== row.date) groups.push({ date: row.date, rows: [] }); groups.at(-1).rows.push(row); }
    return h('div.stack', { style: 'gap: 18px' },
      h('div.between', { style: 'padding: 0 20px' }, h('label.line', { style: 'gap: 14px; min-height: 44px; font-weight: 600' }, h('input', { type: 'checkbox', checked: all, onchange: () => this.set({ selected: all ? {} : Object.fromEntries(rows.map((r) => [r.id, true])), confirm: false }) }), 'Tout sélectionner'), h('span.soft', {}, summary)),
      groups.map((group) => h('section.day', { key: group.date }, h('h2', {}, Format.day(group.date, App.data.today, alwaysYear)), group.rows.map((row) => (S.editing && S.editing.id === row.id ? form(row) : line(row))))),
      rows.length > S.limit && h('div', { style: 'text-align: center' }, Ui.button(`Afficher la suite (${Format.number(rows.length - S.limit, 0)})`, () => this.set({ limit: S.limit + 100 }))));
  }

  checkbox(row, label) { return h('input', { type: 'checkbox', checked: !!this.state.selected[row.id], 'aria-label': `Sélectionner ${label}`, onchange: () => this.toggle(row.id) }); }

  // ---- modification sur place

  async edit(values) {
    this.set({ editing: { ...values, error: '', files: [] } });
    try {
      const files = await Api.call('files', this.kind, values.id);
      if (this.state.editing && this.state.editing.id === values.id) this.change({ files });
    } catch (error) { App.say(error.message, { bad: true }); }
  }

  change(changes) { this.set({ editing: { ...this.state.editing, error: '', ...changes } }); }

  /** Champ relié à l'opération en cours de modification. */
  input(name, props = {}) { return h('input.input', { value: this.state.editing[name], oninput: (e) => this.change({ [name]: e.target.value }), onkeydown: (e) => { if (e.key === 'Enter') this.save(); if (e.key === 'Escape') this.set({ editing: null }); }, ...props }); }

  async addFiles(files) {
    const { id } = this.state.editing;
    for (const file of files) {
      try { await Api.call('file_add', this.kind, id, file.name, await Api.read(file)); } catch (error) { App.say(error.message, { bad: true }); }
    }
    await this.refreshFiles(id);
  }

  async refreshFiles(id) {
    const files = await Api.call('files', this.kind, id);
    await App.reload();
    if (this.state.editing && this.state.editing.id === id) this.change({ files });
  }

  formFooter(row) {
    const E = this.state.editing;
    return [
      h('div.line', {}, Ui.fileChips(E.files, (f) => App.change('file_open', [this.kind, f.id], { reload: false }), async (f) => { await App.change('file_delete', [this.kind, f.id], { done: 'Justificatif retiré.', undo: true }); await this.refreshFiles(E.id); }),
        h('label.drop', { style: 'min-height: 48px; padding: 8px 20px; border-radius: 24px' }, h('input', { type: 'file', multiple: true, onchange: (e) => { this.addFiles([...e.target.files]); e.target.value = ''; } }), 'Joindre un justificatif')),
      E.error && h('p.error', { role: 'alert' }, E.error),
      h('div.between', {}, h('div.line', {}, Ui.button('Enregistrer', () => this.save(), 'primary'), Ui.button('Annuler', () => this.set({ editing: null }))), Ui.button('Supprimer l’opération', () => this.remove([row.id]), 'warn'))];
  }

  async save() {
    const values = this.values();
    if (values.error) return this.change({ error: values.error });
    try { await Api.call(this.saveMethod, this.state.editing.id, values); } catch (error) { return this.change({ error: error.message }); }
    this.state.editing = null;
    App.say('Opération modifiée.', { undo: true });
    return App.reload();
  }
}

class OperationsPage extends ListPage {
  constructor(params) {
    super(params);
    Object.assign(this, { kind: 'bank', deleteMethod: 'operations_delete', saveMethod: 'operation_save' });
    this.noFilter = { query: '', from: '', to: '', category: 'all', account: 'all' };
    Object.assign(this.state, { category: params.categorie === 'aucune' ? 'none' : 'all', account: 'all' });
    this.picker = new Picker(this, { label: 'Catégorie', placeholder: 'Chercher une catégorie', whole: true, footer: ['Gérer les catégories', 'categories'] });
    this.picker.message = 'Aucune catégorie ne correspond.';
  }

  async load() {
    this.rows = await Api.call('operations');
    this.names = Object.fromEntries(App.data.accounts.map((a) => [a.id, a]));
  }

  category(row) { const found = Categories.find(row.sub_category_id); return found ? found.category : null; }

  /** `category` vaut 'all', 'none', 'c12' (catégorie entière) ou 's34' (sous-catégorie). */
  inCategory(row) {
    const wanted = this.state.category;
    if (wanted === 'all') return true;
    if (wanted === 'none') return !row.sub_category_id;
    return wanted[0] === 'c' ? row.category_id === Number(wanted.slice(1)) : row.sub_category_id === Number(wanted.slice(1));
  }

  filters() {
    const S = this.state, { accounts } = App.data;
    const groups = Categories.all().map((c) => ({ id: 'c' + c.id, name: c.name, children: c.children.map((s) => ({ id: 's' + s.id, name: s.name })) }));
    this.picker.current = S.category;
    let text = { all: 'Toutes', none: 'À classer' }[S.category];
    if (!text) for (const g of groups) { if (g.id === S.category) text = `${g.name} (tout)`; const child = g.children.find((s) => s.id === S.category); if (child) text = `${g.name} : ${child.name}`; }
    const active = Object.keys(this.noFilter).some((key) => S[key] !== this.noFilter[key]);
    return h('section.card', { 'aria-label': 'Filtres', style: 'gap: 16px' }, h('div.row.bottom', { style: 'gap: 12px' },
      Ui.field('Rechercher', h('input.input', { value: S.query, placeholder: 'Libellé, commentaire ou montant', oninput: (e) => this.filter({ query: e.target.value }) }), { flex: '3 1 240px' }),
      this.picker.render({ groups, extra: [{ id: 'all', name: 'Toutes' }, { id: 'none', name: 'À classer' }], text: text || 'Toutes', onpick: (category) => this.filter({ category }), flex: '2 1 210px' }),
      accounts.length > 1 && Ui.field('Compte', Ui.select('Compte', [['all', 'Tous les comptes'], ...accounts.map((a) => [a.id, a.name])], S.account, (account) => this.filter({ account }), {}), { flex: '1 1 165px' }),
      this.dates()), active && h('div', {}, Ui.button('Effacer les filtres', () => this.filter(this.noFilter))));
  }

  render() {
    const S = this.state;
    const head = h('div.between.bottom', {}, h('h1', { style: 'font-size: 44px' }, 'Vos opérations'), h('div.line', {}, h('a', { href: '#categories', style: 'padding: 12px 16px' }, 'Gérer les catégories'), App.data.accounts.length > 0 && [Ui.link('Ajouter une opération', 'ajouter'), Ui.link('Importer un relevé', 'importer', 'primary')]));
    if (!App.data.accounts.length) return [Ui.bankTiles('list'), head, Ui.empty('Créez d’abord un compte bancaire', null, Ui.link('Créer un compte', 'comptes', 'primary'))];
    if (!this.rows.length) return [Ui.bankTiles('list'), head, Ui.empty('Aucune opération pour l’instant', 'Importez un relevé de votre banque, ou saisissez vos opérations une par une.', Ui.link('Importer un relevé', 'importer', 'primary'), Ui.link('Ajouter une opération', 'ajouter'))];

    const rows = this.rows.filter((r) => (S.account === 'all' || r.account_id === S.account) && this.inCategory(r) && this.matches(r, `${r.label} ${r.comment} ${r.raw_label}`));
    const todo = this.rows.filter((r) => !r.sub_category_id).length;
    return [Ui.bankTiles('list'), head, this.filters(),
      todo > 0 && S.category !== 'none' && h('div.banner', { key: 'todo' }, h('strong', { style: 'font-size: 17px' }, `${Format.plural(todo, 'opération')} à classer`), Ui.button('Les afficher', () => this.filter({ ...this.noFilter, category: 'none' }), 'white')),
      this.selectionBar(rows, this.totals(rows.filter((r) => S.selected[r.id]), (list, c) => Format.money(list.reduce((s, r) => s + r.amount, 0), c, { sign: true })), (ids) => h('select.input.round', { 'aria-label': 'Changer la catégorie de la sélection', value: 'x', onchange: (e) => this.classify(ids, Categories.number(e.target.value)) }, h('option', { value: 'x' }, 'Changer la catégorie'), Categories.options())),
      this.days(rows, `${Format.plural(rows.length, 'opération')} : ${this.totals(rows, (list, c) => `${Format.money(-list.reduce((s, r) => s + Math.min(r.amount, 0), 0), c)} dépensés, ${Format.money(list.reduce((s, r) => s + Math.max(r.amount, 0), 0), c)} reçus`)}`, (row) => this.line(row), (row) => this.form(row), !!S.from && S.from.slice(0, 4) !== App.data.today.slice(0, 4))];
  }

  /** Une somme par devise : on n'additionne pas des euros et des dollars. */
  totals(rows, text) {
    const byCurrency = new Map();
    rows.forEach((r) => { const c = this.names[r.account_id].currency; byCurrency.set(c, [...(byCurrency.get(c) || []), r]); });
    return [...byCurrency].map(([currency, list]) => text(list, currency)).join(' ; ');
  }

  async classify(ids, subId) {
    this.state.selected = {};
    const found = Categories.find(subId), many = ids.length > 1;
    await App.change('operations_classify', [ids, subId], { done: `${many ? Format.plural(ids.length, 'opération') : 'Opération'} ${found ? `dans ${found.category.name}, ${found.child.name}` : 'à classer'}.`, undo: true });
  }

  line(row) {
    const account = this.names[row.account_id], category = this.category(row);
    return h('div.op', { key: row.id, class: this.state.selected[row.id] ? 'selected' : '' }, this.checkbox(row, row.label),
      h('span.what', {}, h('strong', {}, row.label), h('br'), h('span.soft.small', {}, [category && category.name, account.name, row.comment].filter(Boolean).join(', '))),
      row.files > 0 && h('span.soft.small', { style: 'display: flex; align-items: center; gap: 5px' }, Icons.clip(), Format.plural(row.files, 'fichier')),
      h('select', { class: row.sub_category_id ? '' : 'todo', 'aria-label': `Catégorie de ${row.label}`, value: row.sub_category_id ? String(row.sub_category_id) : '', onchange: (e) => this.classify([row.id], Categories.number(e.target.value)) }, Categories.options()),
      h('strong.sum', { class: Format.sign(row.amount) }, Format.money(row.amount, account.currency, { sign: true })),
      h('span.buttons', {}, Ui.iconButton(Icons.edit, 'Modifier', () => this.edit({ raw: row.raw_label, id: row.id, label: row.label, amount: Format.input(row.amount), date: row.date, category: row.sub_category_id ? String(row.sub_category_id) : '', account: row.account_id, comment: row.comment })), Ui.iconButton(Icons.bin, 'Supprimer', () => this.remove([row.id]), 'red')));
  }

  form(row) {
    const E = this.state.editing, { accounts } = App.data;
    return h('div.inner.active', { key: row.id }, h('h3', {}, 'Modifier l’opération'),
      h('div.row', { style: 'gap: 12px' }, Ui.field('Libellé', this.input('label'), { flex: '3 1 260px' }), Ui.field(`Montant (${Format.symbol(this.names[E.account].currency)})`, this.input('amount', { inputmode: 'decimal' }), { flex: '1 1 130px' }), Ui.field('Date', this.input('date', { type: 'date' }), { flex: '1 1 160px' })),
      h('div.row', { style: 'gap: 12px' }, Ui.field('Catégorie', h('select.input', { value: E.category, onchange: (e) => this.change({ category: e.target.value }) }, Categories.options()), { flex: '1 1 200px' }),
        Ui.field('Compte', Ui.select('Compte', accounts.map((a) => [a.id, a.name]), E.account, (account) => this.change({ account }), {}), { flex: '1 1 160px' }), Ui.field('Commentaire', this.input('comment'), { flex: '2 1 260px' })),
      E.raw && E.raw !== E.label && h('p.soft.small', { style: 'overflow-wrap: anywhere' }, `Texte de la banque : ${E.raw}`),
      this.formFooter(row));
  }

  values() {
    const E = this.state.editing, amount = Format.parse(E.amount);
    if (!amount) return { error: 'Indiquez un montant, négatif pour une dépense.' };
    return { account_id: E.account, date: E.date, label: E.label, amount, comment: E.comment, sub_category_id: Categories.number(E.category) };
  }
}

const Transactions = {
  types: [['buy', 'Achat'], ['sell', 'Vente'], ['dividend', 'Dividende'], ['deposit', 'Dépôt'], ['withdrawal', 'Retrait'], ['interest', 'Intérêts']],
  name: (type) => Transactions.types.find(([key]) => key === type)[1],
  withStock: (type) => ['buy', 'sell', 'dividend'].includes(type),
  withPrice: (type) => ['buy', 'sell'].includes(type),
  /** Effet sur l'argent disponible, frais compris. */
  effect: (t) => (['buy', 'withdrawal'].includes(t.type) ? -t.amount : t.amount) - (t.fee || 0),
  /** Titres rangés : encore détenus, déjà vendus. */
  groups(rows) {
    const held = new Map();
    rows.forEach((t) => { if (!t.ticker) return; const sign = { buy: 1, sell: -1 }[t.type] || 0; held.set(t.ticker, (held.get(t.ticker) || 0) + sign * (t.shares || 0)); });
    const names = Object.fromEntries(App.data.stocks.map((s) => [s.ticker, s.name]));
    const child = ([ticker]) => ({ id: ticker, name: names[ticker] || ticker, hint: ticker });
    return [{ id: '#open', name: 'En portefeuille', children: [...held].filter(([, n]) => n > 0.001).map(child) }, { id: '#sold', name: 'Déjà vendus', children: [...held].filter(([, n]) => n <= 0.001).map(child) }];
  },
};

class StockOperationsPage extends ListPage {
  constructor(params) {
    super(params);
    Object.assign(this, { kind: 'stock', deleteMethod: 'transactions_delete', saveMethod: 'transaction_save' });
    this.noFilter = { query: '', from: '', to: '', title: 'all', type: 'all', portfolio: 'all' };
    Object.assign(this.state, { title: 'all', type: 'all', portfolio: 'all' });
    this.picker = new Picker(this, { label: 'Titre', placeholder: 'Chercher un titre', whole: true });
    this.picker.message = 'Aucun titre ne correspond.';
  }

  async load() { this.rows = await Api.call('transactions'); this.names = Object.fromEntries(App.data.portfolios.map((p) => [p.id, p])); }

  render() {
    const S = this.state, { portfolios } = App.data;
    const head = h('div.between.bottom', {}, h('h1', { style: 'font-size: 44px' }, 'Vos opérations en bourse'), portfolios.length > 0 && h('div.line', {}, Ui.link('Ajouter une opération', 'bourse-ajouter'), Ui.link('Importer des transactions', 'bourse-importer', 'primary')));
    if (!portfolios.length) return [Ui.stockTiles('list'), head, Ui.empty('Créez d’abord un placement', 'Un compte-titres, un PEA ou un compte de cryptomonnaies par exemple.', Ui.link('Créer un placement', 'comptes', 'primary'))];
    if (!this.rows.length) return [Ui.stockTiles('list'), head, Ui.empty('Aucune opération pour l’instant', 'Importez l’historique de votre courtier, ou saisissez vos achats un par un.', Ui.link('Importer des transactions', 'bourse-importer', 'primary'), Ui.link('Ajouter une opération', 'bourse-ajouter'))];

    const groups = Transactions.groups(this.rows), group = groups.find((g) => g.id === S.title), wanted = group && new Set(group.children.map((c) => c.id));
    const rows = this.rows.filter((r) => (S.portfolio === 'all' || r.portfolio_id === S.portfolio) && (S.type === 'all' || r.type === S.type)
      && (S.title === 'all' || (S.title === 'none' ? !r.ticker : wanted ? wanted.has(r.ticker) : r.ticker === S.title)) && this.matches(r, `${r.name || ''} ${r.ticker || ''} ${Transactions.name(r.type)} ${r.comment}`));
    const active = Object.keys(this.noFilter).some((key) => S[key] !== this.noFilter[key]);
    this.picker.current = S.title;
    const child = groups.flatMap((g) => g.children).find((c) => c.id === S.title);
    const text = { all: 'Tous', none: 'Sans titre' }[S.title] || (group ? `${group.name} (tout)` : child ? child.name : 'Tous');
    const summary = this.totals(rows, (list, c) => { const of = (type) => Format.money(list.filter((r) => r.type === type).reduce((s, r) => s + r.amount, 0), c); return `${of('buy')} d’achats, ${of('sell')} de ventes, ${of('dividend')} de dividendes`; });

    return [Ui.stockTiles('list'), head,
      h('section.card', { 'aria-label': 'Filtres', style: 'gap: 16px' }, h('div.row.bottom', { style: 'gap: 12px' },
        Ui.field('Rechercher', h('input.input', { value: S.query, placeholder: 'Titre, note ou montant', oninput: (e) => this.filter({ query: e.target.value }) }), { flex: '2 1 210px' }),
        this.picker.render({ groups: groups.filter((g) => g.children.length), extra: [{ id: 'all', name: 'Tous' }, { id: 'none', name: 'Sans titre', hint: 'dépôts, retraits, intérêts' }], text, onpick: (title) => this.filter({ title }), flex: '2 1 180px' }),
        Ui.field('Opération', Ui.select('Opération', [['all', 'Toutes'], ...Transactions.types], S.type, (type) => this.filter({ type }), {}), { flex: '1 1 140px' }),
        portfolios.length > 1 && Ui.field('Placement', Ui.select('Placement', [['all', 'Tous'], ...portfolios.map((p) => [p.id, p.name])], S.portfolio, (portfolio) => this.filter({ portfolio }), {}), { flex: '1 1 140px' }),
        this.dates()), active && h('div', {}, Ui.button('Effacer les filtres', () => this.filter(this.noFilter)))),
      this.selectionBar(rows, this.totals(rows.filter((r) => S.selected[r.id]), (list, c) => Format.money(list.reduce((s, r) => s + Transactions.effect(r), 0), c, { sign: true }))),
      this.days(rows, `${Format.plural(rows.length, 'opération')} : ${summary}`, (row) => this.line(row), (row) => this.form(row), true)];
  }

  totals(rows, text) {
    const byCurrency = new Map();
    rows.forEach((r) => byCurrency.set(r.currency, [...(byCurrency.get(r.currency) || []), r]));
    return [...byCurrency].map(([currency, list]) => text(list, currency)).join(' ; ');
  }

  line(row) {
    const effect = Transactions.effect(row), label = row.name || Transactions.name(row.type);
    return h('div.op', { key: row.id, class: this.state.selected[row.id] ? 'selected' : '' }, this.checkbox(row, label),
      h('span.what', {}, h('strong', {}, label), h('br'), h('span.soft.small', {}, [this.names[row.portfolio_id].name, row.fee && `frais ${Format.money(row.fee, row.currency)}`, row.comment].filter(Boolean).join(', '))),
      row.files > 0 && h('span.soft.small', { style: 'display: flex; align-items: center; gap: 5px' }, Icons.clip(), Format.plural(row.files, 'fichier')),
      h('span.soft.small', { style: 'flex: 0 0 190px' }, row.shares ? `${Format.number(row.shares, 4)} × ${Format.money(row.price, row.currency)}` : ''),
      h('span.tag', { style: 'flex: 0 0 112px' }, Transactions.name(row.type)), h('strong.sum', { class: Format.sign(effect) }, Format.money(effect, row.currency, { sign: true })),
      h('span.buttons', {}, Ui.iconButton(Icons.edit, 'Modifier', () => this.edit({ id: row.id, type: row.type, ticker: row.ticker || (App.data.stocks[0] || {}).ticker || '', date: row.date, portfolio: row.portfolio_id, amount: Format.input(row.amount), price: Format.input(row.price), fee: Format.input(row.fee), comment: row.comment })), Ui.iconButton(Icons.bin, 'Supprimer', () => this.remove([row.id]), 'red')));
  }

  form(row) {
    const E = this.state.editing, amount = Format.parse(E.amount), price = Format.parse(E.price), symbol = Format.symbol(this.names[E.portfolio].currency);
    return h('div.inner.active', { key: row.id }, h('h3', {}, 'Modifier l’opération'),
      h('div.row', { style: 'gap: 12px' }, Ui.field('Opération', Ui.select('Opération', Transactions.types, E.type, (type) => this.change({ type }), {}), { flex: '1 1 160px' }),
        Transactions.withStock(E.type) && Ui.field('Titre', Ui.select('Titre', App.data.stocks.map((s) => [s.ticker, s.name]), E.ticker, (ticker) => this.change({ ticker }), {}), { flex: '2 1 220px' }),
        Ui.field('Date', this.input('date', { type: 'date' }), { flex: '1 1 160px' }), Ui.field('Placement', Ui.select('Placement', App.data.portfolios.map((p) => [p.id, p.name]), E.portfolio, (portfolio) => this.change({ portfolio }), {}), { flex: '1 1 190px' })),
      h('div.row.bottom', { style: 'gap: 12px' }, Ui.field(`Montant hors frais (${symbol})`, this.input('amount', { inputmode: 'decimal' }), { flex: '1 1 150px' }),
        Transactions.withPrice(E.type) && Ui.field('Prix d’une part', this.input('price', { inputmode: 'decimal' }), { flex: '1 1 150px' }), Ui.field('Frais', this.input('fee', { inputmode: 'decimal' }), { flex: '1 1 120px' }),
        Transactions.withPrice(E.type) && h('div', { style: 'flex: 1 1 170px; min-height: 48px; display: flex; align-items: center; gap: 8px' }, h('span.soft', {}, 'Quantité'), h('strong', {}, amount > 0 && price > 0 ? Format.number(amount / price, 4) : 'à calculer'))),
      Ui.field('Commentaire', this.input('comment'), { flex: '0 0 auto' }), this.formFooter(row));
  }

  values() {
    const E = this.state.editing, amount = Format.parse(E.amount), fee = E.fee.trim() ? Format.parse(E.fee) : 0, price = Format.parse(E.price);
    if (!amount || amount < 0) return { error: 'Le montant doit être supérieur à zéro.' };
    if (fee === null || fee < 0) return { error: 'Les frais ne sont pas valides.' };
    if (Transactions.withPrice(E.type) && !(price > 0)) return { error: 'Indiquez le prix d’une part.' };
    return { portfolio_id: E.portfolio, type: E.type, date: E.date, ticker: E.ticker, amount, price, fee, comment: E.comment };
  }
}
