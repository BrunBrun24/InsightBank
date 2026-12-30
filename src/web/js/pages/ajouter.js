/** Formulaire d'ajout, commun à la banque et à la bourse. */
class AddPage extends Page {
  constructor(params) { super(params); this.state = { files: [], error: '' }; }

  write(name) { return (e) => this.set({ [name]: e.target.value, error: '' }); }

  head(title, back, importRoute, importText) {
    return h('div.between.bottom', {}, h('div', {}, h('a', { href: '#' + back, style: 'display: inline-flex; align-items: center; min-height: 44px' }, 'Retour aux opérations'), h('h1', {}, title)),
      Ui.segments('Méthode', [['hand', 'Saisir à la main'], ['file', importText]], 'hand', (v) => { if (v === 'file') App.go(importRoute); }));
  }

  amount(sign, symbol) {
    return h('label.field.dark', { style: 'flex: 1 1 240px' }, 'Montant', h('span.amount', {}, h('span', { 'aria-hidden': 'true' }, sign), h('input', { value: this.state.amount, inputmode: 'decimal', placeholder: '0,00', created: (el) => el.focus(), oninput: this.write('amount') }), h('span', { 'aria-hidden': 'true' }, symbol)));
  }

  notes() {
    return h('div.row', {}, Ui.field('Commentaire', h('textarea.input', { value: this.state.comment, oninput: this.write('comment') }), { flex: '1 1 240px', dark: true }),
      h('div.field.dark', { style: 'flex: 1 1 240px' }, 'Justificatif', Ui.drop('Déposer un fichier ou parcourir', null, (files) => this.set({ files: [...this.state.files, ...files] })), h('div.line', {}, Ui.fileChips(this.state.files, null, (file) => this.set({ files: this.state.files.filter((f) => f !== file) })))));
  }

  preview(date, title, sub, amount, currency, foot) {
    return h('aside.grow-2.stack', { style: 'gap: 18px' },
      h('section.card.yellow', { 'aria-live': 'polite', style: 'gap: 14px' }, h('h2', {}, 'Dans votre liste'), h('strong', { style: 'font-size: 17px' }, date ? Format.day(date, App.data.today) : 'Choisissez une date'),
        h('div.op', { style: 'min-height: 72px; padding-right: 20px' }, h('span.what', { style: 'flex: 1 1 120px' }, h('strong', {}, title), h('br'), h('span.soft.small', {}, sub)), h('strong.nowrap', { class: Format.sign(amount), style: 'font-size: 18px' }, Format.money(amount, currency, { sign: true }))), foot),
      h('div.stack', {}, Ui.button('Enregistrer', () => this.submit(false), 'primary large wide', { disabled: this.state.busy }), Ui.button('Enregistrer et en ajouter une autre', () => this.submit(true), 'wide', { disabled: this.state.busy }), this.state.error && h('p.error', { role: 'alert', style: 'text-align: center' }, this.state.error)));
  }

  async submit(again) {
    const values = this.values();
    if (values.error) return this.set({ error: values.error });
    this.set({ busy: true });
    try {
      const id = await Api.call(this.saveMethod, null, values);
      for (const file of this.state.files) await Api.call('file_add', this.kind, id, file.name, await Api.read(file));
      App.data = await Api.call('state');
      if (this.load) await this.load();
      App.say(again ? 'Opération enregistrée. Saisissez la suivante.' : 'Opération enregistrée.', { keep: !again });
      if (again) return this.set({ ...this.blank, files: [], error: '', busy: false });
      return App.go(this.back);
    } catch (error) { return this.set({ error: error.message, busy: false }); }
  }
}

class AddOperationPage extends AddPage {
  constructor(params) {
    super(params);
    Object.assign(this, { kind: 'bank', saveMethod: 'operation_save', back: 'operations', blank: { amount: '', label: '', comment: '' } });
    Object.assign(this.state, { ...this.blank, type: 'expense', date: App.data.today, account: (App.data.accounts[0] || {}).id, category: null });
    this.picker = new Picker(this, { label: 'Catégorie', placeholder: 'Chercher une catégorie', footer: ['Gérer les catégories', 'categories'] });
    this.picker.message = 'Aucune catégorie ne correspond.';
  }

