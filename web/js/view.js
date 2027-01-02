// What is seen in each moment. It gets the state and says what there must be on the page.
// A computer shows the whole desk. A phone, or a narrow window, shows one thing at a time.

import { h } from './dom.js';
import { date, fill, money, month, shortSeal, write } from './format.js';
import * as play from './game.js';

const LANGUAGES = { es: 'Español', en: 'English' };
const PHOTO = { width: 1092, height: 1544 };
const COLOURS = { proven: 'blue', already: 'ink', wrong_type: 'red', not_proven: 'red' };

export function page(state, act) {
  const view = { ...state, act, t: state.texts[state.language] };
  const screens = { cover, game: view.wide ? desk : pocket, envelope: results };
  const behind = Boolean(state.photo || state.sharing);
  return h(
    'div',
    { class: `app ${view.wide ? 'wide' : 'narrow'} on-${state.screen}` },
    h('div', { class: 'front', inert: behind }, header(view), screens[state.screen](view)),
    state.photo && photoDialog(view),
    state.sharing && shareDialog(view),
  );
}

// Small pieces

const button = (kind, text, onclick, more) =>
  h('button', { type: 'button', class: kind, onclick, ...more }, text);
const row = (name, value, kind) =>
  h('div', { class: `row ${kind ?? ''}` }, h('span', null, name), h('span', null, value));
/** The focus goes here when the screen changes, so the keyboard and the screen readers follow. */
const heading = (text, more) => h('h1', { tabindex: '-1', 'data-focus': true, ...more }, text);

function header({ t, language, wide, screen, level, act }) {
  const name = 'bring the receipts';
  return h(
    'header',
    null,
    screen === 'cover'
      ? h('div', { class: 'logo', lang: 'en' }, name)
      : button('logo', name, act.goHome, { lang: 'en' }),
    wide &&
      screen === 'game' &&
      h(
        'span',
        { class: 'case' },
        write(t.case, { company: level.company, month: month(t, level.month) }),
      ),
    h(
      'div',
      { class: 'languages', role: 'group', 'aria-label': t.language },
      Object.entries(LANGUAGES).map(([id, full]) =>
        button('', wide ? full : id.toUpperCase(), () => act.speak(id), {
          lang: id,
          'aria-pressed': String(id === language),
          'aria-label': wide ? null : full,
        }),
      ),
    ),
  );
}

const WAX =
  'M194 92c13-3 20 7 31 11 12 5 15 17 13 29 3 13-5 23-15 29-9 9-21 8-31 7' +
  '-13 2-22-7-29-16-9-10-8-22-5-33 2-13 12-19 20-22 5-3 10-5 16-5z';

function envelopeDrawing(more, seal) {
  return h(
    'svg',
    { viewBox: '0 0 388 246', ...more },
    h('path', { d: 'M0 0H388V246H0Z', fill: '#FFF8E4' }),
    h('path', { d: 'M0 246 L150 118 L238 118 L388 246 Z', fill: '#F3E3B3' }),
    h('path', { d: 'M0 0L194 150L388 0Z', fill: '#FFF1C6', stroke: '#D9C07A', 'stroke-width': 2 }),
    h('path', { d: WAX, fill: '#C2181F' }),
    h(
      'g',
      { class: 'line', stroke: '#FFF8E4' },
      h('circle', { cx: 198, cy: 130, r: 25, 'stroke-width': 2.5, opacity: 0.75 }),
      h('path', { d: 'M186 131l9 9 17-20', 'stroke-width': 5 }),
    ),
    seal && h('text', { x: 18, y: 232 }, seal),
  );
}

// The cover

function cover(view) {
  const { t, wide, site, language, highlighted, failed, act } = view;
  const [bank, ...invoices] = site.cover[language];
  const samples = wide ? invoices : invoices.slice(0, 1);
  return h(
    'main',
    { class: 'cover' },
    h(
      'div',
      { class: 'pitch' },
      heading(t.headline),
      h('p', { class: 'intro' }, t.intro),
      h(
        'div',
        { class: 'choice', role: 'group', 'aria-labelledby': 'choose' },
        h('strong', { id: 'choose' }, t.choose_level),
        h(
          'div',
          { class: 'levels' },
          Object.keys(site.levels).map((name) => levelButton(view, name)),
        ),
        failed && h('p', { class: 'failed', role: 'alert' }, t.failed),
      ),
      wide &&
        h(
          'div',
          { class: 'how' },
          t.how.map(([what, rest]) => h('div', null, h('strong', null, what), h('br'), rest)),
        ),
    ),
    h(
      'div',
      { class: 'photos' },
      h('img', { class: 'bank-photo', src: bank, alt: t.photo_of_bank, ...PHOTO }),
      samples.map((src) => h('img', { src, alt: t.photo_of_sample, ...PHOTO })),
      envelopeDrawing(
        { role: 'img', 'aria-label': t.photo_of_envelope },
        wide && shortSeal(t, site.levels[highlighted].seal),
      ),
    ),
  );

  function levelButton({ loading, saved }, name) {
    const { invoices: count } = site.levels[name];
    const detail = t[saved[name]] ?? write(t.level_details[name], { count: String(count) });
    const highlight = () => act.highlight(name);
    return h(
      'button',
      {
        type: 'button',
        class: `level ${name === highlighted ? 'highlighted' : ''}`,
        'aria-busy': String(loading === name),
        onclick: () => act.play(name),
        onmouseenter: highlight,
        onfocus: highlight,
      },
      h('strong', null, t.levels[name]),
      h('span', null, loading === name ? t.loading : detail),
    );
  }
}

