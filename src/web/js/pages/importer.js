/** Import de fichiers : on dépose, l'application reconnaît la banque ou le courtier, on vérifie, on enregistre. */
class ImportPage extends Page {
  constructor(params) {
    super(params);
    this.bank = params.kind === 'bank';
    this.state = { token: null, sections: [], files: [], busy: '', error: '' };
  }

  places() { return this.bank ? App.data.accounts : App.data.portfolios; }

  /** Une section avec les choix de l'utilisateur : lignes cochées, nom du nouveau compte, catégories changées. */
  prepare(section, previous = {}) {
    return { name: section.suggested_name, limit: 50, categories: {}, ...previous, ...section, checked: new Set(section.rows.filter((r) => r.status === 'new').map((r) => r.index)) };
  }

  async read(files) {
    this.set({ busy: this.bank ? 'Lecture de vos fichiers…' : 'Lecture de vos fichiers. La première fois, les cours de vos titres sont téléchargés : cela peut prendre une minute…', error: '', sections: [], files: files.map((f) => f.name) });
    try {
      const contents = await Promise.all(files.map(async (f) => ({ name: f.name, data: await Api.read(f) })));
      const { token, sections } = await Api.call('import_read', this.params.kind, contents);
      this.set({ token, sections: sections.map((s) => this.prepare(s)), busy: '' });
    } catch (error) { this.set({ error: error.message, busy: '', files: [] }); }
  }

  replace(key, changes) { this.set({ sections: this.state.sections.map((s) => (s.key === key ? { ...s, ...changes } : s)) }); }

  async choose(section, target) {
    this.set({ busy: 'Vérification…' });
    try {
      const result = await Api.call('import_target', this.state.token, section.key, target);
      this.state.busy = '';
      this.replace(section.key, this.prepare(result, { name: section.name }));
    } catch (error) { this.set({ busy: '' }); App.say(error.message, { bad: true }); }
  }

  tick(section, index) {
    const checked = new Set(section.checked);
    if (checked.has(index)) checked.delete(index); else checked.add(index);
    this.replace(section.key, { checked });
  }

  async apply() {
    const choices = Object.fromEntries(this.state.sections.map((s) => [s.key, { rows: [...s.checked], name: s.name, categories: s.categories }]));
    this.set({ busy: 'Enregistrement…' });
    const { ok, result } = await App.change('import_apply', [this.state.token, choices], { reload: false });
    if (!ok) return this.set({ busy: '' });
    App.data = await Api.call('state');
    App.say(`${Format.plural(result.added, 'opération importée')}${result.to_classify ? `, dont ${result.to_classify} à classer` : ''}.`, { undo: true, keep: true });
    if (!this.bank) App.refreshPrices(false);
    return App.go(this.bank ? (result.to_classify ? 'operations?categorie=aucune' : 'operations') : 'bourse-operations');
  }

  render() {
    const S = this.state, back = this.bank ? 'operations' : 'bourse-operations', add = this.bank ? 'ajouter' : 'bourse-ajouter';
    const total = S.sections.reduce((sum, s) => sum + (s.target === 'skip' ? 0 : s.checked.size), 0), unsure = S.sections.some((s) => s.target === null);
    return [
      h('div.between.bottom', {}, h('div', {}, h('a', { href: '#' + back, style: 'display: inline-flex; align-items: center; min-height: 44px' }, 'Retour aux opérations'), h('h1', {}, this.bank ? 'Importer un relevé' : 'Importer vos transactions')),
        Ui.segments('Méthode', [['hand', 'Saisir à la main'], ['file', 'Importer un fichier']], 'file', (v) => { if (v === 'hand') App.go(add); })),
      this.dropZone(),
      S.busy && h('section.card', { key: 'busy' }, h('p', { role: 'status', style: 'font-weight: 600' }, S.busy)),
      S.error && h('section.card', { key: 'error' }, h('p.error', { role: 'alert' }, S.error)),
      !S.busy && S.sections.map((s) => this.section(s)),
      !S.busy && S.sections.length > 0 && h('div.banner.night.at-bottom', { key: 'apply' },
        h('strong', { style: 'font-size: 18px' }, unsure ? 'Choisissez où ranger ces opérations' : total ? `${Format.plural(total, 'opération')} à enregistrer` : 'Rien de nouveau à enregistrer'),
        Ui.button(total ? `Importer ${Format.plural(total, 'opération')}` : 'Importer', () => this.apply(), 'white', { disabled: !total || unsure }))];
  }

