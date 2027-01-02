// How numbers, dates and sentences are written.

import { h } from './dom.js';

/** Puts the values of a sentence in their places. */
const join = (text, values) =>
  text.split(/\{(\w+)\}/).map((part, i) => (i % 2 ? values[part] : part));

/** The number of a document is never cut in two lines, and a percentage neither. */
const inOneLine = (text) =>
  text
    .replace(/ %/g, '\u00a0%')
    .split(/([A-Z]+(?:-\d+)+)/)
    .map((part, i) => (i % 2 ? h('span', { class: 'whole' }, part) : part));

/** A sentence to show. Its values can be texts or tags. */
export const fill = (text, values) =>
  join(text, values).map((part) => (typeof part === 'string' ? inOneLine(part) : part));

/** A sentence that is only text. */
export const write = (text, values) => join(text, values).join('');

/** From cents, without decimals in between: 172598 is 1,725.98. */
export function money(cents) {
  const digits = String(cents).padStart(3, '0');
  return `${digits.slice(0, -2).replace(/\B(?=(\d{3})+$)/g, ',')}.${digits.slice(-2)}`;
}

/** 2025-08-22 is "22 ago" or "Aug 22". */
export function date(t, iso) {
  const [, month, day] = iso.split('-').map(Number);
  return write(t.date, { day: String(day), month: t.months[month - 1] });
}

export function month(t, iso) {
  const [year, number] = iso.split('-');
  return write(t.month, { year, month: t.long_months[number - 1] });
}

export const shortSeal = (t, seal) =>
  write(t.seal, { seal: `${seal.slice(0, 8)}…${seal.slice(-7)}` });
