// Starts the page: its data, the language, the saved games and what each button does.

import { draw } from './dom.js';
import { write } from './format.js';
import * as play from './game.js';
import { picture } from './receipt.js';
import { headline, page, verdict } from './view.js';

const app = document.getElementById('app');
const announcer = document.getElementById('announcer');
const wideEnough = matchMedia('(min-width: 1140px)');
const levels = {};
let state;
let scene = {};

// What is saved in the browser. If it is not allowed, a game lasts until the page is closed.

const memory = new Map();
const storage = {
  read(name) {
    if (memory.has(name)) return memory.get(name);
    try {
      return JSON.parse(localStorage.getItem(`receipts ${name}`));
    } catch {
      return null;
    }
  },
  write(name, value) {
    memory.set(name, value);
    try {
      if (value === null) localStorage.removeItem(`receipts ${name}`);
      else localStorage.setItem(`receipts ${name}`, JSON.stringify(value));
    } catch {
      // It is only in the memory.
    }
  },
};

async function download(address, kind = 'json') {
  const response = await fetch(address);
  if (!response.ok) throw new Error(`${address}: ${response.status}`);
  return response[kind]();
}

async function loadLevel(name) {
  levels[name] ??= play.prepare(await download(`levels/${name}.json`));
  return levels[name];
}

/** What the cover says of each level: whether it is started, or its envelope is open. */
function savedGames(site) {
  const games = Object.entries(site.levels).map(([name, { seal }]) => {
    const game = storage.read(name);
    if (game?.seal !== seal) return [name, ''];
    return [name, game.envelope ? 'played' : game.isStarted ? 'continue' : ''];
  });
  return Object.fromEntries(games);
}

// The language: the address says it, or the last one that was chosen, or the one of the browser.

function firstLanguage(texts) {
  const asked = new URLSearchParams(location.search).get('lang');
  const browser = (navigator.languages ?? [navigator.language]).map((one) => one.slice(0, 2));
  return [asked, storage.read('language'), ...browser].find((one) => one in texts) ?? 'en';
}

function speak(language) {
  storage.write('language', language);
  const address = new URL(location);
  if (address.searchParams.has('lang')) {
    address.searchParams.set('lang', language);
    history.replaceState(null, '', address);
  }
  change({ language });
}

// The state changes only here, and then everything is drawn again.

function change(changes) {
  const before = state.screen;
  state = { ...state, ...changes };
  const { level, game, screen } = state;
  if (changes.game) storage.write(level.level, game);
  if (screen !== before) storage.write('last', screen === 'cover' ? null : level.level);
  show();
}

function show() {
  const { screen, game, photo, sharing, language, wide } = state;
  document.documentElement.lang = language;
  draw(app, page(state, act));
  const isGame = screen === 'game';
  const before = scene;
  scene = {
    place: isGame ? `${game.step} ${game.phase === 'search'}` : screen,
    moment: isGame ? `${game.phase} ${game.accusations.length}` : '',
    over: photo || String(Boolean(sharing)),
  };
  const isNew = (name) => scene[name] !== before[name];
  if (isNew('place')) centerTheMovement();
  if (!before.place || !Object.keys(scene).some(isNew)) return;
  if (isNew('place') || (isNew('moment') && !wide)) scrollTo(0, 0);
  // The focus goes to the new question, so nobody gets lost with the keyboard.
  const places = [...app.querySelectorAll('[data-focus]')];
  places[places.length - 1]?.focus({ preventScroll: true });
}

/** On a computer, the current movement is in the middle of the statement. */
function centerTheMovement() {
  for (const sheet of app.querySelectorAll('[data-top]')) sheet.scrollTop = 0;
  const bank = app.querySelector('[data-bank]');
  if (!bank) return;
  const row = bank.querySelector('.current');
  const middle = (bank.clientHeight - (row?.offsetHeight ?? 0)) / 2;
  const top = (element) => element.getBoundingClientRect().top;
  bank.scrollTop = row ? bank.scrollTop + top(row) - top(bank) - middle : 0;
}

const announce = (text) => {
  announcer.textContent = text;
};

// What the player does

function move(game) {
  const isSame = game.step === state.game.step;
  change({ game: { ...game, isStarted: true }, ...(isSame ? {} : { shown: '', taxShown: false }) });
}

/** What changes to play a level, or to see its envelope if it was open. */
async function open(name) {
  const level = await loadLevel(name);
  const saved = storage.read(name);
  const game = saved && play.canContinue(level, saved) ? saved : play.newGame(level);
  const envelope = game.envelope ? await loadEnvelope(level, game) : null;
  const screen = envelope ? 'envelope' : 'game';
  return { level, game, envelope, screen, shown: '', taxShown: false };
}

