class SettingsPage extends Page {
  constructor(params) { super(params); this.state = { restoring: null, progress: null, secret: null, form: null, now: '', next: '', again: '', wanted: false, busy: '' }; }

  save(changes) { return App.change('settings_save', [changes], { done: 'Réglage enregistré.' }); }

  async backup() {
    const { ok, result } = await App.change('backup_export', [], { reload: false });
    if (ok && result) { App.say(`« ${result} » est enregistré. Gardez-en une copie ailleurs, sur une clé USB par exemple.`); }
  }

  // ---- mot de passe

  open(form, wanted = false) {
    this.set({ form, wanted, now: '', next: '', again: '' });
    if (form) document.querySelector('#password input').focus(); // la carte peut être plus haut que le bouton
  }

  async savePassword() {
    const S = this.state, had = App.data.settings.password;
    if (S.next !== S.again) { App.say('Les deux mots de passe ne sont pas identiques.', { bad: true }); return; }
    const { ok } = await App.change('password_save', [S.next, S.now], { done: had ? 'Mot de passe changé. Vos anciennes sauvegardes gardent l’ancien.' : 'Mot de passe enregistré. Il sera demandé à chaque ouverture.' });
    if (!ok) return;
    const wanted = S.wanted;
    this.open(null);
    if (wanted) this.startAuto();
  }

  async removePassword() {
    const { ok } = await App.change('password_remove', [this.state.now], { done: 'Le mot de passe n’est plus demandé.' });
    if (ok) this.open(null);
  }

  async startAuto() {
    this.set({ busy: 'Choisissez un dossier, puis patientez pendant la première sauvegarde…' });
    const { ok, result } = await App.change('autobackup_start', []);
    this.set({ busy: '' });
    if (ok && result) App.say('Sauvegarde automatique activée. La première est faite.');
  }

  passwordCard() {
    const S = this.state, { password, autobackup } = App.data.settings;
    const field = (label, name, submit) => Ui.field(label, h('input.input', { type: 'password', autocomplete: 'off', value: S[name], oninput: this.bind(name), onkeydown: (e) => { if (e.key === 'Enter') submit(); } }), { flex: '0 0 auto', dark: true });
    const save = () => this.savePassword(), remove = () => this.removePassword();
    let body;
    if (S.form === 'save') {
      body = [S.wanted && h('p', {}, 'La sauvegarde automatique a besoin d’un mot de passe. Il chiffrera vos données et vos sauvegardes.'), password && field('Mot de passe actuel', 'now', save), field(password ? 'Nouveau mot de passe' : 'Mot de passe, 8 caractères au moins', 'next', save), field('Le même, encore une fois', 'again', save),
        h('p', { style: 'font-weight: 600' }, 'Notez-le ailleurs que sur cet ordinateur. Si vous l’oubliez, vos données et vos sauvegardes sont perdues : personne ne pourra les ouvrir.'),
        h('div.line', {}, Ui.button('Enregistrer', save, 'primary', { disabled: S.next.length < 8 || !S.again || (password && !S.now) }), Ui.button('Annuler', () => this.open(null)))];
    } else if (S.form === 'remove') {
      body = [h('p', {}, `L’application s’ouvrira sans rien demander, et vos données ne seront plus chiffrées.${autobackup ? ' La sauvegarde automatique s’arrêtera aussi.' : ''}`), field('Mot de passe actuel', 'now', remove), h('div.line', {}, Ui.button('Désactiver', remove, 'danger', { disabled: !S.now }), Ui.button('Annuler', () => this.open(null)))];
    } else if (password) {
      body = [h('p.soft', {}, 'Il est demandé à chaque ouverture. Vos données et vos sauvegardes sont chiffrées.'), h('div.line', {}, Ui.button('Changer', () => this.open('save')), Ui.button('Désactiver', () => this.open('remove')))];
    } else body = [h('p.soft', {}, 'Demander un mot de passe à chaque ouverture, et chiffrer vos données et vos sauvegardes.'), h('div', {}, Ui.button('Activer', () => this.open('save')))];
    return h('section.card.grow', { key: 'password', id: 'password' }, h('h2', {}, 'Mot de passe'), body);
  }

  autoSection() {
    const S = this.state, { password, autobackup } = App.data.settings;
    if (S.busy) return h('p', { role: 'status', style: 'font-weight: 600' }, S.busy);
    if (!autobackup) return h('div.between', {}, h('span', { style: 'flex: 1 1 300px' }, h('strong', {}, 'Sauvegarde automatique'), h('br'), 'Une par semaine, dans le dossier de votre choix, protégée par votre mot de passe.'), Ui.button('Activer', () => (password ? this.startAuto() : this.open('save', true)), 'white'));
    return h('div.between', {}, h('span', { style: 'flex: 1 1 300px; min-width: 0; overflow-wrap: anywhere' }, h('strong', {}, 'Sauvegarde automatique, une par semaine'), h('br'), `La dernière date du ${Format.short(autobackup.last.slice(0, 10))}. Les 10 plus récentes sont gardées dans ${autobackup.folder}`, h('br'), 'Pour en reprendre une, utilisez Restaurer : l’Explorateur Windows ne sait pas les extraire.'),
      h('span.line', {}, Ui.button('Changer de dossier', () => this.startAuto(), 'white'), Ui.button('Arrêter', () => App.change('autobackup_stop', [], { done: 'Sauvegarde automatique arrêtée. Les fichiers déjà faits restent dans leur dossier.' }), 'white')));
  }

