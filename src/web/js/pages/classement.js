/** Règles qui rangent toutes seules les opérations importées. */
class RulesPage extends Page {
  constructor(params) { super(params); this.state = { index: 0, draft: null, removing: false }; }

  rules() { return App.data.settings.rules; }

  /** Conditions d'une règle ; les toutes premières n'en avaient qu'une, écrite directement dedans. */
  conditions(rule) { return rule.conditions || [rule]; }

  /** Copie modifiable d'une règle, un texte par ligne. Sans règle : une règle vide. */
  draft(rule) {
    if (!rule) return { conditions: [{ field: 'Libellé', operator: 'contient', text: '' }], target: '' };
    const category = Categories.all().find((c) => c.name === rule.target_category), child = category && category.children.find((s) => s.name === rule.target_subcategory);
    return { conditions: this.conditions(rule).map((c) => ({ field: c.field, operator: c.operator, text: (c.values || []).join('\n') })), target: child ? String(child.id) : '' };
  }

  select(index) { this.set({ index, draft: null, removing: false }); }
  change(changes) { this.set({ draft: { ...this.current(), ...changes } }); }
  changeCondition(i, changes) { this.change({ conditions: this.current().conditions.map((c, k) => (k === i ? { ...c, ...changes } : c)) }); }
  current() { return this.state.draft || this.draft(this.rules()[this.state.index]); }

  async save() {
    const D = this.current(), position = this.rules()[this.state.index] ? this.state.index : null, created = position === null;
    const conditions = D.conditions.map((c) => ({ field: c.field, operator: c.operator, values: c.text.split('\n') }));
    const { ok, result } = await App.change('rule_save', [position, conditions, Categories.number(D.target)]);
    if (!ok) return;
    this.select(created ? this.rules().length - 1 : position);
    App.say(`${created ? 'Règle ajoutée' : 'Règle modifiée'}. ${result ? `${Format.capital(Format.plural(result, 'opération'))} en attente ${result > 1 ? 'viennent' : 'vient'} d’être ${result > 1 ? 'classées' : 'classée'}.` : 'Elle servira aux prochains imports.'}`);
  }

  async remove() {
    const { ok } = await App.change('rule_delete', [this.state.index], { done: 'Règle supprimée. Les opérations déjà classées ne changent pas.', undo: true });
    if (ok) this.select(Math.max(0, this.state.index - 1));
  }

  summary(rule) {
    return this.conditions(rule).map((c, i) => {
      const values = c.values || [], more = values.length - 2;
      return `${i ? ' et ' : 'Si '}${c.field === 'Montant' ? 'le montant est' : `le ${c.field.toLowerCase()}`} ${c.operator === 'égal' ? 'égal à' : c.operator} ${values.slice(0, 2).map((v) => (c.field === 'Montant' ? v : `« ${v} »`)).join(' ou ')}${more > 0 ? ` ou ${Format.plural(more, 'autre')}` : ''}`;
    }).join('');
  }

  render() {
    const S = this.state, rules = this.rules(), adding = !rules[S.index];
    return [
      h('div', {}, h('a', { href: '#reglages', style: 'display: inline-flex; align-items: center; min-height: 44px' }, 'Retour aux réglages'), h('h1', {}, 'Classement automatique')),
      h('label.card', { style: 'flex-direction: row; align-items: center; justify-content: space-between' }, h('span', {}, h('strong', { style: 'font-size: 18px' }, 'Classer comme la dernière fois'), h('br'), h('span.soft', {}, 'Une opération au même libellé va dans la même catégorie. Les règles servent pour toutes les autres.')),
        h('input', { type: 'checkbox', checked: App.data.settings.smart, onchange: (e) => App.change('settings_save', [{ smart: e.target.checked }], { done: 'Réglage enregistré.' }) })),
      h('div.row', { style: 'gap: 24px; align-items: flex-start' },
        h('section.card.grow-2', { style: 'gap: 14px' }, h('h2', { style: 'font-size: 22px' }, rules.length ? Format.plural(rules.length, 'règle') : 'Aucune règle pour l’instant'),
          rules.length > 1 && h('p.soft.small', {}, 'Si plusieurs règles conviennent, la première de la liste l’emporte.'),
          rules.length > 0 && h('div.stack', { style: 'gap: 8px' }, rules.map((rule, i) => h('button.pick', { key: i, type: 'button', 'aria-pressed': String(i === S.index), onclick: () => this.select(i) }, h('strong', { style: 'font-size: 17px' }, rule.target_subcategory), h('br'), h('span.small', { style: 'overflow-wrap: anywhere' }, this.summary(rule))))),
          Ui.button('Ajouter une règle', () => this.select(rules.length), 'primary', { disabled: adding })),
        this.detail(adding))];
  }