  dropZone() {
    const S = this.state, again = S.sections.length > 0;
    const formats = this.bank ? 'BNP Paribas en .csv, .xls ou .ofx, et les autres banques en .ofx' : 'Trade Republic en .csv, et les autres courtiers en .ofx';
    return h('section.card', { key: 'drop' },
      Ui.drop(again ? 'Choisir d’autres fichiers' : 'Glissez vos fichiers ici', again ? S.files.join(', ') : `ou cliquez pour les choisir. ${this.bank ? 'La banque' : 'Le courtier'} est reconnu${this.bank ? 'e' : ''} automatiquement.`, (files) => this.read(files), { tall: !again, accept: '.csv,.ofx,.xls,.xlsx' }),
      !again && h('div.between', {}, h('span.soft', { style: 'flex: 1 1 380px' }, `Fichiers reconnus : ${formats}. Pour les autres, remplissez notre modèle Excel.`),
        Ui.button('Ouvrir le modèle Excel', async () => { const { ok, result } = await App.change('import_template', [this.params.kind], { reload: false }); if (ok && result) App.say(`« ${result} » est enregistré. Remplissez-le, puis déposez-le ici.`); })));
  }

  section(s) {
    const counts = (status) => s.rows.filter((r) => r.status === status).length, known = counts('known'), deleted = counts('deleted'), errors = counts('error');
    const facts = [`${Format.plural(s.count, 'opération')} dans le fichier`, known && `${known} déjà ${known > 1 ? 'enregistrées' : 'enregistrée'}`, deleted && `${deleted} que vous aviez ${deleted > 1 ? 'supprimées' : 'supprimée'}`].filter(Boolean).join(', ');
    const what = this.bank ? 'le compte' : 'le placement', options = [...(s.target === null ? [['', 'Choisir…']] : []), ...this.places().map((p) => [p.id, p.name]), ['new', this.bank ? 'Créer un nouveau compte' : 'Créer un nouveau placement'], ...(this.state.sections.length > 1 ? [['skip', 'Ne pas importer']] : [])];
    const groups = [];
    s.rows.slice(0, s.limit).forEach((row) => { if (!groups.length || groups.at(-1).date !== row.date) groups.push({ date: row.date, rows: [] }); groups.at(-1).rows.push(row); });
    const left = [...s.rejected.map((r) => `Ligne ${r.line} : ${r.reason}`), ...Object.entries(s.ignored).map(([reason, n]) => `${reason} : ${n}`)];
    const possible = s.rows.filter((r) => r.status !== 'error'), all = possible.length > 0 && possible.every((r) => s.checked.has(r.index));
    return h('section.card', { key: s.key, style: 'gap: 16px' },
      h('div.between', {}, h('div', {}, h('h2', {}, `${s.format}${s.label ? ', ' + s.label : ''}`), h('p.soft', { style: 'margin-top: 4px' }, facts)),
        h('div.line', {}, Ui.field(`Ranger dans ${what}`, Ui.select('Destination', options, s.target === null ? '' : s.target, (v) => v !== '' && this.choose(s, v), {}), { flex: '0 1 280px', dark: true }),
          s.target === 'new' && Ui.field('Nom', h('input.input', { value: s.name, oninput: (e) => this.replace(s.key, { name: e.target.value }) }), { flex: '0 1 260px', dark: true }))),
      left.length > 0 && h('details', {}, h('summary', { style: 'cursor: pointer; min-height: 32px' }, `${errors || s.rejected.length ? 'Lignes à vérifier ou laissées' : 'Lignes laissées'} de côté`), h('ul.soft', { style: 'margin: 6px 0 0' }, left.slice(0, 60).map((text) => h('li', {}, text)))),
      s.rows.length > 0 && h('label.line', { style: 'gap: 14px; min-height: 44px; font-weight: 600; padding: 0 20px' }, h('input', { type: 'checkbox', checked: all, onchange: () => this.replace(s.key, { checked: new Set(all ? [] : possible.map((r) => r.index)) }) }), 'Tout cocher'),
      h('div.stack', { style: 'gap: 18px' }, groups.map((g) => h('section.day', { key: g.date }, h('h2', {}, Format.day(g.date, App.data.today)), g.rows.map((row) => (this.bank ? this.bankLine(s, row) : this.stockLine(s, row)))))),
      s.rows.length > s.limit && h('div', { style: 'text-align: center' }, Ui.button(`Afficher la suite (${Format.number(s.rows.length - s.limit, 0)})`, () => this.replace(s.key, { limit: s.limit + 100 }))));
  }