  async restore() {
    const file = this.state.restoring;
    const size = 3 * 1024 * 1024;
    this.set({ restoring: null, progress: 0 });
    try {
      for (let start = 0; start === 0 || start < file.size; start += size) {
        await Api.call('backup_part', await Api.read(file.slice(start, start + size), file.name), start === 0);
        this.set({ progress: Math.min(1, (start + size) / file.size) });
      }
      await this.finishRestore(null);
    } catch (error) { App.say(error.message, { bad: true }); }
    this.set({ progress: null });
  }

  /** Le fichier est lu : le restaure, ou demande son mot de passe si ce n'est pas celui de l'application. */
  async finishRestore(password) {
    if (!await Api.call('backup_import', password)) { this.set({ secret: '' }); return; }
    this.set({ secret: null });
    await App.reload();
    App.say('Vos données sont restaurées.');
  }

  async restoreWith() {
    this.set({ progress: 1 });
    try { await this.finishRestore(this.state.secret); } catch (error) { App.say(error.message, { bad: true }); this.state.secret = ''; }
    this.set({ progress: null });
  }

  render() {
    const { settings, benchmarks, version } = App.data, S = this.state;
    return [h('h1', {}, 'Réglages'),
      h('div.row', {}, h('section.card.grow', {}, h('h2', {}, 'Catégories'), h('div.chips', {}, Categories.all().slice(0, 12).map((c) => h('span.tag', { key: c.id, style: 'padding: 10px 16px' }, c.name))), h('p.soft', {}, 'Renommez vos catégories, ajoutez-en ou réorganisez vos sous-catégories.'), h('div', {}, Ui.link('Gérer les catégories', 'categories'))),
        h('section.card.grow', {}, h('h2', {}, 'Classement automatique'), h('div.chips', {}, h('span.tag', { style: 'padding: 10px 16px' }, settings.rules.length ? Format.plural(settings.rules.length, 'règle') : 'Aucune règle'), h('span.tag', { style: 'padding: 10px 16px' }, settings.smart ? 'Classer comme la dernière fois' : 'Sans tenir compte de la dernière fois')),
          h('p.soft', {}, 'Dites où ranger les opérations qui reviennent souvent. Elles seront classées toutes seules à chaque import.'), h('div', {}, Ui.link('Gérer le classement', 'classement')))),
      h('div.row', {}, h('section.card.grow', {}, h('h2', {}, 'Affichage'), h('div.list', {},
        h('label.item', {}, 'Devise du patrimoine et des graphiques', Ui.select('Devise', Format.currencies(), settings.currency, (currency) => this.save({ currency }))),
        h('label.item', {}, 'Indice de comparaison', Ui.select('Indice', Object.entries(benchmarks), settings.benchmark, (benchmark) => this.save({ benchmark }))),
        h('div.item', {}, 'Cours de bourse et taux de change', Ui.button(App.refreshing ? 'Mise à jour…' : 'Mettre à jour', () => App.refreshPrices(true), '', { disabled: App.refreshing })))),
        this.passwordCard()),
      h('section.card.yellow', {}, h('h2', {}, 'Sauvegarde'), this.autoSection(), h('div', { style: 'border-top: 1px solid #D9B04A' }), h('span', {}, h('strong', {}, 'Sauvegarde à la main'), h('br'), settings.password ? 'Un fichier à ranger où vous voulez, protégé par votre mot de passe.' : 'Un fichier à ranger où vous voulez. Sans mot de passe, il peut être lu par n’importe qui.'),
        S.progress !== null ? h('p', { role: 'status' }, S.progress < 1 ? `Lecture du fichier : ${Math.round(S.progress * 100)} %` : 'Restauration en cours. Cela peut prendre une minute.')
          : S.secret !== null ? h('div.inner', { style: 'background: #fff' }, Ui.field('Mot de passe de cette sauvegarde', h('input.input', { type: 'password', autocomplete: 'off', value: S.secret, created: (el) => el.focus(), oninput: this.bind('secret'), onkeydown: (e) => { if (e.key === 'Enter' && S.secret) this.restoreWith(); } }), { flex: '0 0 auto', dark: true }), h('div.line', {}, Ui.button('Restaurer', () => this.restoreWith(), 'primary', { disabled: !S.secret }), Ui.button('Annuler', () => this.set({ secret: null }))))
          : S.restoring ? h('div.inner', { style: 'background: #fff' }, h('strong', {}, `Remplacer toutes vos données par « ${S.restoring.name} » ?`), h('span', {}, 'Vos données actuelles seront copiées dans le dossier « sauvegardes » avant.'), h('div.line', {}, Ui.button('Remplacer', () => this.restore(), 'danger'), Ui.button('Annuler', () => this.set({ restoring: null }))))
          : h('div.line', {}, Ui.button('Sauvegarder', () => this.backup(), 'white'), h('label.btn.white', { style: 'cursor: pointer; position: relative' }, h('input', { type: 'file', accept: '.zip,.json', style: 'position: absolute; opacity: 0; width: 1px; height: 1px', onchange: (e) => { const [file] = e.target.files; e.target.value = ''; if (file) this.set({ restoring: file }); } }), 'Restaurer'))),
      h('p.soft.small', {}, `InsightBank ${version}`)];
  }
}
