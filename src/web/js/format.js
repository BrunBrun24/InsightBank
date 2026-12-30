/* Montants, dates et textes à la française. */
const Format = {
  /** 1234.5 → « 1 234,50 € ». `sign` ajoute un + devant les montants positifs. */
  money(value, currency = 'EUR', { sign = false, digits = Format.decimals(currency) } = {}) {
    const text = new Intl.NumberFormat('fr-FR', { style: 'currency', currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Math.abs(value));
    const negative = Math.round(value * 10 ** digits) < 0;
    return (negative ? '−' : sign ? '+' : '') + text;
  },
  /** Le dong ou le yen n'ont pas de centimes. */
  decimals: (() => {
    const known = {};
    return (currency) => (known[currency] ??= Math.min(2, new Intl.NumberFormat('fr-FR', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits));
  })(),
  /** Montant rond quand les centimes n'apportent rien. */
  round(value, currency, options = {}) { return Format.money(value, currency, { ...options, digits: 0 }); },
  number(value, digits = 2) { return value.toLocaleString('fr-FR', { maximumFractionDigits: digits, signDisplay: 'negative' }).replace('-', '−'); },
  percent(value, digits = 1, sign = true) {
    const text = Math.abs(value).toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits }) + '\u00a0%';
    return (value < 0 ? '−' : sign ? '+' : '') + text;
  },
  /** Lit « 1 234,50 » ou « 1234.5 » ; null si ce n'est pas un nombre. */
  parse(text) {
    const cleaned = String(text).replace(/[\s\u00a0\u202f\p{Sc}]/gu, '').replace('−', '-').replace(',', '.');
    return /^-?\d*\.?\d+$|^-?\d+\.$/.test(cleaned) ? Number(cleaned) : null;
  },
  input(value) { return value === null || value === undefined ? '' : String(Math.round(value * 1e6) / 1e6).replace('.', ',').replace(/,(\d)$/, ',$10'); },
  capital(text) { return text.charAt(0).toUpperCase() + text.slice(1); },
  date(iso, options) { return new Date(iso + 'T12:00:00').toLocaleDateString('fr-FR', options); },
  /** « Mardi 29 décembre », avec l'année si ce n'est pas l'année en cours. */
  day(iso, today, alwaysYear = false) {
    const year = alwaysYear || iso.slice(0, 4) !== today.slice(0, 4) ? { year: 'numeric' } : {};
    return Format.capital(Format.date(iso, { weekday: 'long', day: 'numeric', month: 'long', ...year }));
  },
  short(iso) { return Format.date(iso, { day: 'numeric', month: 'long', year: 'numeric' }); },
  month(iso) { return Format.date(iso, { month: 'long' }); },
  plural(count, word) { return Format.number(count, 0) + ' ' + word.split(' ').map((w) => (count > 1 && !w.endsWith('s') ? w + 's' : w)).join(' '); },
  /** Sans accents ni majuscules, pour chercher. */
  plain(text) { return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(); },
  symbol(currency) { return (App.data.currencies[currency] || { symbol: currency }).symbol; },
  /** Devises à proposer : « Dong vietnamien (₫) ». */
  currencies() { return Object.entries(App.data.currencies).map(([code, { name, symbol }]) => [code, `${name} (${symbol})`]); },
  sign(value) { return value < 0 ? 'minus' : 'plus'; },
};