  line(s, row, { title, sub, amount, currency, middle }) {
    const tags = { known: ['old', row.known_date && row.known_date !== row.date ? `Déjà là, au ${Format.date(row.known_date, { day: 'numeric', month: 'long' })}` : 'Déjà enregistrée'], deleted: ['old', 'Supprimée par vous'], error: ['old', 'À vérifier'] };
    const tag = tags[row.status];
    return h('div.op', { key: row.index, class: s.checked.has(row.index) ? '' : 'unticked', style: 'background: var(--ground)' },
      h('input', { type: 'checkbox', checked: s.checked.has(row.index), disabled: row.status === 'error', 'aria-label': `Importer ${title}`, onchange: () => this.tick(s, row.index) }),
      h('span.what', {}, h('strong', {}, title), sub && [h('br'), h('span.soft.small', {}, sub)], row.warning && [h('br'), h('span.small', { style: 'color: #7A5200; font-weight: 600' }, Format.capital(row.warning))]),
      tag ? h('span.tag', { class: tag[0] }, tag[1]) : middle, h('strong.sum', { class: Format.sign(amount) }, Format.money(amount, currency, { sign: true })));
  }

  bankLine(s, row) {
    const changed = row.index in s.categories, target = changed ? s.categories[row.index] : row.sub_category_id;
    const how = target && !changed ? { history: 'comme la dernière fois', rule: 'd’après une règle', guess: 'deviné, à vérifier' }[row.found_by] : null;
    return this.line(s, row, {
      title: row.label, sub: [row.comment, how && `Classement ${how}`].filter(Boolean).join('. '), amount: row.amount, currency: s.currency,
      middle: h('select', { class: target ? '' : 'todo', 'aria-label': `Catégorie de ${row.label}`, title: row.raw_label, value: target ? String(target) : '', onchange: (e) => this.replace(s.key, { categories: { ...s.categories, [row.index]: Categories.number(e.target.value) } }) }, Categories.options()),
    });
  }

  stockLine(s, row) {
    const place = this.places().find((p) => p.id === s.target), currency = place ? place.currency : s.currency;
    const stock = App.data.stocks.find((t) => t.ticker === row.ticker), shares = row.price ? row.amount / row.price : 0;
    return this.line(s, row, {
      title: row.ticker ? (stock ? stock.name : row.name || row.ticker) : Transactions.name(row.type), currency, amount: Transactions.effect(row),
      sub: [row.ticker && Transactions.name(row.type), shares > 0 && row.amount > 0 && `${Format.number(shares, 4)} ${shares >= 2 ? 'parts' : 'part'} à ${Format.money(row.price, currency)}`, row.fee > 0 && `frais ${Format.money(row.fee, currency)}`, row.comment].filter(Boolean).join(', '),
    });
  }
}
