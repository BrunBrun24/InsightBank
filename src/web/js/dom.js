/* Affichage : décrit la page avec h(...), puis ne modifie que ce qui a changé. */
(function () {
  'use strict';

  /** h('button.btn.primary', { onclick }, 'Texte') ; les enfants nuls ou faux sont ignorés. */
  function h(selector, props, ...children) {
    const [tag, ...classes] = selector.split('.');
    const attributes = { ...(props || {}) };
    if (attributes.class) classes.push(attributes.class);
    if (classes.length) attributes.class = classes.join(' ');
    return { tag, props: attributes, key: attributes.key, children: flatten(children) };
  }

  /** Espaces insécables à la française, pour ne jamais commencer une ligne par « : » ou « ? ». */
  const typography = (text) => text.replace(/ ([»?!:;€%])/g, '\u00a0$1').replace(/« /g, '«\u00a0');

  function flatten(children, out = []) {
    for (const child of children) {
      if (Array.isArray(child)) flatten(child, out);
      else if (typeof child === 'string') out.push(typography(child));
      else if (child !== null && child !== undefined && child !== false && child !== true) out.push(child);
    }
    return out;
  }

  const isText = (node) => typeof node !== 'object';
  const same = (a, b) => (isText(a) || isText(b) ? isText(a) && isText(b) : a.tag === b.tag && a.key === b.key);

  function create(node) {
    if (isText(node)) return document.createTextNode(node);
    const element = document.createElement(node.tag);
    element.vnode = { props: {}, children: [] };
    update(element, node);
    if (node.props.created) node.props.created(element);
    return element;
  }

  function setProp(element, name, value) {
    if (name === 'key' || name === 'created' || name === 'removed') return;
    if (name === 'paint') {
      // Un dessin a besoin d'un élément déjà placé dans la page, pour connaître sa taille
      if (value && element.signature !== value.signature) {
        element.signature = value.signature;
        requestAnimationFrame(() => { if (element.isConnected) value.draw(element); });
      }
      return;
    }
    if (name.startsWith('on') || name === 'value' || name === 'checked' || name === 'disabled') {
      if (element[name] !== value) element[name] = value === undefined ? null : value;
    } else if (name === 'html') {
      if (element.innerHTML !== value) element.innerHTML = value;
    } else if (value === undefined || value === null || value === false) element.removeAttribute(name);
    else element.setAttribute(name, value);
  }

  function update(element, node) {
    const old = element.vnode;
    for (const name of Object.keys(old.props)) if (!(name in node.props)) setProp(element, name, undefined);
    const late = [];
    for (const [name, value] of Object.entries(node.props)) {
      if (name === 'value' || name === 'checked') late.push([name, value]);
      else if (old.props[name] !== value) setProp(element, name, value);
    }
    if (!('html' in node.props)) updateChildren(element, old.children, node.children);
    // Après les enfants : une liste déroulante ne peut choisir qu'une option déjà présente
    for (const [name, value] of late) setProp(element, name, value);
    element.vnode = node;
  }

  function updateChildren(parent, before, after) {
    // Seulement les éléments créés ici : un graphique ajoute les siens, il ne faut pas y toucher
    const elements = [...parent.childNodes].slice(0, before.length);
    // Les lignes qui portent une clé sont retrouvées même si leur place a changé
    const keyed = new Map();
    before.forEach((node, i) => { if (!isText(node) && node.key !== undefined) keyed.set(node.tag + node.key, i); });
    const used = new Set();
    const result = after.map((node, i) => {
      let from = !isText(node) && node.key !== undefined ? keyed.get(node.tag + node.key) : i;
      if (from === undefined || used.has(from) || before[from] === undefined || !same(before[from], node)) from = -1;
      if (from === -1) return create(node);
      used.add(from);
      const element = elements[from];
      if (!isText(node)) update(element, node);
      else if (element.data !== String(node)) element.data = node;
      return element;
    });
    elements.forEach((element, i) => { if (!used.has(i)) { cleanup(element); element.remove(); } });
    result.forEach((element, i) => { if (parent.childNodes[i] !== element) parent.insertBefore(element, parent.childNodes[i] || null); });
  }

  function cleanup(element) {
    if (element.vnode && element.vnode.props.removed) element.vnode.props.removed(element);
    element.childNodes.forEach(cleanup);
  }

  function render(root, node) {
    root.vnode = root.vnode || { props: {}, children: [] };
    updateChildren(root, root.vnode.children, [node]);
    root.vnode = { props: {}, children: [node] };
  }

  window.h = h;
  window.renderInto = render;
}());