// What both sizes show of a step

/** Everything about the current step that the next functions need. */
function look(view) {
  const { level, game } = view;
  const { step } = game;
  const searching = game.phase === 'search';
  const documents = searching ? [step, ...game.chosen] : play.documentsOf(level, game, step);
  const proof = !searching && play.proofOf(level, game, step);
  return {
    invoice: level.invoices[step],
    paper: play.paperOf(level, step),
    isNote: play.isNote(level, step),
    movements: level.bank.filter((movement) => documents.includes(movement.id)),
    note: play.isNote(level, step) ? undefined : documents.find((one) => play.isNote(level, one)),
    marks: proof ? level.proofs[proof.error].marks : [],
  };
}

/** A text of a document. When an error is proven there, its part that matters is highlighted. */
function marked({ marks }, on, text, value) {
  const mark = marks.find((one) => one.on === on && one.text === text);
  if (!mark) return value;
  const [start, end] = mark.part ?? [0, value.length];
  return [
    value.slice(0, start),
    end > start && h('mark', null, value.slice(start, end)),
    value.slice(end),
  ];
}

function progress({ t, level, game }) {
  const { step } = game;
  if (play.isNote(level, step)) return t.a_note;
  if (!play.isPayment(level, step)) {
    const invoices = level.steps.filter((one) => one in level.invoices);
    const number = invoices.indexOf(step) + 1;
    return write(t.progress, { number: String(number), count: String(invoices.length) });
  }
  if (!play.isHard(level)) return t.loose_payment;
  const number = game.leftOver.indexOf(step) + 1;
  const count = game.leftOver.length;
  return count > 1
    ? write(t.left_over_of, { number: String(number), count: String(count) })
    : t.one_left_over;
}

const titled = (title, id) =>
  h('div', { class: 'titled' }, h('strong', null, title), id && h('span', { class: 'id' }, id));
const paperName = ({ t, level }, id) => `${play.isNote(level, id) ? t.note : t.invoice} ${id}`;
const numberOf = (text) => h('strong', { class: 'number' }, text);

function photo(view, id) {
  const { t, level, language } = view;
  const { supplier, total } = play.paperOf(level, id);
  const alt = play.isNote(level, id) ? t.photo_of_note : t.photo_of_invoice;
  const src = `cases/${level.case}/${language}/${id}.jpg`;
  return h('img', { key: src, src, alt: write(alt, { id, supplier, total }), ...PHOTO });
}

/** The invoice, or the credit note, with what is printed on it. */
function paperSide(view, seen) {
  const { t, level, game, taxShown, act } = view;
  const { step } = game;
  const { invoice, paper, isNote, marks } = seen;
  if (!paper) {
    const nothing = play.isHard(level) ? t.left_without_invoice : t.no_invoice;
    const missing = marks.some((mark) => mark.text === 'no_invoice');
    return h(
      'section',
      null,
      titled(t.the_invoice),
      h('div', { class: 'nothing' }, missing ? h('mark', null, nothing) : nothing),
    );
  }
  const mark = (text) => marked(seen, step, text, paper[text]);
  return h(
    'section',
    null,
    titled(isNote ? t.the_note : t.the_invoice, step),
    h('div', { class: 'total' }, mark('total')),
    h('div', { class: 'supplier' }, mark('supplier')),
    invoice ? whatItSays() : h('p', null, fill(t.part_cancelled, paper)),
  );

  function whatItSays() {
    const showsTax = taxShown || marks.some((one) => one.text === 'right_tax');
    const due = marked(seen, step, 'due', date(t, paper.due));
    return [
      h(
        'p',
        { class: 'tax' },
        h('span', null, fill(t.with_tax, { ...paper, tax: mark('tax') })),
        button('link', showsTax ? t.hide_tax : t.check_tax, act.toggleTax, {
          'aria-expanded': String(showsTax),
        }),
      ),
      showsTax && h('p', null, fill(t.right_tax, { ...paper, tax: numberOf(mark('right_tax')) })),
      h('p', null, fill(t.order_and_due, { order: mark('order'), due })),
      h('p', null, fill(t.asks_to_account, { account: numberOf(mark('account')) })),
      otherInvoices(view, paper),
    ];
  }
}

