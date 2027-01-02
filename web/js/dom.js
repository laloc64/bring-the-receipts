// Draws the page. It changes only what is different, so the focus, the scroll and the photos stay.
// Every text goes in as text, never as HTML.

const SVG = 'http://www.w3.org/2000/svg';

/** A tag with its properties and what it has inside. `key` tells apart two tags that look alike. */
export function h(tag, props, ...children) {
  const inside = children.flat(Infinity).filter((child) => child || child === 0);
  return {
    tag,
    props: props ?? {},
    children: inside.map((child) => (typeof child === 'number' ? String(child) : child)),
  };
}

/** Makes `parent` have only what `next` says. */
export function draw(parent, next) {
  const [element] = parent.childNodes;
  if (element && parent.drawn && isSame(parent.drawn, next)) update(element, parent.drawn, next);
  else parent.replaceChildren(create(next, false));
  parent.drawn = next;
}

const isText = (node) => typeof node === 'string';
const isSame = (one, other) =>
  isText(one) ? isText(other) : one.tag === other.tag && one.props.key === other.props.key;

function create(node, inSvg) {
  if (isText(node)) return document.createTextNode(node);
  const svg = inSvg || node.tag === 'svg';
  const element = svg ? document.createElementNS(SVG, node.tag) : document.createElement(node.tag);
  for (const [name, value] of Object.entries(node.props)) set(element, name, value);
  element.append(...node.children.map((child) => create(child, svg)));
  return element;
}

function set(element, name, value) {
  if (name === 'key') return;
  if (name.startsWith('on')) element[name] = value ?? null;
  else if (name.startsWith('--')) element.style.setProperty(name, value);
  else if (value === undefined || value === null || value === false) element.removeAttribute(name);
  else element.setAttribute(name, value === true ? '' : value);
}

function update(element, old, next) {
  for (const name of new Set([...Object.keys(old.props), ...Object.keys(next.props)])) {
    if (old.props[name] !== next.props[name]) set(element, name, next.props[name]);
  }
  const before = [...element.childNodes];
  const inSvg = element.namespaceURI === SVG;
  next.children.forEach((child, i) => {
    const was = old.children[i];
    if (was === undefined) element.append(create(child, inSvg));
    else if (!isSame(was, child)) before[i].replaceWith(create(child, inSvg));
    else if (!isText(child)) update(before[i], was, child);
    else if (was !== child) before[i].data = child;
  });
  for (const node of before.slice(next.children.length)) node.remove();
}