const act = {
  speak,
  highlight: (name) => state.highlighted !== name && change({ highlighted: name }),
  goHome: () => change({ screen: 'cover', failed: false, saved: savedGames(state.site) }),

  async play(name) {
    if (state.loading) return;
    change({ loading: name, failed: false });
    const changes = await open(name).catch(() => ({ failed: true }));
    change({ ...changes, loading: '' });
  },

  enter: (step) => move(play.enter(state.level, state.game, step)),
  choose: (payment) => change({ game: play.choose(state.level, state.game, payment) }),
  match: () => move(play.match(state.level, state.game, state.game.chosen)),
  matchNone: () => move(play.match(state.level, state.game, [])),
  searchAgain: () => move(play.searchAgain(state.game)),
  toggleTax: () => change({ taxShown: !state.taxShown }),

  advance() {
    announce('');
    move(play.advance(state.level, state.game));
  },
  doubt: () => move({ ...state.game, phase: 'reasons', reason: '' }),
  goBack: () => move({ ...state.game, phase: 'question' }),
  pick(reason) {
    const { game } = state;
    change({ game: { ...game, reason: game.reason === reason ? '' : reason } });
  },
  accuse() {
    move(play.accuse(state.level, state.game));
    const { title, sentence } = verdict({ ...state, t: state.texts[state.language] });
    announce(`${title}. ${sentence}`);
  },

  /** On a computer, another document takes the place of the invoice. On a phone, it opens. */
  see: (id) => (state.wide ? change({ shown: id }) : act.openPhoto(id)),
  openPhoto: (photo) => change({ photo, opener: document.activeElement }),

  async openEnvelope() {
    change({ failed: false });
    const { level, game } = state;
    const envelope = await loadEnvelope(level, game).catch(() => null);
    if (state.game !== game) return; // The player did something else meanwhile
    if (!envelope) change({ failed: true });
    else change({ envelope, screen: 'envelope', game: { ...game, envelope: true } });
  },
  playAgain() {
    storage.write(state.level.level, null);
    act.goHome();
  },

  async share() {
    const opener = document.activeElement;
    const { level, game, envelope, site, texts, language } = state;
    const t = texts[language];
    const count = String(Object.keys(level.invoices).length);
    const levelTitle = write(t.level_titles[level.level], { count });
    const address = site.address.replace(/^https:\/\/|\/$/g, '');
    const file = await picture({ t, level, game, envelope, address, levelTitle });
    const image = new File([file], 'bring-the-receipts.png', { type: 'image/png' });
    const isPhone = matchMedia('(pointer: coarse)').matches;
    const canShare = isPhone && Boolean(navigator.canShare?.({ files: [image] }));
    const sharing = { image, picture: URL.createObjectURL(image), canShare, copied: false };
    change({ sharing, opener });
  },
  async shareNow() {
    const { sharing, site, texts, language } = state;
    const text = `${texts[language].challenge} ${site.address}`;
    try {
      await navigator.share({ files: [sharing.image], text });
    } catch (error) {
      // To close the menu of the phone is not a problem. With any other, there are other ways.
      if (error.name !== 'AbortError') change({ sharing: { ...sharing, canShare: false } });
    }
  },
  async copyLink() {
    try {
      await navigator.clipboard.writeText(state.site.address);
      change({ sharing: { ...state.sharing, copied: true } });
      announce(state.texts[state.language].copied);
    } catch {
      // The address is also written there, to copy it by hand.
    }
  },

  close() {
    const { sharing, opener } = state;
    if (sharing) URL.revokeObjectURL(sharing.picture);
    change({ photo: '', sharing: null, opener: null });
    opener?.focus?.({ preventScroll: true });
  },
};

// The envelope

/** What the envelope had, and whether its seal is the one that was shown before the game. */
async function loadEnvelope(level, game) {
  const folder = `cases/${level.case}`;
  const [envelope, salt, answers] = await Promise.all([
    download(`${folder}/envelope.json`),
    download(`${folder}/salt.txt`, 'arrayBuffer'),
    download(`${folder}/answers.json`, 'arrayBuffer'),
  ]);
  return { ...envelope, sealIsRight: await checkSeal(game.seal, salt, answers) };
}

/** The seal is the SHA-256 of the salt followed by the answers. */
async function checkSeal(seal, ...files) {
  if (!globalThis.crypto?.subtle) return undefined; // Only in https or in this same computer
  const hash = await crypto.subtle.digest('SHA-256', await new Blob(files).arrayBuffer());
  const numbers = [...new Uint8Array(hash)];
  return numbers.map((number) => number.toString(16).padStart(2, '0')).join('') === seal;
}

// The start

async function start() {
  const [site, texts] = await Promise.all([download('site.json'), download('texts.json')]);
  state = {
    site,
    texts,
    language: firstLanguage(texts),
    wide: wideEnough.matches,
    screen: 'cover',
    highlighted: Object.keys(site.levels)[0],
    saved: savedGames(site),
    loading: '',
    failed: false,
    level: null,
    game: null,
    envelope: null,
    shown: '',
    photo: '',
    sharing: null,
    taxShown: false,
  };
  // Somebody who closed the page in the middle of a game goes back to it.
  const last = storage.read('last');
  if (last in site.levels) Object.assign(state, await open(last).catch(() => ({ failed: true })));
  state.wide = wideEnough.matches;
  show();
  wideEnough.addEventListener('change', () => change({ wide: wideEnough.matches, shown: '' }));
  addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && (state.photo || state.sharing)) act.close();
  });
}

start().catch(() => {
  document.getElementById('failed').hidden = false;
});
