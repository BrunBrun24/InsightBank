/* Éléments communs à toutes les pages. */

/** Une page : `load` va chercher les données, `render` décrit l'affichage, `set` change l'état. */
class Page {
  constructor(params) { this.params = params; this.state = {}; }
  async load() {}
  set(changes) { Object.assign(this.state, changes); App.draw(); }
  /** Gestionnaire pour un champ : copie sa valeur dans l'état. */
  bind(name, extra) { return (event) => this.set({ [name]: event.target.value, ...extra }); }
}

const Icons = {
  svg: (paths, size = 22, width = 2) => h('span', { style: `display:grid;flex:0 0 ${size}px`, html: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>` }),
  edit: () => Icons.svg('<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>'),
  bin: () => Icons.svg('<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v5M14 11v5"/>'),
  clip: () => Icons.svg('<path d="M20 11l-8 8a5 5 0 0 1-7-7l8-8a3.5 3.5 0 0 1 5 5l-8 8a2 2 0 0 1-3-3l7-7"/>', 17, 2.2),
  down: () => Icons.svg('<path d="M6 9l6 6 6-6"/>', 20, 2.4),
  list: () => Icons.svg('<path d="M5 7h14M5 12h14M5 17h9"/>', 32, 2.6),
  expand: () => Icons.svg('<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>'),
  shrink: () => Icons.svg('<path d="M4 9h5V4M20 9h-5V4M4 15h5v5M20 15h-5v5"/>'),
  bars: () => Icons.svg('<path d="M6 19v-6M12 19V5M18 19v-9"/>', 32, 2.6),
  curve: () => Icons.svg('<path d="M4 17l5-6 4 3 7-8M15 6h5v5"/>', 32, 2.6),
};

const Ui = {
  tiles(label, items) {
    if (Api.report) return null;
    return h('nav.tiles', { 'aria-label': label }, items.map(([icon, title, text, route, current]) => h('a.tile', { href: '#' + route, 'aria-current': current ? 'page' : null },
      h('span.icon', {}, icon()), h('span', {}, h('strong', {}, title), text))));
  },
  bankTiles: (current) => Ui.tiles('Choisir une page de la banque', [
    [Icons.bars, 'Graphiques', 'Comprendre vos revenus et vos dépenses', 'banque', current === 'charts'],
    [Icons.list, 'Opérations', 'Voir, classer et ajouter', 'operations', current === 'list']]),
  stockTiles: (current) => Ui.tiles('Choisir une page de la bourse', [
    [Icons.bars, 'Graphiques', 'Suivre votre portefeuille', 'bourse', current === 'charts'],
    [Icons.curve, 'Titre par titre', 'Comparer vos placements', 'titres', current === 'titles'],
    [Icons.list, 'Opérations', 'Achats, ventes, dividendes', 'bourse-operations', current === 'list']]),

  button: (text, onclick, kind = '', props = {}) => h('button.btn', { type: 'button', class: kind, onclick, ...props }, text),
  link: (text, route, kind = '') => h('a.btn', { href: '#' + route, class: kind }, text),
  iconButton: (icon, label, onclick, kind = '') => h('button.icon-btn', { type: 'button', class: kind, 'aria-label': label, title: label, onclick }, icon()),

  /** Choix entre quelques boutons côte à côte. */
  segments: (label, options, value, onchange) => h('div.seg', { role: 'group', 'aria-label': label },
    options.map(([key, text]) => h('button', { type: 'button', 'aria-pressed': String(key === value), onclick: () => onchange(key) }, text))),

  select: (label, options, value, onchange, props = { class: 'round' }) => h('select.input', { 'aria-label': label, value: String(value), onchange: (e) => onchange(options.find(([key]) => String(key) === e.target.value)[0]), ...props },
    options.map(([key, text]) => h('option', { value: String(key) }, text))),

  field: (label, control, { flex = '1 1 180px', dark = false } = {}) => h('label.field', { class: dark ? 'dark' : '', style: `flex: ${flex}` }, label, control),

  /** Carte avec un titre. `full` ajoute un bouton pour l'agrandir à toute la fenêtre. */
  card(title, { sub, controls, flex, kind, full = false } = {}, ...body) {
    const open = full && App.full === title;
    return h('section.card', { class: [kind, open && 'full'].filter(Boolean).join(' '), style: flex ? `flex: ${flex}` : null, role: open ? 'dialog' : null, 'aria-label': open ? title : null },
      h('div.card-head', {}, h('div.between', {}, h('div', {}, h('h2', {}, title), sub && h('p.soft.small', { style: 'margin-top: 4px' }, sub)), controls && h('div.line', {}, controls)),
        full && Ui.iconButton(open ? Icons.shrink : Icons.expand, open ? 'Quitter le plein écran' : 'Plein écran', () => App.expand(open ? null : title), 'expand')), body);
  },

  /** Zone de dépôt de fichiers : clic ou glisser-déposer. */
  drop: (title, hint, onfiles, { multiple = true, accept, tall = false } = {}) => h('label.drop', {
    style: tall ? 'min-height: 180px; font-size: 18px' : null,
    ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add('over'); },
    ondragleave: (e) => e.currentTarget.classList.remove('over'),
    ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove('over'); if (e.dataTransfer.files.length) onfiles([...e.dataTransfer.files]); },
  }, h('input', { type: 'file', multiple, accept, onchange: (e) => { const files = [...e.target.files]; e.target.value = ''; if (files.length) onfiles(files); } }), title, hint && h('span.soft', { style: 'font-size: 16px; font-weight: 400' }, hint)),

  empty: (title, text, ...actions) => h('div.empty', {}, h('h2', {}, title), text && h('p.soft', {}, text), h('div.line', {}, actions)),

  /** Pastilles des fichiers joints. */
  fileChips: (files, onopen, ondelete) => files.map((file) => h('span.tag', { style: 'display: inline-flex; align-items: center; gap: 8px; padding-right: 6px' },
    onopen ? h('button.link', { type: 'button', style: 'min-height: 32px', onclick: () => onopen(file) }, file.name) : file.name,
    h('button.icon-btn', { type: 'button', style: 'width: 32px; height: 32px; flex-basis: 32px', 'aria-label': `Retirer ${file.name}`, title: 'Retirer', onclick: () => ondelete(file) }, '✕'))),
};

/**
 * Menu déroulant avec recherche, rangé par groupes.
 *
 * `groups` : [{ id, name, children: [{ id, name, hint }] }]. Si `whole` est vrai, un groupe entier peut être choisi.
 * `extra` : choix placés au-dessus, [{ id, name, hint }].
 */
class Picker {
  constructor(page, { label, placeholder, whole = false, footer = null, onsearch = null }) {
    Object.assign(this, { page, label, placeholder, whole, footer, onsearch, open: false, query: '' });
  }

  toggle(open) { this.open = open; this.query = ''; if (this.onsearch) this.onsearch(''); App.draw(); }

  render({ groups, extra = [], text, onpick, flex = '1 1 180px', dark = false }) {
    const query = Format.plain(this.query.trim());
    const matches = (name) => Format.plain(name).includes(query);
    const pick = (id) => { this.toggle(false); onpick(id); };
    const shown = groups.map((group) => {
      const all = matches(group.name);
      return { ...group, all, children: group.children.filter((child) => all || child.always || matches(child.name) || matches(child.hint || '')) };
    }).filter((group) => group.children.length || (group.all && this.whole));
    const option = (item, kind, current) => h('button', { type: 'button', class: kind, 'aria-current': String(item.id === current), onclick: () => pick(item.id) }, h('span', {}, item.name), item.hint && h('span.soft.small', {}, item.hint));
    const first = shown[0] && (this.whole && shown[0].all ? shown[0] : shown[0].children[0]);

    return h('div.field.picker', { class: dark ? 'dark' : '', style: `flex: ${flex}` }, h('span', {}, this.label),
      h('button.input', { type: 'button', 'aria-haspopup': 'true', 'aria-expanded': String(this.open), 'aria-label': `${this.label} : ${text}`, onclick: () => this.toggle(!this.open) }, h('span', {}, text), Icons.down()),
      this.open && h('button.veil', { type: 'button', tabindex: '-1', 'aria-label': 'Fermer la liste', onclick: () => this.toggle(false) }),
      this.open && h('div.panel', {},
        h('input.input', {
          value: this.query, placeholder: this.placeholder, 'aria-label': this.placeholder, created: (el) => el.focus(),
          oninput: (e) => { this.query = e.target.value; if (this.onsearch) this.onsearch(this.query); App.draw(); },
          onkeydown: (e) => { if (e.key === 'Escape') this.toggle(false); if (e.key === 'Enter') { e.preventDefault(); if (query && first) pick(first.id); } },
        }),
        h('div.options', {},
          !query && extra.map((item) => option(item, '', this.current)),
          shown.map((group) => [
            this.whole ? option({ ...group, hint: 'tout afficher' }, 'head', this.current) : h('div.title', {}, group.name),
            group.children.map((child) => option(child, 'sub', this.current))]),
          !shown.length && h('p.soft', { style: 'padding: 14px 12px' }, this.message || 'Rien ne correspond.')),
        this.footer && h('a', { href: '#' + this.footer[1], style: 'padding: 8px 12px; font-size: 15px' }, this.footer[0])));
  }
}

/* Catégories, telles que les pages en ont besoin. */
const Categories = {
  all: () => App.data.categories,
  of: (type) => App.data.categories.filter((c) => c.type === type),
  find(subId) {
    for (const category of App.data.categories) for (const child of category.children) if (child.id === subId) return { category, child };
    return null;
  },
  /** Options d'une liste déroulante simple. */
  options: (first = 'À classer') => [first !== null && h('option', { value: '' }, first), App.data.categories.map((c) => h('optgroup', { label: c.name }, c.children.map((s) => h('option', { value: String(s.id) }, s.name))))],
  number: (text) => (text === '' ? null : Number(text)),
};