/** Two invoices can have the same order, or be equal. The number of the other one opens it. */
function otherInvoices({ t, level, act }, { same_order: sameOrder, twins }) {
  const see = (other) =>
    button('link', other, () => act.see(other), { 'aria-label': `${t.see_invoice} ${other}` });
  const notice = (text) => (other) => {
    const { order } = level.invoices[other];
    return h('p', { class: 'notice' }, fill(text, { invoice: see(other), order }));
  };
  return [...sameOrder.map(notice(t.same_order)), ...twins.map(notice(t.equal_invoice))];
}

/** What the bank says: each payment of the invoice, and the money that came back. */
function bankSide(view, seen) {
  const { t, level, language, wide, game, act } = view;
  const { paper, isNote, movements, note, marks } = seen;
  const received = movements.length ? movements.every((one) => one.came_in) : isNote;
  const alone = movements.length === 1;
  const missing = marks.some((mark) => mark.text === 'no_payment');
  const nothing = isNote ? t.no_refund : t.no_payment;
  return h(
    'section',
    { class: 'bank-side' },
    titled(received ? t.bank_received : t.bank_paid, alone && movements[0].id),
    movements.map((one) =>
      h(
        'div',
        { key: one.id, class: 'payment' },
        one.came_in && !received && h('strong', { class: 'then' }, t.then_refunded),
        h(
          'div',
          { class: 'titled' },
          h(
            'span',
            { class: `total ${alone ? '' : 'one-of-some'}` },
            one.came_in && '+',
            marked(seen, one.id, 'amount', one.amount),
          ),
          !alone && h('span', { class: 'id' }, one.id),
        ),
        alone && (wide || !paper) && h('div', { class: 'bank-text' }, one.text[language]),
        h('p', null, where(view, one, numberOf(marked(seen, one.id, 'account', one.account)))),
      ),
    ),
    !movements.length &&
      h('div', { class: 'nothing' }, missing ? h('mark', null, nothing) : nothing),
    note && h('p', { class: 'dark' }, fill(t.note_in_invoice, { note })),
    h('p', null, write(t.statement_end, { date: date(t, level.end) })),
    wide &&
      canChange(view) &&
      !isAboutPayment(view) &&
      button('link', t.change_payment, act.searchAgain),
  );
}

const where = ({ t }, movement, account = movement.account) =>
  fill(movement.came_in ? t.from_account : t.to_account, { date: date(t, movement.date), account });

/** In the hard level, the player can change the payments until they prove an error. */
const canChange = ({ level, game }) =>
  play.isHard(level) && !play.isPayment(level, game.step) && !play.proofOf(level, game, game.step);

/** The judge has just said that the problem is the payment: its button goes next to the verdict. */
function isAboutPayment({ level, game }) {
  if (game.phase !== 'verdict') return false;
  const { result, said } = play.verdictOf(level, game);
  return result === 'not_proven' && level.about_the_payment.includes(said);
}

function approved({ t }, seen) {
  const { paper, movements } = seen;
  const listed = paper ? paper.listed : movements[0].listed;
  const mark = (text) => marked(seen, 'list', text, listed[text]);
  return h(
    'section',
    { class: 'approved' },
    h('strong', null, t.on_the_list),
    h('span', { class: 'supplier' }, listed ? mark('name') : t.not_on_the_list),
    listed && h('span', { class: 'soft' }, `${t.account} `, numberOf(mark('account'))),
  );
}

// The movements of the bank

/** To look for a payment: the ones that are free, and then the ones that have an invoice. */
function bankToChoose(view) {
  const { t, level, game, act } = view;
  const rows = level.bank.map((movement) => {
    const { id } = movement;
    const owner = play.ownerOf(level, game, id);
    const fixed = play.isFixed(level, game, id);
    const isChosen = game.chosen.includes(id);
    const used = fixed || (owner !== undefined && owner !== game.step);
    const kind = isChosen ? 'current' : used ? 'done' : '';
    const more = { 'aria-pressed': String(isChosen), disabled: fixed };
    const row = movementRow(view, movement, kind, used && owner, () => act.choose(id), more);
    return { used, row };
  });
  const free = rows.filter((one) => !one.used);
  const used = rows.filter((one) => one.used);
  return [
    h('ul', { class: 'bank' }, free.map((one) => one.row)),
    used.length > 0 && [
      h('strong', { class: 'used' }, t.already_used),
      h('ul', { class: 'bank' }, used.map((one) => one.row)),
    ],
  ];
}

