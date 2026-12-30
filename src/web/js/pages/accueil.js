class HomePage extends Page {
  async load() {
    [this.operations, this.wealth, this.chart, this.stock] = await Promise.all(['operations', 'wealth_chart', 'bank_chart', 'stock_chart'].map((m) => (m === 'stock_chart' ? Api.call(m, null) : Api.call(m))));
  }

  /** Dernier mois qui contient des opérations. */
  month() {
    const last = this.chart.rows.reduce((best, [, , , , year, month]) => Math.max(best, year * 12 + month - 1), 0);
    const [year, month] = [Math.floor(last / 12), (last % 12) + 1];
    const totals = { income: 0, expense: 0 }, byCategory = new Map();
    for (const [, type, category, , y, m, amount] of this.chart.rows) {
      if (y !== year || m !== month) continue;
      totals[type] += amount;
      if (type === 'expense') byCategory.set(category, (byCategory.get(category) || 0) + amount);
    }
    const names = Object.fromEntries(Categories.all().map((c) => [c.id, c.name]));
    const top = [...byCategory].map(([id, amount]) => ({ name: names[id] || 'À classer', amount })).filter((c) => c.amount > 0).sort((a, b) => b.amount - a.amount).slice(0, 6);
    return { name: Format.month(`${year}-${String(month).padStart(2, '0')}-15`), ...totals, saved: totals.income - totals.expense, top };
  }

  render() {
    const { accounts, portfolios, today } = App.data;
    if (!accounts.length && !portfolios.length) {
      return [h('h1', {}, 'Bienvenue dans InsightBank.'), Ui.empty('Commencez par créer un compte', 'Ensuite, importez un relevé de votre banque ou saisissez vos opérations. Tout reste sur cet ordinateur.', Ui.link('Créer un compte', 'comptes', 'primary'), Ui.link('Restaurer une sauvegarde', 'reglages'))];
    }
    const currency = App.data.settings.currency;
    if (!this.chart.rows.length) return [h('h1', {}, 'Vos comptes sont prêts.'), this.cards(currency), Ui.empty('Aucune opération pour l’instant', null, Ui.link('Importer un relevé', 'importer', 'primary'), Ui.link('Ajouter une opération', 'ajouter'))];

    const month = this.month(), saved = Math.round(month.saved);
    const title = saved >= 0 ? `En ${month.name}, vous avez mis ${Format.round(saved, currency)} de côté.` : `En ${month.name}, vous avez dépensé ${Format.round(-saved, currency)} de plus que vos revenus.`;
    const figure = (label, value, kind) => h('div', { style: 'flex: 1 1 110px' }, label, h('br'), h('strong', { class: kind, style: 'font-size: 28px; font-weight: 700; letter-spacing: -.02em' }, value));
    const days = [...new Set(this.operations.map((o) => o.date))].slice(0, 4);
    const todo = this.operations.filter((o) => !o.sub_category_id).length;
    const max = month.top.length ? month.top[0].amount : 1;

    return [h('h1', {}, title), this.cards(currency), h('div.row', {},
      h('section.card.grow', {}, h('h2', {}, Format.capital(month.name)),
        h('div.row', { style: 'gap: 12px 20px' }, figure('Reçu', Format.round(month.income, currency, { sign: true }), 'plus'), figure('Dépensé', Format.round(-month.expense, currency), 'minus'), figure('Mis de côté', Format.round(month.saved, currency, { sign: true }), Format.sign(month.saved))),
        h('div.stack', { style: 'gap: 16px; padding-top: 8px' }, month.top.map((c, i) => h('div', { style: 'display: flex; align-items: center; gap: 12px' },
          h('span', { style: 'flex: 0 1 200px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap', title: c.name }, c.name),
          h('span', { style: 'flex: 1' }, h('span.bar', { style: `display: block; width: ${Math.max(2, (c.amount / max) * 100)}%; opacity: ${1 - i * 0.12}` })),
          h('strong', { style: 'flex: 0 0 76px; text-align: right' }, Format.round(c.amount, currency))))),
        h('a.btn.primary.wide', { href: '#banque', style: 'margin-top: auto' }, 'Voir les graphiques')),
      h('section.card.grow', { style: 'gap: 14px' }, h('h2', {}, 'Derniers jours'),
        days.map((day) => {
          const list = this.operations.filter((o) => o.date === day);
          return h('div.stack', { style: 'gap: 6px' }, h('span.soft', { style: 'font-weight: 600' }, Format.day(day, today)), list.slice(0, 2).map((o) => this.line(o)), list.length > 2 && h('span.soft.small', {}, `et ${Format.plural(list.length - 2, 'autre')}`));
        }),
        h('div.row', { style: 'gap: 10px; margin-top: auto' }, h('a.btn.primary', { href: '#operations', style: 'flex: 1 1 200px' }, 'Toutes les opérations'),
          todo > 0 && h('a.btn', { href: '#operations?categorie=aucune', style: 'flex: 1 1 200px' }, `${Format.plural(todo, 'opération')} à classer`))))];
  }

  line(operation) {
    const found = Categories.find(operation.sub_category_id), account = App.data.accounts.find((a) => a.id === operation.account_id);
    return h('div.inner', { style: 'flex-direction: row; align-items: center; justify-content: space-between; min-height: 58px; padding: 8px 18px; border-radius: 18px' },
      h('span', { style: 'min-width: 0; overflow-wrap: anywhere' }, h('strong', {}, operation.label), h('br'), h('span.soft.small', {}, found ? found.category.name : 'À classer')),
      h('strong.nowrap', { class: Format.sign(operation.amount), style: 'font-size: 18px' }, Format.money(operation.amount, account.currency, { sign: true })));
  }

  cards(currency) {
    const { accounts } = App.data, wealth = this.wealth, stock = this.stock;
    const converted = (name) => (wealth && wealth.accounts.find((a) => a.name === name) || { amount: 0 }).amount;
    const bank = accounts.reduce((sum, a) => sum + converted(a.name), 0);
    const top = 'font-size: 20px; font-weight: 600', card = 'flex: 1 1 320px; min-height: 260px; gap: 6px';
    const since = wealth ? wealth.since_january : 0, before = wealth ? wealth.total.at(-1) - since : 0;
    return h('div.row', {},
      h('a.card.main', { href: '#banque', style: card }, h('span', { style: top }, 'Banque'), h('span.big', {}, Format.money(bank, currency)),
        h('span', { style: 'margin-top: auto' }, accounts.slice(0, 3).map((a, i) => h('span', { style: `display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; ${i ? 'border-top: 1px solid #7F7BE3' : ''}` }, h('span', {}, a.name), h('strong.nowrap', {}, Format.money(a.balance, a.currency)))))),
      h('a.card.mint', { href: '#bourse', style: card }, h('span', { style: top }, 'Bourse'), h('span.big', {}, Format.money(stock ? stock.summary.value : 0, currency)),
        stock ? [h('span', {}, h('strong', { class: Format.sign(stock.summary.gain) }, Format.money(stock.summary.gain, currency, { sign: true })), ' de plus-value, soit ', h('strong', { class: Format.sign(stock.summary.gain) }, Format.percent(stock.summary.gain_pct))),
          Charts.box(100, (el) => Charts.spark(el, stock, 'Bourse', Charts.DEEP), 'spark')] : h('span', {}, 'Aucun titre pour l’instant')),
      h('a.card.yellow', { href: '#patrimoine', style: card }, h('span', { style: top }, 'Patrimoine'), h('span.big', {}, Format.money(wealth ? wealth.total.at(-1) : 0, currency)),
        wealth && [h('span', {}, h('strong', { class: Format.sign(since) }, Format.round(since, currency, { sign: true })), before > 0 && [', soit ', h('strong', { class: Format.sign(since) }, Format.percent(since / before * 100))], ' depuis janvier'),
          Charts.box(84, (el) => Charts.spark(el, wealth, 'Patrimoine', Charts.INK, '#F2C243'), 'sparkWealth'),
          h('span.small', { style: 'display: flex; justify-content: space-between' }, h('span', {}, 'Janvier'), h('span', {}, 'Aujourd’hui'))]));
  }
}
