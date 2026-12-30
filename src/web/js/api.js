/* Lien avec l'application : fenêtre pywebview, serveur de développement, ou données d'un bilan enregistré. */
const Api = {
  report: window.INSIGHT_REPORT || null,
  token: (location.hash.match(/jeton=([\w-]+)/) || [])[1],

  async ready() {
    if (Api.report || Api.token || window.pywebview?.api?.call) return;
    await new Promise((resolve) => window.addEventListener('pywebviewready', resolve, { once: true }));
  },

  /** Gros calculs gardés en mémoire : revenir sur une page est immédiat. Tout est oublié après un changement. */
  kept: new Map(),
  keep: ['operations', 'transactions', 'bank_chart', 'stock_chart', 'wealth_chart'],
  harmless: ['state', 'files', 'file_open', 'downloads', 'report', 'download_open', 'import_template', 'import_read', 'import_target', 'search_stock', 'refresh_start', 'refresh_status', 'backup_export', 'backup_part', 'lock_state', 'unlock', 'password_save', 'password_remove', 'autobackup_start', 'autobackup_stop', 'autobackup_run'],

  async call(method, ...args) {
    if (Api.report) return Api.report.responses[method] ?? null;
    if (!Api.keep.includes(method)) {
      if (!Api.harmless.includes(method)) Api.kept.clear();
      return Api.send(method, args);
    }
    const key = JSON.stringify([new Date().toDateString(), method, args]);
    if (!Api.kept.has(key)) {
      const answer = Api.send(method, args);
      Api.kept.set(key, answer);
      answer.catch(() => Api.kept.delete(key));
    }
    return Api.kept.get(key);
  },

  async send(method, args) {
    let answer;
    if (window.pywebview?.api) answer = await window.pywebview.api.call(method, JSON.stringify(args));
    else {
      const response = await fetch('/api', { method: 'POST', headers: { 'X-Token': Api.token }, body: JSON.stringify({ method, arguments: args }) });
      answer = await response.text();
    }
    const { ok, error } = JSON.parse(answer);
    if (error) throw new Error(error);
    return ok;
  },

  /** Contenu d'un fichier choisi, encodé en base64. */
  read(file, name = file.name) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
      reader.onerror = () => reject(new Error(`« ${name} » est illisible.`));
      reader.readAsDataURL(file);
    });
  },
};