/** To look at the statement: each movement leads to its step. */
function bankToRead(view, seen) {
  const { level, game, act } = view;
  return h(
    'ul',
    { class: 'bank' },
    level.bank.map((movement) => {
      const owner = play.ownerOf(level, game, movement.id);
      const step = owner ?? movement.id;
      const isCurrent = seen.movements.includes(movement);
      const isDone = game.done.includes(step);
      const isProven = Boolean(play.proofOf(level, game, step));
      const kind = isCurrent ? 'current' : isProven ? 'proven' : isDone ? 'done' : '';
      const shown = isCurrent || isDone || play.isHard(level) ? owner : undefined;
      return movementRow(view, movement, kind, shown, () => act.enter(step), {
        'aria-current': isCurrent ? 'true' : null,
        disabled: !play.stepsOf(level, game).includes(step),
      });
    }),
  );
}

function movementRow(view, movement, kind, owner, onclick, more) {
  const { language, wide } = view;
  const { id, text, came_in: cameIn, amount } = movement;
  return h(
    'li',
    { key: id },
    h(
      'button',
      { type: 'button', class: `movement ${kind}`, onclick, ...more },
      wide && h('span', { class: 'id' }, id),
      h(
        'span',
        { class: 'what' },
        h('span', { class: 'text' }, text[language]),
        h('span', { class: 'where' }, !wide && owner ? owner : where(view, movement)),
      ),
      h(
        'span',
        { class: 'how-much' },
        h('strong', null, `${cameIn ? '+' : '-'}${amount}`),
        wide && h('span', { class: 'owner' }, owner),
      ),
    ),
  );
}

// The reasons, the verdict and the score

function reasons({ t, level, game, act }) {
  return h(
    'div',
    { class: 'reasons' },
    level.reasons.map((reason) =>
      button('reason', t.reasons[reason], () => act.pick(reason), {
        'aria-pressed': String(game.reason === reason),
      }),
    ),
  );
}

/** What the judge says, in words and in the colour of its stamp. */
export function verdict({ t, language, level, game }) {
  const { result, said } = play.verdictOf(level, game);
  return {
    title: t.results[result],
    colour: COLOURS[result],
    sentence: result === 'already' ? t.already_proven : level.said[said][language],
    canTryAnother: result === 'wrong_type',
  };
}

const stamp = ({ title, colour }) =>
  heading(title, { class: `stamp ${colour} ${title.length > 8 ? 'long' : ''}` });

/** What can be done after a verdict, besides going on. */
function otherMoves(view) {
  const { t, act } = view;
  const changes = canChange(view) && isAboutPayment(view);
  return [
    verdict(view).canTryAnother && button('quiet', t.another_reason, act.doubt),
    changes && button('quiet', t.change_payment, act.searchAgain),
  ];
}

function score({ t, level, game }) {
  const { cents, falseOnes, wrongReasons } = play.tally(level, game);
  return h(
    'div',
    { class: 'score' },
    row(t.money_found, money(cents), 'money'),
    row(t.false_accusations, falseOnes),
    row(t.wrong_reasons, wrongReasons),
  );
}

const levelTitle = ({ t, level }) =>
  write(t.level_titles[level.level], { count: String(Object.keys(level.invoices).length) });

// The game on a computer

function desk(view) {
  const { t, game, failed, act } = view;
  const seen = look(view);
  return h(
    'main',
    { class: 'desk' },
    h(
      'div',
      { class: 'work' },
      tabs(view),
      game.phase === 'search' ? searchDesk(view, seen) : [pair(view, seen), papers(view, seen)],
    ),
    h(
      'aside',
      null,
      h(
        'div',
        { class: 'panel', key: `${game.step} ${game.phase} ${game.accusations.length}` },
        panel(view, seen),
      ),
      runningReceipt(view),
      game.phase !== 'finished' && [
        button('quiet finish', t.finish, act.openEnvelope),
        failed && h('p', { class: 'failed', role: 'alert' }, t.failed),
      ],
    ),
  );
}

function tabs(view) {
  const { t, level, game, act } = view;
  const steps = play.stepsOf(level, game);
  return h(
    'nav',
    { 'aria-label': t.invoices, '--columns': steps.length > 7 ? 9 : steps.length },
    steps.map((step) => {
      const isProven = play.proofOf(level, game, step);
      const kind = isProven ? 'proven' : game.done.includes(step) ? 'done' : '';
      return button(`tab ${kind}`, step, () => act.enter(step), {
        key: step,
        'aria-current': step === game.step ? 'step' : null,
      });
    }),
  );
}