  detail(adding) {
    const D = this.current(), S = this.state;
    return h('section.card.grow-3', { key: adding ? 'new' : 'rule' + S.index, style: 'gap: 20px' }, h('h2', {}, adding ? 'Nouvelle règle' : 'Modifier la règle'),
      D.conditions.map((c, i) => this.condition(c, i, D.conditions.length)),
      this.impossible(D) && h('p.error', {}, 'Un libellé ne peut pas être exactement deux textes à la fois : mettez-les dans la même condition, un par ligne.'),
      h('div', {}, Ui.button('Ajouter une condition', () => this.change({ conditions: [...D.conditions, { field: 'Montant', operator: 'égal', text: '' }] }))),
      Ui.field('Alors ranger dans', h('select.input', { value: D.target, onchange: (e) => this.change({ target: e.target.value }) }, Categories.options('Choisir une catégorie')), { flex: '0 0 auto', dark: true }),
      S.removing
        ? h('div.inner.danger', { role: 'alertdialog', 'aria-label': 'Confirmer' }, h('strong', { style: 'font-size: 19px' }, 'Supprimer cette règle ?'), h('span', {}, 'Les opérations déjà classées ne changent pas.'), h('div.line', {}, Ui.button('Supprimer', () => this.remove(), 'danger'), Ui.button('Annuler', () => this.set({ removing: false }), 'white')))
        : h('div.between', {}, Ui.button(adding ? 'Ajouter la règle' : 'Enregistrer', () => this.save(), 'primary', { disabled: !D.target || D.conditions.some((c) => !c.text.trim()) || !(adding || S.draft) }), !adding && Ui.button('Supprimer la règle', () => this.set({ removing: true }), 'warn')));
  }

  condition(c, i, count) {
    const amount = c.field === 'Montant', operators = amount ? ['égal', 'plus petit que', 'plus grand que'] : ['contient', 'commence par', 'termine par', 'est exactement'];
    const lines = c.text.split('\n').length;
    return h('div.inner', { key: 'c' + i }, h('div.row.bottom', { style: 'gap: 12px' },
      Ui.field(i ? 'Et si' : 'Si', Ui.select('Champ', [['Libellé', 'le libellé'], ['Libellé court', 'le libellé court'], ['Type d\'opération', 'le type d’opération'], ['Montant', 'le montant']], c.field, (field) => this.changeCondition(i, (field === 'Montant') === amount ? { field } : { field, operator: field === 'Montant' ? 'égal' : 'contient', text: '' }), {}), { dark: true }),
      Ui.field('Condition', Ui.select('Condition', operators.map((o) => [o, o === 'égal' ? 'égal à' : o]), c.operator, (operator) => this.changeCondition(i, { operator }), {}), { dark: true }),
      count > 1 && h('button.btn', { type: 'button', style: 'background: transparent; color: var(--danger); padding: 0 10px; gap: 8px', onclick: () => this.change({ conditions: this.current().conditions.filter((_, k) => k !== i) }) }, Icons.bin(), 'Retirer')),
    amount
      ? Ui.field('Montant', h('input.input', { value: c.text, placeholder: '−12,99 pour une dépense', oninput: (e) => this.changeCondition(i, { text: e.target.value }) }), { flex: '0 0 auto', dark: true })
      : Ui.field('Texte à reconnaître, un par ligne', h('textarea.input', { value: c.text, rows: String(Math.min(8, Math.max(2, lines))), style: 'min-height: 76px', placeholder: 'SNCF\nTRAINLINE', oninput: (e) => this.changeCondition(i, { text: e.target.value }) }), { flex: '0 0 auto', dark: true }));
  }

  /** Vrai si deux conditions « est exactement » se contredisent : la règle ne servirait jamais. */
  impossible(D) {
    const exact = D.conditions.filter((c) => c.operator === 'est exactement' && c.text.trim()).map((c) => ({ field: c.field, texts: c.text.toLowerCase().split('\n').map((t) => t.trim()).filter(Boolean) }));
    return exact.some((a, i) => exact.slice(i + 1).some((b) => a.field === b.field && !a.texts.some((t) => b.texts.includes(t))));
  }
}
