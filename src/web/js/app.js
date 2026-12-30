/* Application : adresse, chargement, en-tête et messages. */
const App = {
  data: null, page: null, route: '', loading: true, toast: null, refreshing: false, full: null, section: '', lock: null,

  routes: {
    accueil: [HomePage, 'accueil'],
    banque: [BankChartsPage, 'banque'],
    operations: [OperationsPage, 'banque'],
    ajouter: [AddOperationPage, 'banque'],
    importer: [ImportPage, 'banque', { kind: 'bank' }],
    categories: [CategoriesPage, 'reglages'],
    classement: [RulesPage, 'reglages'],
    bourse: [StockChartsPage, 'bourse'],
    titres: [TitlesPage, 'bourse'],
    'bourse-operations': [StockOperationsPage, 'bourse'],
    'bourse-ajouter': [AddTransactionPage, 'bourse'],
    'bourse-importer': [ImportPage, 'bourse', { kind: 'stock' }],
    patrimoine: [WealthPage, 'patrimoine'],
    bilans: [ReportsPage, 'bilans'],
    comptes: [AccountsPage, 'comptes'],
    reglages: [SettingsPage, 'reglages'],
  },

  async start() {
    try {
      App.progress(30, 'Ouverture de vos comptes…');
      await Api.ready();
      if (Api.report) location.replace('#' + Api.report.route);
      else if (location.hash.includes('jeton=')) history.replaceState(null, '', '#accueil');
      if (!Api.report && await Api.call('lock_state')) await App.unlock();
      App.data = await Api.call('state');
      App.progress(85, 'Préparation de l’accueil…');
      window.addEventListener('hashchange', App.open);
      await App.open();
      if (!Api.report) {
        App.refreshPrices(false);
        App.autoBackup();
        setInterval(App.autoBackup, 36e5); // l'application peut rester ouverte plusieurs jours
      }
    } catch (error) { App.loading = false; App.say(error.message, { bad: true }); }
    App.progress(100);
  },

  /** Demande le mot de passe, et n'en sort que quand il est bon. */
  unlock() {
    App.progress(100);
    return new Promise((done) => { App.lock = { value: '', error: '', busy: false, done }; App.draw(); });
  },

  async tryUnlock() {
    const L = App.lock;
    if (!L.value || L.busy) return;
    Object.assign(L, { busy: true, error: '' }); App.draw();
    try { await Api.call('unlock', L.value); L.opening = true; L.done(); } catch (error) { Object.assign(L, { value: '', error: error.message, busy: false }); }
    App.draw();
    if (!L.opening) document.querySelector('.lock input').focus();
  },

  lockScreen() {
    const L = App.lock;
    return h('div.lock', {}, h('div.brand', {}, 'InsightBank'),
      h('div.card', {}, Ui.field('Mot de passe', h('input.input', { type: 'password', autocomplete: 'current-password', value: L.value, disabled: L.busy, created: (el) => requestAnimationFrame(() => el.focus()), oninput: (e) => { L.value = e.target.value; App.draw(); }, onkeydown: (e) => { if (e.key === 'Enter') App.tryUnlock(); } }), { flex: '0 0 auto', dark: true }),
        L.error && h('p.error', { role: 'alert' }, L.error),
        Ui.button(L.busy ? 'Ouverture…' : 'Ouvrir', App.tryUnlock, 'primary large', { disabled: L.busy || !L.value })));
  },

  /** Sauvegarde de la semaine, si elle est due. Un échec n'est signalé qu'une fois. */
  async autoBackup() {
    try {
      const name = await Api.call('autobackup_run');
      if (!name) return;
      App.backupFailed = false;
      App.data = await Api.call('state');
      App.say('La sauvegarde de la semaine est faite.');
    } catch (error) { if (!App.backupFailed) App.say(error.message, { bad: true }); App.backupFailed = true; }
  },

  /** Barre de chargement du démarrage. Elle avance doucement vers `goal`, puis disparaît à 100. */
  progress(goal, text) {
    const splash = document.getElementById('splash');
    if (!splash) return;
    if (Api.report) { splash.remove(); return; }
    splash.setAttribute('aria-valuenow', goal);
    splash.querySelector('.track span').style.width = goal + '%';
    if (text) splash.querySelector('p').textContent = text;
    if (goal === 100) { splash.classList.add('done'); setTimeout(() => splash.remove(), 350); }
  },

  /** Attend que l'écran ait vraiment été redessiné. */
  painted: () => Promise.race([new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))), new Promise((done) => setTimeout(done, 200))]),

  /** Assombrit l'écran pendant `work`, jusqu'à ce que les graphiques soient dessinés. */
  async busy(work) {
    const turn = (App.turn = (App.turn || 0) + 1);
    document.body.classList.add('busy');
    await App.painted();
    try { await work(); await App.painted(); } finally { if (turn === App.turn) document.body.classList.remove('busy'); }
  },

  async open() {
    const [name, query] = (location.hash.slice(1) || 'accueil').split('?');
    const [PageClass, section, extra] = App.routes[name] || App.routes.accueil;
    const page = new PageClass({ ...Object.fromEntries(new URLSearchParams(query)), ...extra });
    const serial = (App.serial = (App.serial || 0) + 1);
    if (!App.loading) { App.section = section; App.draw(); } // le menu répond tout de suite
    await (App.loading ? App.show(page, name, section, serial) : App.busy(() => App.show(page, name, section, serial)));
  },

  async show(page, name, section, serial) {
    try { await page.load(); } catch (error) { App.say(error.message, { bad: true }); }
    if (serial !== App.serial) return; // une autre page a été demandée entre-temps
    Object.assign(App, { page, section, full: null, loading: false, route: `${name}-${serial}` });
    if (App.toast && !App.toast.keep) App.toast = null;
    if (App.toast) App.toast.keep = false;
    window.scrollTo(0, 0);
    App.draw();
  },

  go(route) { if (location.hash === '#' + route) App.open(); else location.hash = route; },

  /** Recharge les données après un changement, sans perdre l'état de la page. */
  async reload() { Api.kept.clear(); App.data = await Api.call('state'); await App.page.load(); App.draw(); },

  /**
   * Demande une modification à l'application, puis recharge.
   * `done` : message affiché ; `undo` : propose d'annuler.
   */
  async change(method, args, { done, undo = false, reload = true } = {}) {
    try {
      const result = await Api.call(method, ...args);
      if (done) App.say(typeof done === 'function' ? done(result) : done, { undo });
      if (reload) await App.reload();
      return { ok: true, result };
    } catch (error) { App.say(error.message, { bad: true }); return { ok: false, error: error.message }; }
  },

  /** Agrandit une carte à toute la fenêtre, ou la remet à sa place (null). */
  expand(title) { App.full = title; App.draw(); },

  say(text, options = {}) {
    clearTimeout(App.timer);
    App.toast = { text, ...options };
    if (!App.data) { App.draw(); return; } // l'ouverture a échoué : le message reste
    App.timer = setTimeout(() => { App.toast = null; App.draw(); }, options.bad || options.undo ? 12000 : 5000);
    App.draw();
  },

  async undo() { await App.change('undo', [], { done: 'C’est annulé, tout est revenu.' }); },

  async refreshPrices(loud) {
    if (App.refreshing || !App.data.portfolios.length && !loud) return;
    App.refreshing = true; App.draw();
    try {
      await Api.call('refresh_start');
      let status;
      do { await new Promise((r) => setTimeout(r, 1000)); status = await Api.call('refresh_status'); } while (status.running);
      App.refreshing = false;
      await App.reload();
      if (loud) App.say(status.failed.length ? 'Certains cours n’ont pas pu être mis à jour. Vérifiez votre connexion Internet.' : 'Les cours sont à jour.', { bad: status.failed.length > 0 });
    } catch (error) { App.refreshing = false; App.say(error.message, { bad: true }); }
  },

  header() {
    if (Api.report) return h('header.top', {}, h('div.brand', {}, 'InsightBank'), h('span.soft', {}, 'Bilan du ' + Format.short(App.data.today)));
    const link = ([route, text]) => h('a', { href: '#' + route, 'aria-current': App.section === route ? 'page' : null }, text);
    return h('header.top', {}, h('div.brand', {}, 'InsightBank'),
      h('nav.menu', { 'aria-label': 'Menu principal' }, [['accueil', 'Accueil'], ['banque', 'Banque'], ['bourse', 'Bourse'], ['patrimoine', 'Patrimoine'], ['bilans', 'Rapports'], ['comptes', 'Comptes']].map(link)),
      link(['reglages', 'Réglages']));
  },

  draw() {
    if (!App.data && App.lock && !App.toast) return renderInto(document.getElementById('app'), App.lockScreen());
    if (!App.data) return renderInto(document.getElementById('app'), h('div.page', {}, h('p.loading', {}, App.toast ? App.toast.text : 'Ouverture de vos comptes…')));
    const toast = App.toast;
    renderInto(document.getElementById('app'), h('div', {},
      h('div.page', {}, App.header(), App.loading ? h('p.loading', {}, 'Chargement…') : h('main.stack', { key: App.route, style: 'gap: 26px' }, App.page.render())),
      toast && h('div.toast', { key: 'toast', class: toast.bad ? 'bad' : '', role: toast.bad ? 'alert' : 'status' }, h('span', {}, toast.text),
        toast.undo && h('button.btn.white', { type: 'button', onclick: App.undo }, 'Annuler'),
        h('button.icon-btn', { type: 'button', 'aria-label': 'Fermer', onclick: () => { App.toast = null; App.draw(); } }, '✕'))));
  },
};

window.addEventListener('keydown', (event) => { if (event.key === 'Escape' && App.full) App.expand(null); });
App.start();