const CHAIN = 'M19 25l6-6M20.5 15.5l2-2a5.7 5.7 0 018 8l-2 2M23.5 28.5l-2 2a5.7 5.7 0 01-8-8l2-2';
const QUESTION = 'M16.5 17.5a5.7 5.7 0 1 1 8.400 5c-1.900 1-2.700 2-2.700 4';
const badge = (path, width, dot) =>
  h(
    'svg',
    { class: 'badge', viewBox: '0 0 44 44', 'aria-hidden': 'true' },
    h('circle', { cx: 22, cy: 22, r: 22, fill: '#1C3FD1' }),
    h('path', { class: 'line', d: path, stroke: '#FFFFFF', 'stroke-width': width }),
    dot && h('circle', { cx: 22.2, cy: 32, r: 2.3, fill: '#FFFFFF' }),
  );

function pair(view, seen) {
  return h(
    'div',
    { class: 'shadow' },
    h(
      'div',
      { class: 'ticket' },
      h(
        'div',
        { class: 'sides' },
        paperSide(view, seen),
        bankSide(view, seen),
        seen.paper && seen.movements.length > 0 && badge(CHAIN, 2.8),
      ),
      approved(view, seen),
    ),
  );
}

function papers(view, seen) {
  const { t, level, game, shown, act } = view;
  const { paper, note } = seen;
  const id = paper && (shown || game.step);
  const title = id ? paperName(view, id) : t.invoice;
  return h(
    'div',
    { class: `papers ${play.stepsOf(level, game).length > 7 ? 'two-rows' : ''}` },
    h(
      'section',
      { 'aria-label': title },
      h(
        'div',
        { class: 'bar' },
        h('strong', null, title),
        shown
          ? button('link', t.see_invoice, () => act.see(''))
          : note && button('link', t.see_note, () => act.see(note)),
      ),
      h(
        'div',
        { class: 'sheet', 'data-top': true },
        id
          ? button('enlarge', photo(view, id), () => act.openPhoto(id))
          : h('p', null, play.isHard(level) ? t.left_over : t.no_match),
      ),
    ),
    h(
      'section',
      { 'aria-label': t.photo_of_bank },
      h('div', { class: 'bar' }, h('strong', null, t.photo_of_bank)),
      h(
        'div',
        { class: 'sheet', 'data-bank': true },
        h('p', { class: 'hint' }, t.in_blue),
        bankToRead(view, seen),
      ),
    ),
  );
}

function searchDesk(view, seen) {
  const { t, game, act } = view;
  return h(
    'div',
    { class: 'search' },
    h(
      'section',
      null,
      h('div', { class: 'known' }, paperSide(view, seen), onTheList(view, seen)),
      h(
        'div',
        { class: 'sheet', 'data-top': true },
        button('enlarge', photo(view, game.step), () => act.openPhoto(game.step)),
      ),
    ),
    h(
      'section',
      { 'aria-label': t.photo_of_bank },
      h('div', { class: 'bar' }, h('strong', null, t.photo_of_bank)),
      h('div', { class: 'sheet', 'data-bank': true }, bankToChoose(view)),
    ),
    badge(QUESTION, 3.4, true),
  );
}

const onTheList = ({ t }, { paper: { listed } }) =>
  h(
    'p',
    null,
    `${t.on_the_list}: `,
    listed ? [`${listed.name}, ${t.account} `, numberOf(listed.account)] : t.not_on_the_list,
  );

function panel(view, { isNote }) {
  const { t, game, failed, act } = view;
  const ask = (text) => h('div', { class: 'ask' }, heading(text), h('span', null, progress(view)));
  switch (game.phase) {
    case 'search':
      return [
        ask(isNote ? t.which_refund : t.which_payment),
        h('p', null, t.clues),
        button('main', t.done, act.match, { disabled: !game.chosen.length }),
        button('quiet', isNote ? t.no_refund_found : t.no_payment_found, act.matchNone),
      ];
    case 'question':
      return [
        ask(t.is_it_right),
        h(
          'div',
          { class: 'two' },
          button('quiet', t.yes, act.advance),
          button('main', t.no, act.doubt),
        ),
      ];
    case 'reasons':
      return [
        h('div', { class: 'ask' }, heading(t.what_happened), button('link', t.back, act.goBack)),
        reasons(view),
        button('main', t.accuse, act.accuse, { disabled: !game.reason }),
      ];
    case 'verdict':
      return [
        h(
          'div',
          { class: 'judge' },
          stamp(verdict(view)),
          h('p', null, fill(verdict(view).sentence, {})),
        ),
        otherMoves(view),
        button('main', t.next, act.advance),
      ];
    default:
      return [
        heading(t.all_checked),
        h('p', null, t.before_envelope),
        envelopeDrawing({ 'aria-hidden': 'true' }),
        failed && h('p', { class: 'failed', role: 'alert' }, t.failed),
        button('main', t.open_envelope, act.openEnvelope),
      ];
  }
}

