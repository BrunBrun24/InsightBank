class AccountsPage extends Page {
  constructor(params) { super(params); this.state = { form: null, action: null }; }

  async create(event) {
    event.preventDefault();
    const F = this.state.form, amount = F.amount.trim() ? Format.parse(F.amount) : 0;
    if (amount === null) return this.set({ form: { ...F, error: 'Le montant n’est pas un nombre.' } });
    try { await Api.call('account_create', F.kind, F.name, F.currency, amount); } catch (error) { return this.set({ form: { ...F, error: error.message } }); }
    this.state.form = null;
    App.say(`« ${F.name.trim()} » est créé. Vous pouvez maintenant y importer vos opérations.`);
    return App.reload();
  }

  async rename(kind) {
    const A = this.state.action;
    try { await Api.call('account_rename', kind, A.id, A.name); } catch (error) { return this.set({ action: { ...A, error: error.message } }); }
    this.state.action = null; App.say('Nom modifié.');
    return App.reload();
  }

  async remove(kind, item) { this.state.action = null; await App.change('account_delete', [kind, item.id], { done: `« ${item.name} » est supprimé.`, undo: true }); }

  render() {
    return [h('div.stack', {}, h('h1', {}, 'Comptes et placements'), h('p.soft', { style: 'font-size: 17px' }, 'Créez un compte, puis importez-y vos relevés ou saisissez vos opérations.')),
      h('div.row', { style: 'align-items: flex-start' },
        this.block('bank', App.data.accounts, { title: 'Comptes bancaires', sub: 'Compte courant, livret, compte joint…', button: 'Créer un compte bancaire', example: 'Par exemple : Compte joint', amount: 'Solde de départ', help: 'Le solde de départ est facultatif : c’est ce qu’il y avait sur le compte avant votre premier relevé.' }),
        this.block('stock', App.data.portfolios, { title: 'Placements', sub: 'Compte-titres, PEA, cryptomonnaies…', button: 'Créer un placement', example: 'Par exemple : PEA', amount: 'Argent disponible', help: 'Facultatif : l’argent versé mais pas encore investi. Vos achats se saisissent ensuite dans Bourse.' }))];
  }

  block(kind, items, words) {
    const form = this.state.form && this.state.form.kind === kind ? this.state.form : null;
    return h('section.card', { style: 'flex: 1 1 480px' }, h('div', {}, h('h2', { style: 'font-size: 26px' }, words.title), h('p.soft', {}, words.sub)),
      h('div.stack', {}, items.map((item) => this.item(kind, item)), !items.length && h('p.inner', {}, 'Rien ici pour l’instant.')),
      form ? this.form(form, words) : h('div', {}, Ui.button(words.button, () => this.set({ form: { kind, name: '', currency: 'EUR', amount: '', error: '' } }), 'primary')));
  }

  item(kind, item) {
    const A = this.state.action && this.state.action.kind === kind && this.state.action.id === item.id ? this.state.action : null, key = kind + item.id;
    const count = Format.plural(item.operations, kind === 'bank' ? 'opération' : 'transaction');
    if (A && A.type === 'delete') {
      return h('div.inner.danger', { key, role: 'alertdialog', 'aria-label': 'Confirmer la suppression' }, h('strong', { style: 'font-size: 18px' }, `Supprimer « ${item.name} » ?`), h('span', {}, item.operations ? `Ses ${count} seront supprimées aussi.` : 'Rien d’autre ne sera supprimé.'),
        h('div.line', {}, Ui.button('Supprimer', () => this.remove(kind, item), 'danger'), Ui.button('Annuler', () => this.set({ action: null }), 'white')));
    }
    if (A) {
      return h('div.inner', { key }, h('div.row.bottom', { style: 'gap: 10px' }, Ui.field('Nouveau nom', h('input.input', { value: A.name, created: (el) => el.select(), oninput: (e) => this.set({ action: { ...A, name: e.target.value, error: '' } }), onkeydown: (e) => { if (e.key === 'Enter') this.rename(kind); if (e.key === 'Escape') this.set({ action: null }); } }), { flex: '1 1 220px' }), Ui.button('Enregistrer', () => this.rename(kind), 'primary'), Ui.button('Annuler', () => this.set({ action: null }))), A.error && h('p.error', { role: 'alert' }, A.error));
    }
    const amount = kind === 'bank' ? item.balance : item.value;
    return h('div.inner', { key, style: 'padding: 16px 12px 16px 20px' }, h('div', { style: 'display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px' },
      h('span', { style: 'flex: 1 1 190px; min-width: 0' }, h('strong', { style: 'font-size: 18px' }, item.name), h('br'), h('span.soft.small', {}, item.operations ? `${count}, la dernière le ${Format.short(item.last_date.slice(0, 10))}` : kind === 'bank' ? 'Aucune opération' : 'Aucune transaction')),
      h('strong.nowrap', { class: amount < 0 ? 'minus' : '', style: 'font-size: 20px' }, Format.money(amount, item.currency)),
      h('span', { style: 'display: flex' }, Ui.iconButton(Icons.edit, `Renommer ${item.name}`, () => this.set({ action: { type: 'rename', kind, id: item.id, name: item.name, error: '' } })), Ui.iconButton(Icons.bin, `Supprimer ${item.name}`, () => this.set({ action: { type: 'delete', kind, id: item.id } }), 'red'))));
  }

  form(F, words) {
    const change = (name) => (e) => this.set({ form: { ...F, [name]: e.target.value, error: '' } });
    return h('form.inner', { onsubmit: (e) => this.create(e) }, h('h3', {}, words.button), Ui.field('Nom', h('input.input', { value: F.name, placeholder: words.example, created: (el) => el.focus(), oninput: change('name') }), { flex: '0 0 auto', dark: true }),
      h('div.row', { style: 'gap: 14px' }, Ui.field('Devise', h('select.input', { value: F.currency, onchange: change('currency') }, Format.currencies().map(([c, name]) => h('option', { value: c }, name))), { dark: true }), Ui.field(words.amount, h('input.input', { value: F.amount, inputmode: 'decimal', placeholder: '0,00', oninput: change('amount') }), { dark: true })),
      h('p.soft.small', {}, words.help), F.error && h('p.error', { role: 'alert' }, F.error), h('div.line', {}, h('button.btn.primary', { type: 'submit' }, 'Créer'), Ui.button('Annuler', () => this.set({ form: null }))));
  }
}