  values() {
    const S = this.state, amount = Format.parse(S.amount);
    if (!amount) return { error: 'Indiquez un montant.' };
    if (!S.date) return { error: 'Choisissez une date.' };
    return { account_id: S.account, date: S.date, label: S.label, comment: S.comment, sub_category_id: S.category, amount: Math.abs(amount) * (S.type === 'expense' ? -1 : 1) };
  }

  render() {
    const S = this.state, account = App.data.accounts.find((a) => a.id === S.account), head = this.head('Ajouter des opérations', 'operations', 'importer', 'Importer un relevé');
    if (!account) return [head, Ui.empty('Créez d’abord un compte bancaire', null, Ui.link('Créer un compte', 'comptes', 'primary'))];
    const sign = S.type === 'expense' ? -1 : 1, value = sign * Math.abs(Format.parse(S.amount) || 0), found = Categories.find(S.category);
    const tree = Categories.of(S.type), often = tree.flatMap((c) => c.children).filter((c) => c.operations > 0).sort((a, b) => b.operations - a.operations).slice(0, 4);
    this.picker.current = S.category;
    return [head, h('div.row', { style: 'gap: 24px; align-items: flex-start' }, h('section.card.grow-3', { style: 'gap: 24px' },
      h('div.row.bottom', { style: 'gap: 18px 28px' }, Ui.segments('Type d’opération', [['expense', 'Dépense'], ['income', 'Revenu']], S.type, (type) => this.set({ type, category: null })), this.amount(sign < 0 ? '−' : '+', Format.symbol(account.currency))),
      h('div.row', {}, Ui.field('Libellé', h('input.input', { value: S.label, placeholder: 'Par exemple : Boulangerie', oninput: this.write('label') }), { flex: '2 1 300px', dark: true }), Ui.field('Date', h('input.input', { type: 'date', value: S.date, onchange: this.write('date') }), { dark: true })),
      Ui.field('Compte', Ui.select('Compte', App.data.accounts.map((a) => [a.id, a.name]), S.account, (v) => this.set({ account: v }), {}), { flex: '0 0 auto', dark: true }),
      h('div.stack', {}, this.picker.render({ groups: tree.map((c) => ({ id: 'c' + c.id, name: c.name, children: c.children.map((s) => ({ id: s.id, name: s.name })) })), text: found ? `${found.category.name} : ${found.child.name}` : 'Choisir une catégorie', onpick: (category) => this.set({ category }), dark: true, flex: '0 0 auto' }),
        often.length > 0 && h('div.chips', { style: 'align-items: center' }, h('span.soft.small', {}, 'Souvent utilisées'), often.map((c) => h('button.chip', { type: 'button', 'aria-pressed': String(S.category === c.id), onclick: () => this.set({ category: c.id }) }, c.name)))),
      this.notes()),
    this.preview(S.date, S.label || 'Sans libellé', found ? `${found.category.name}, ${found.child.name}` : 'À classer', value, account.currency, h('span', {}, 'Nouveau solde : ', h('strong', {}, Format.money(account.balance + value, account.currency)))))];
  }
}

class AddTransactionPage extends AddPage {
  constructor(params) {
    super(params);
    Object.assign(this, { kind: 'stock', saveMethod: 'transaction_save', back: 'bourse-operations', blank: { amount: '', price: '', fee: '', comment: '' } });
    Object.assign(this.state, { ...this.blank, type: 'buy', date: App.data.today, portfolio: (App.data.portfolios[0] || {}).id, ticker: null, tickerName: '' });
    this.found = [];
    this.picker = new Picker(this, { label: 'Titre', placeholder: 'Nom, ticker ou ISIN', onsearch: (text) => this.search(text) });
  }

  async load() { this.rows = await Api.call('transactions'); }

  /** Cherche sur Yahoo Finance quand on arrête d'écrire. */
  search(text) {
    clearTimeout(this.timer);
    this.found = [];
    this.picker.message = text.trim().length < 2 ? 'Écrivez un nom pour chercher un titre.' : 'Recherche en cours…';
    if (text.trim().length < 2) return;
    this.timer = setTimeout(async () => {
      try { const found = await Api.call('search_stock', text); if (this.picker.query !== text) return; this.found = found; this.picker.message = 'Aucun titre ne correspond.'; } catch (error) { this.picker.message = error.message; }
      App.draw();
    }, 600);
  }