/** What is proven is printed here, and so is every false accusation. */
function runningReceipt(view) {
  const { t, level, game } = view;
  const { lines } = play.tally(level, game);
  return h(
    'div',
    { class: 'shadow' },
    h(
      'div',
      { class: 'ticket receipt' },
      h(
        'div',
        { class: 'top' },
        h('strong', { class: 'wide-name' }, t.your_receipt),
        h('br'),
        levelTitle(view),
        h('br'),
        shortSeal(t, level.seal),
      ),
      lines.length
        ? h('div', { class: 'lines' }, lines.map((line) => receiptLine(view, line)))
        : h('p', { class: 'lines' }, t.empty_receipt),
      score(view),
    ),
  );
}

const receiptLine = ({ t }, { step, result, cents }) =>
  h(
    'div',
    { class: 'row' },
    h('span', null, `${step} `, h('strong', { class: COLOURS[result] }, t.results[result])),
    h('strong', null, cents ? money(cents) : ''),
  );

// The game on a phone

function pocket(view) {
  const { game } = view;
  const phases = {
    search: searchPocket,
    question: questionPocket,
    reasons: reasonsPocket,
    verdict: verdictPocket,
    finished: finishedPocket,
  };
  return h(
    'main',
    { class: `pocket in-${game.phase}`, key: `${game.step} ${game.phase}` },
    progressBar(view),
    phases[game.phase](view, look(view)),
  );
}

const ARROW = h(
  'svg',
  { viewBox: '0 0 24 24', 'aria-hidden': 'true' },
  h('path', { class: 'line', d: 'M15 5l-7 7 7 7', stroke: '#17130A', 'stroke-width': 3 }),
);

function progressBar(view) {
  const { t, level, game, act } = view;
  const steps = play.stepsOf(level, game);
  const isFinished = game.phase === 'finished';
  const before = isFinished ? game.step : steps[steps.indexOf(game.step) - 1];
  const kind = (step) => {
    if (step === game.step && !isFinished) return 'here';
    return game.done.includes(step) ? 'done' : '';
  };
  return h(
    'div',
    { class: `progress ${steps.length > 8 ? 'many' : ''}` },
    before && button('previous', ARROW, () => act.enter(before), { 'aria-label': t.previous }),
    h(
      'div',
      { class: 'steps', 'aria-hidden': 'true' },
      steps.map((step) => h('div', { class: kind(step) })),
    ),
    !isFinished && h('strong', null, progress(view)),
  );
}

/** Each level shows its seal when it starts. On a computer, it is in the receipt. */
const firstSeal = ({ t, level, game }) =>
  game.step === level.steps[0] && h('p', { class: 'first-seal' }, shortSeal(t, level.seal));

function searchPocket(view, seen) {
  const { t, level, game, act } = view;
  const { paper, isNote, invoice } = seen;
  return [
    h(
      'div',
      { class: 'known' },
      h(
        'section',
        null,
        titled(isNote ? t.the_note : t.the_invoice, game.step),
        h(
          'div',
          { class: 'titled' },
          h('span', { class: 'total one-of-some' }, paper.total),
          button('link', isNote ? t.see_note : t.see_invoice, () => act.openPhoto(game.step)),
        ),
        h('div', { class: 'supplier' }, paper.supplier),
        invoice
          ? h('p', null, fill(t.asks_to_account, { account: numberOf(paper.account) }))
          : h('p', null, fill(t.part_cancelled, paper)),
        paper.listed && h('p', null, `${t.approved_account} `, numberOf(paper.listed.account)),
      ),
    ),
    game.done.length < 2 && h('p', { class: 'clues' }, t.clues),
    firstSeal(view),
    h(
      'section',
      { class: 'statement', 'aria-label': t.photo_of_bank },
      h('strong', null, t.photo_of_bank),
      bankToChoose(view),
    ),
    h(
      'div',
      { class: 'bottom' },
      heading(isNote ? t.which_refund : t.which_payment),
      h(
        'div',
        { class: 'two' },
        button('quiet', isNote ? t.no_refund_found : t.no_payment_found, act.matchNone),
        button('main', t.done, act.match, { disabled: !game.chosen.length }),
      ),
    ),
  ];
}

function questionPocket(view, seen) {
  const { t, game, act } = view;
  const { paper, isNote, note } = seen;
  return [
    h(
      'div',
      { class: 'shadow' },
      h(
        'div',
        { class: 'ticket' },
        paperSide(view, seen),
        bankSide(view, seen),
        approved(view, seen),
      ),
    ),
    h(
      'div',
      { class: 'links' },
      paper && button('link', isNote ? t.see_note : t.see_invoice, () => act.openPhoto(game.step)),
      canChange(view) && button('link', t.change_payment, act.searchAgain),
      note && button('link', t.see_note, () => act.openPhoto(note)),
      firstSeal(view),
    ),
    h(
      'div',
      { class: 'bottom' },
      heading(t.is_it_right),
      h(
        'div',
        { class: 'two' },
        button('quiet', t.yes, act.advance),
        button('main', t.no, act.doubt),
      ),
    ),
  ];
}

