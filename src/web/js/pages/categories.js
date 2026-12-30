class CategoriesPage extends Page {
  constructor(params) { super(params); this.state = { type: 'expense', id: null, name: '', sub: '', removing: null, moveTo: '' }; }

  /** Renomme quand on quitte le champ ou avec Entrée ; sinon remet l'ancien nom. */
  rename(method, args, old) {
    return {
      onkeydown: (e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = old; e.target.blur(); } },
      onchange: async (e) => {
        const field = e.target, name = field.value;
        if (name.trim() === old) return;
        const { ok } = await App.change(method, [...args, name], { done: 'Nom modifié.' });
        if (!ok) field.value = old;
      },
    };
  }

  async add() {
    const { ok, result } = await App.change('category_create', [this.state.name, this.state.type], { done: 'Catégorie ajoutée. Donnez-lui des sous-catégories.' });
    if (ok) this.set({ id: result, name: '' });
  }

  async addSub(category) {
    const { ok } = await App.change('sub_category_create', [category.id, this.state.sub], { done: 'Sous-catégorie ajoutée.' });
    if (ok) this.set({ sub: '' });
  }

  async remove() {
    const { category, child } = this.state.removing;
    const { ok } = await App.change('category_delete', [category.id, child ? child.id : null, Categories.number(this.state.moveTo)], { done: `« ${(child || category).name} » est supprimée.`, undo: true });
    if (ok) this.set({ removing: null, moveTo: '', ...(child ? {} : { id: null }) });
  }

  render() {
    const S = this.state, list = Categories.of(S.type), current = list.find((c) => c.id === S.id) || list[0];
    const count = (c) => c.children.reduce((sum, s) => sum + s.operations, 0), kind = S.type === 'expense' ? 'dépenses' : 'revenus';
    return [
      h('div.between.bottom', {}, h('div', {}, h('a', { href: '#operations', style: 'display: inline-flex; align-items: center; min-height: 44px' }, 'Retour aux opérations'), h('h1', {}, 'Catégories')),
        Ui.segments('Type', [['expense', 'Dépenses'], ['income', 'Revenus']], S.type, (type) => this.set({ type, id: null, removing: null }))),
      h('div.row', { style: 'gap: 24px; align-items: flex-start' },
        h('section.card.grow-2', { style: 'gap: 14px' }, h('h2', { style: 'font-size: 22px' }, `${Format.plural(list.length, 'catégorie')} de ${kind}`),
          h('div.stack', { style: 'gap: 8px' }, list.map((c) => h('button.pick', { key: c.id, type: 'button', 'aria-pressed': String(c === current), onclick: () => this.set({ id: c.id, removing: null, sub: '' }) }, h('strong', { style: 'font-size: 17px' }, c.name), h('br'), h('span.small', {}, `${Format.plural(c.children.length, 'sous-catégorie')}, ${Format.plural(count(c), 'opération')}`)))),
          h('div.inner', {}, Ui.field('Nouvelle catégorie', h('input.input', { value: S.name, placeholder: 'Par exemple : Animaux', oninput: this.bind('name'), onkeydown: (e) => { if (e.key === 'Enter') this.add(); } }), { flex: '0 0 auto', dark: true }), Ui.button('Ajouter la catégorie', () => this.add(), 'primary', { disabled: !S.name.trim() }))),
        current && this.detail(current, count(current)))];
  }

  detail(category, operations) {
    const S = this.state, removing = S.removing;
    return h('section.card.grow-3', { key: category.id, style: 'gap: 24px' },
      Ui.field('Nom de la catégorie', h('input.input', { value: category.name, style: 'min-height: 58px; font-size: 24px; font-weight: 700', ...this.rename('category_rename', [category.id], category.name) }), { flex: '0 0 auto', dark: true }),
      h('div.stack', {}, h('h3', {}, 'Sous-catégories'),
        category.children.map((child) => (removing && removing.child && removing.child.id === child.id ? this.confirm() : h('div.inner', { key: child.id, style: 'flex-direction: row; flex-wrap: wrap; align-items: center; padding: 10px 14px 10px 10px' },
          h('input.input', { value: child.name, 'aria-label': `Nom de ${child.name}`, style: 'flex: 2 1 200px; width: auto', ...this.rename('sub_category_rename', [category.id, child.id], child.name) }), h('span.soft', { style: 'flex: 1 1 110px' }, Format.plural(child.operations, 'opération')),
          h('button.btn', { type: 'button', style: 'background: transparent; color: var(--danger); padding: 0 10px; gap: 8px', onclick: () => this.set({ removing: { category, child }, moveTo: '' }) }, Icons.bin(), 'Retirer')))),
        !category.children.length && h('p.soft', {}, 'Ajoutez au moins une sous-catégorie pour pouvoir y ranger des opérations.'),
        h('div.row.bottom', { style: 'gap: 10px' }, Ui.field('Nouvelle sous-catégorie', h('input.input', { value: S.sub, oninput: this.bind('sub'), onkeydown: (e) => { if (e.key === 'Enter') this.addSub(category); } }), { flex: '1 1 240px', dark: true }), Ui.button('Ajouter', () => this.addSub(category), 'primary', { disabled: !S.sub.trim() }))),
      removing && !removing.child ? this.confirm() : h('div', {}, Ui.button('Supprimer la catégorie', () => this.set({ removing: { category, operations }, moveTo: '' }), 'warn')));
  }

  confirm() {
    const S = this.state, { category, child, operations } = S.removing, count = child ? child.operations : operations;
    const targets = Categories.of(category.type).map((c) => ({ ...c, children: c.children.filter((s) => (child ? s.id !== child.id : c.id !== category.id)) })).filter((c) => c.children.length);
    return h('div.inner.danger', { key: 'confirm', role: 'alertdialog', 'aria-label': 'Confirmer' }, h('strong', { style: 'font-size: 19px' }, `Supprimer « ${(child || category).name} » ?`),
      h('span', {}, count ? `${Format.plural(count, 'opération')} ${count > 1 ? 'y sont rangées' : 'y est rangée'}. ${count > 1 ? 'Elles ne seront pas effacées' : 'Elle ne sera pas effacée'}.` : 'Aucune opération n’y est rangée.'),
      count > 0 && Ui.field('Que faire de ces opérations ?', h('select.input', { value: S.moveTo, onchange: this.bind('moveTo') }, h('option', { value: '' }, 'Les remettre à classer'), targets.map((c) => h('optgroup', { label: c.name }, c.children.map((s) => h('option', { value: String(s.id) }, s.name))))), { flex: '0 0 auto', dark: true }),
      h('div.line', {}, Ui.button('Supprimer', () => this.remove(), 'danger'), Ui.button('Annuler', () => this.set({ removing: null }), 'white')));
  }
}