  values() {
    const S = this.state, amount = Format.parse(S.amount), price = Format.parse(S.price), fee = S.fee.trim() ? Format.parse(S.fee) : 0;
    if (!(amount > 0)) return { error: 'Le montant doit être supérieur à zéro.' };
    if (!S.date) return { error: 'Choisissez une date.' };
    if (Transactions.withStock(S.type) && !S.ticker) return { error: 'Choisissez un titre.' };
    if (Transactions.withPrice(S.type) && !(price > 0)) return { error: 'Indiquez le prix d’une part.' };
    if (fee === null || fee < 0) return { error: 'Les frais ne sont pas valides.' };
    return { portfolio_id: S.portfolio, type: S.type, date: S.date, ticker: S.ticker, amount, price, fee, comment: S.comment };
  }

  render() {
    const S = this.state, portfolio = App.data.portfolios.find((p) => p.id === S.portfolio), head = this.head('Ajouter en bourse', 'bourse-operations', 'bourse-importer', 'Importer un fichier');
    if (!portfolio) return [head, Ui.empty('Créez d’abord un placement', null, Ui.link('Créer un placement', 'comptes', 'primary'))];
    const amount = Format.parse(S.amount) || 0, price = Format.parse(S.price) || 0, fee = Format.parse(S.fee) || 0, effect = Transactions.effect({ type: S.type, amount, fee });
    const stock = Transactions.withStock(S.type), priced = Transactions.withPrice(S.type), shares = amount > 0 && price > 0 ? `${Format.number(amount / price, 4)} parts` : null;
    const known = new Set(App.data.stocks.map((s) => s.ticker)), others = this.found.filter((f) => !known.has(f.ticker));
    const groups = [...Transactions.groups(this.rows).filter((g) => g.children.length)];
    // Yahoo a déjà filtré : `always` garde ses résultats même si le nom ne contient pas la recherche
    if (others.length) groups.push({ id: '#web', name: 'Trouvés sur Yahoo Finance', children: others.map((f) => ({ id: f.ticker, name: f.name, hint: [f.ticker, f.place].filter(Boolean).join(', '), always: true })) });
    this.picker.current = S.ticker;
    const number = (label, name) => Ui.field(label, h('input.input', { value: S[name], inputmode: 'decimal', placeholder: '0,00', oninput: this.write(name) }), { flex: '1 1 130px', dark: true });
    return [head, h('div.row', { style: 'gap: 24px; align-items: flex-start' }, h('section.card.grow-3', { style: 'gap: 24px' },
      h('div.chips', { role: 'group', 'aria-label': 'Type d’opération' }, Transactions.types.map(([type, name]) => h('button.chip', { type: 'button', 'aria-pressed': String(S.type === type), onclick: () => this.set({ type, error: '' }) }, name))),
      h('div.row', {}, this.amount(['buy', 'withdrawal'].includes(S.type) ? '−' : '+', Format.symbol(portfolio.currency))),
      Ui.field('Placement', Ui.select('Placement', App.data.portfolios.map((p) => [p.id, p.name]), S.portfolio, (v) => this.set({ portfolio: v }), {}), { flex: '0 0 auto', dark: true }),
      stock && this.picker.render({ groups, text: S.ticker ? S.tickerName : 'Choisir un titre', dark: true, flex: '0 0 auto', onpick: (ticker) => { const all = groups.flatMap((g) => g.children); this.set({ ticker, tickerName: all.find((c) => c.id === ticker).name, error: '' }); } }),
      h('div.row.bottom', {}, Ui.field('Date', h('input.input', { type: 'date', value: S.date, onchange: this.write('date') }), { flex: '1 1 170px', dark: true }), priced && number('Prix d’une part', 'price'), number('Frais', 'fee')),
      priced && h('p.inner', { style: 'display: block; padding: 14px 18px; border-radius: 18px' }, 'Quantité calculée : ', h('strong', {}, shares || 'indiquez le montant et le prix')), this.notes()),
    this.preview(S.date, stock ? S.tickerName || 'Choisissez un titre' : Transactions.name(S.type), [stock ? Transactions.name(S.type) : portfolio.name, priced && shares].filter(Boolean).join(', '), effect, portfolio.currency, fee > 0 && h('span', {}, 'Dont frais : ', h('strong', {}, Format.money(fee, portfolio.currency)))))];
  }
}