function reasonsPocket(view, seen) {
  const { t, level, game, act } = view;
  const { paper, isNote, movements } = seen;
  const nothing = play.isHard(level) ? t.left_without_invoice : t.no_invoice;
  const paid = movements.map((one, i) => `${i ? (one.came_in ? ' − ' : ' + ') : ''}${one.amount}`);
  return [
    h(
      'div',
      { class: 'summary' },
      h(
        'dl',
        null,
        h('dt', null, isNote ? t.the_note : t.the_invoice),
        h('dd', null, paper ? paper.total : nothing),
        h('dt', null, t.the_bank),
        h('dd', null, paid.join('') || (isNote ? t.no_refund : t.no_payment)),
      ),
      button('link', t.back, act.goBack),
    ),
    h(
      'div',
      { class: 'panel' },
      heading(t.what_happened),
      reasons(view),
      h(
        'div',
        { class: 'accuse' },
        button('main', t.accuse, act.accuse, { disabled: !game.reason }),
      ),
    ),
  ];
}

function verdictPocket(view, seen) {
  const { t, game, act } = view;
  const said = verdict(view);
  return [
    h(
      'div',
      { class: 'shadow printed' },
      h('div', { class: 'printer' }),
      h(
        'div',
        { class: 'ticket' },
        h(
          'div',
          { class: 'titled mono' },
          h('span', null, t.your_receipt),
          h('span', null, game.step),
        ),
        stamp(said),
        whatDoesNotMatch(view, seen),
        h('p', { class: 'sentence' }, fill(said.sentence, {})),
        score(view),
      ),
    ),
    h('div', { class: 'bottom' }, otherMoves(view), button('main', t.next, act.advance)),
  ];
}

/** On a phone, the documents are not next to the verdict: this shows what does not match. */
function whatDoesNotMatch(view, seen) {
  const { t, level } = view;
  const { marks } = seen;
  if (!marks.length) return null;
  const invoices = marks.filter((mark) => mark.on in level.invoices);
  const isOneOfTwo = new Set(invoices.map((mark) => mark.on)).size > 1;
  return h(
    'div',
    { class: 'evidence' },
    marks.map((mark, i) => h('div', null, h('div', { class: 'who' }, who(mark, i)), what(mark))),
  );

  function who({ on, text }, i) {
    if (text === 'right_tax') return t.should_be;
    if (on in level.invoices) return isOneOfTwo ? `${t.the_invoice} ${on}` : t.the_invoice;
    if (on === 'list') return t.the_list;
    if (text === 'no_invoice') return t.the_invoice;
    const isFirst = marks.findIndex((one) => level.movements.has(one.on)) === i;
    return isFirst || text === 'no_payment' ? t.bank_paid : '';
  }

  function what({ on, text }) {
    const mark = (value, kind) => h('div', { class: kind }, marked(seen, on, text, value));
    if (text === 'no_invoice') return mark(t.no_invoice, 'words');
    if (text === 'no_payment') return mark(t.no_payment, 'words');
    const source = level.invoices[on] ?? level.movements.get(on) ?? seen.paper.listed;
    if (text === 'due') return mark(date(t, source.due), 'total');
    return mark(source[text], ['supplier', 'name'].includes(text) ? 'words' : 'total');
  }
}

function finishedPocket(view) {
  const { t, level, failed, act } = view;
  return [
    heading(t.all_checked),
    h('p', null, t.before_envelope),
    envelopeDrawing({ 'aria-hidden': 'true' }, shortSeal(t, level.seal)),
    failed && h('p', { class: 'failed', role: 'alert' }, t.failed),
    button('main', t.open_envelope, act.openEnvelope),
  ];
}

// The envelope is open

const countIn = (t, count) => t.numbers[count] ?? String(count);

/** "You found 2 of 3 errors." */
export function headline({ t, level, game, envelope }) {
  const found = play.tally(level, game).proven.size;
  const count = envelope.errors.length;
  if (!count) return t.nothing_to_find;
  if (!found) return t.found_none;
  if (found < count) return write(t.found_some, { number: String(found), count: String(count) });
  return count === 1 ? t.found_the_only_one : write(t.found_all, { count: countIn(t, count) });
}

const trapsTitle = (t, count) =>
  count > 1 ? write(t.some_traps, { count: countIn(t, count) }) : t.one_trap;

function results(view) {
  const { t, language, envelope, act } = view;
  const { traps } = envelope;
  return h(
    'main',
    { class: 'results' },
    heading(headline(view)),
    h('div', { class: 'shadow' }, finalReceipt(view)),
    h(
      'div',
      { class: 'rest' },
      h(
        'div',
        { class: 'after' },
        button('main', t.share, act.share),
        button('quiet', t.play_again, act.playAgain),
      ),
      envelope.errors.length > 0 && [
        h('h2', null, t.in_the_envelope),
        h('div', { class: 'errors' }, envelope.errors.map((error, i) => errorCard(view, error, i))),
      ],
      traps.length > 0 && [
        h('h2', null, trapsTitle(t, traps.length)),
        h(
          'div',
          { class: 'traps' },
          traps.map(({ name, said }) =>
            h('p', null, h('strong', null, `${name[language]}. `), fill(said[language], {})),
          ),
        ),
      ],
      offer(view),
    ),
  );
}

function finalReceipt(view) {
  const { t, level, game, envelope, site } = view;
  const { proven, cents, falseOnes, wrongReasons } = play.tally(level, game);
  const total = envelope.errors.reduce((sum, error) => sum + error.cents, 0);
  const [number, count] = Object.values(play.matched(level, game)).map(String);
  return h(
    'div',
    { class: 'ticket receipt' },
    h(
      'div',
      { class: 'top' },
      h('strong', { class: 'wide-name', lang: 'en' }, 'bring the receipts'),
      h('br'),
      levelTitle(view),
    ),
    h(
      'div',
      { class: 'lines' },
      envelope.errors.map((error, i) =>
        proven.has(i)
          ? row(t.reasons[error.type], h('strong', null, money(error.cents)))
          : row(t.missed_line, h('strong', null, '—')),
      ),
    ),
    h(
      'div',
      { class: 'score' },
      row(t.found, money(cents), 'money'),
      row(t.total, money(total)),
      row(t.false_accusations, falseOnes),
      row(t.wrong_reasons, wrongReasons),
      play.isHard(level) && row(t.payments_matched, write(t.progress, { number, count })),
    ),
    h(
      'div',
      { class: 'seal' },
      h('div', null, shortSeal(t, game.seal)),
      envelope.sealIsRight !== undefined &&
        h(
          'strong',
          { class: envelope.sealIsRight ? 'blue' : 'red' },
          envelope.sealIsRight ? t.seal_is_right : t.seal_is_wrong,
        ),
      h('div', null, t.sealed_before),
      h(
        'a',
        { href: site.levels[level.level].seal_link, target: '_blank', rel: 'noopener noreferrer' },
        t.see_seal,
      ),
    ),
  );
}

function errorCard({ t, language, level, game }, error, i) {
  const isProven = play.tally(level, game).proven.has(i);
  return h(
    'div',
    { class: 'error' },
    h(
      'div',
      { class: 'about' },
      h('strong', null, t.reasons[error.type]),
      h('p', null, fill(error.said[language], {})),
    ),
    h('strong', { class: 'number' }, money(error.cents)),
    h('strong', { class: isProven ? 'blue' : 'red' }, isProven ? t.you_proved_it : t.you_missed_it),
  );
}

/** Its link is in site.json. Without a link, this part is not shown. */
function offer({ t, site }) {
  if (!site.offer) return null;
  return h(
    'section',
    { class: 'offer' },
    h('div', null, h('h2', null, t.offer_title), h('p', null, t.offer)),
    h(
      'a',
      { class: 'main', href: site.offer, target: '_blank', rel: 'noopener noreferrer' },
      t.see_offer,
    ),
  );
}

// What opens over everything else

function photoDialog(view) {
  const { t, photo: id, act } = view;
  return h(
    'div',
    { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': paperName(view, id) },
    h(
      'div',
      { class: 'title' },
      h('strong', null, paperName(view, id)),
      button('main', t.close, act.close, { 'data-focus': true }),
    ),
    h(
      'div',
      { class: 'scroll', tabindex: '0', role: 'group', 'aria-label': paperName(view, id) },
      photo(view, id),
    ),
  );
}

function shareDialog(view) {
  const { t, site, sharing, act } = view;
  const { picture, canShare, copied } = sharing;
  const alt = `${headline(view)} ${levelTitle(view)}.`;
  return h(
    'div',
    { class: 'dialog share', role: 'dialog', 'aria-modal': 'true', 'aria-label': t.share_title },
    heading(t.share_title),
    h('img', { src: picture, alt, width: 1080, height: 1350 }),
    h(
      'div',
      { class: 'words' },
      h('p', null, t.share_note),
      canShare
        ? button('main', t.share_now, act.shareNow)
        : [
            h(
              'a',
              { class: 'main', href: picture, download: 'bring-the-receipts.png' },
              t.download,
            ),
            button('quiet', copied ? t.copied : t.copy_link, act.copyLink),
          ],
      h('p', { class: 'address' }, site.address.replace(/^https:\/\/|\/$/g, '')),
      button('quiet', t.close, act.close),
    ),
  );
}
