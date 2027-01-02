// A game: which step comes next, which payments go where and what is accused.
//
// Nothing here says what is an error. Every answer comes from the judge, in the data of the level,
// and this only looks for it. A game is plain data, so it can be saved, and no function changes it:
// each one returns another game.

const TWO_INVOICES = ['duplicate_invoice', 'duplicate_payment'];

/** The data of a level, ready to look for things in it. */
export function prepare(data) {
  return { ...data, movements: new Map(data.bank.map((movement) => [movement.id, movement])) };
}

export const isHard = (level) => level.level === 'hard';
export const isPayment = (level, step) => level.movements.has(step);
export const isNote = (level, step) => step in level.notes;
/** What a step is about: an invoice or a credit note. */
export const paperOf = (level, step) => level.invoices[step] ?? level.notes[step];

export function newGame(level) {
  const game = { seal: level.seal, done: [], pairs: {}, leftOver: [], accusations: [] };
  return enter(level, { ...game, envelope: false }, level.steps[0]);
}

export const stepsOf = (level, game) => [...level.steps, ...game.leftOver];

/** The documents of a step. In the hard level, its payments are the ones that the player chose. */
export function documentsOf(level, game, step) {
  if (isPayment(level, step)) return [step];
  const others = isHard(level) ? game.pairs[step] : paperOf(level, step).documents;
  return [step, ...(others ?? [])];
}

/** The step that has a payment, if any. */
export function ownerOf(level, game, payment) {
  const owners = isHard(level) ? Object.keys(game.pairs) : level.steps;
  return owners.find(
    (step) => step !== payment && documentsOf(level, game, step).includes(payment),
  );
}

// What is accused

/** In the reasons about two invoices, the other one is also part of the proof. */
function accused(level, game, step, reason) {
  const documents = documentsOf(level, game, step);
  const invoice = level.invoices[step];
  if (!invoice || !TWO_INVOICES.includes(reason)) return documents;
  const others = invoice.same_order.length ? invoice.same_order : invoice.twins;
  if (reason === 'duplicate_invoice') return [...documents, ...others];
  const theirs = others.flatMap((other) =>
    documentsOf(level, game, other).filter(
      (one) => !isPayment(level, one) || !level.movements.get(one).came_in,
    ),
  );
  return [...new Set([...documents, ...theirs])];
}

/** What the judge says. The documents that are not in the data do not go together. */
function answer(level, { documents, reason }) {
  const key = [...documents].sort().join(' ');
  const answers = level.answers[key];
  if (!answers) return { result: 'not_proven', said: level.not_together, subject: key };
  const [result, said, subject, error] = answers[level.reasons.indexOf(reason)];
  return { result, said, subject, error };
}

/** Every accusation with its answer. An error can be proven only once. */
export function answered(level, game) {
  const proven = new Set();
  return game.accusations.map((accusation) => {
    const found = { ...accusation, ...answer(level, accusation) };
    if (found.result !== 'proven') return found;
    if (proven.has(found.error)) return { ...found, result: 'already' };
    proven.add(found.error);
    return { ...found, cents: level.proofs[found.error].cents };
  });
}

/**
 * What counts, as in the score of the judge. To accuse the same thing twice, with the same reason,
 * counts only once. But what was not proven at first can be proven later.
 */
export function tally(level, game) {
  const seen = new Set();
  const lines = answered(level, game).filter(({ reason, subject, result, error }) => {
    const key = `${reason} ${subject} ${error === undefined ? result : 'proven'}`;
    return !seen.has(key) && seen.add(key);
  });
  const count = (result) => lines.filter((line) => line.result === result).length;
  const proven = lines.filter((line) => line.result === 'proven');
  return {
    lines,
    proven: new Set(proven.map((line) => line.error)),
    cents: proven.reduce((sum, line) => sum + line.cents, 0),
    falseOnes: count('not_proven'),
    wrongReasons: count('wrong_type'),
  };
}

/** The last answer of the judge in a step. */
export const verdictOf = (level, game, step = game.step) =>
  answered(level, game).filter((one) => one.step === step).pop();

/** The accusation that proved an error in a step. */
export const proofOf = (level, game, step) =>
  answered(level, game).find((one) => one.step === step && one.error !== undefined);

/** Each payment that is right where the player put it. It counts only the ones with an invoice. */
export function matched(level, game) {
  const mine = level.bank.filter((movement) => movement.right_steps.length);
  // An invoice was paid twice, and the second payment was left alone: it proves the error too.
  const proofs = answered(level, game).filter((one) => one.result === 'proven');
  const right = mine.filter(({ id, right_steps: steps }) => {
    const owner = ownerOf(level, game, id);
    return owner ? steps.includes(owner) : proofs.some((one) => one.step === id);
  });
  // Nobody can tell apart the payments of two equal invoices, but each one has its own.
  const extra = Object.entries(game.pairs).map(([step, payments]) => {
    const here = right.filter((movement) => payments.includes(movement.id)).length;
    const expected = paperOf(level, step).documents.filter((one) => isPayment(level, one)).length;
    return Math.max(0, here - expected);
  });
  return { number: right.length - extra.reduce((sum, one) => sum + one, 0), count: mine.length };
}

/** One bar for each thing that is reviewed: proven, missed, false or fine. */
export function barsOf(level, game, envelope) {
  const { lines, proven } = tally(level, game);
  const barOf = (step) =>
    level.bars.includes(step) ? step : level.movements.get(step).right_steps[0];
  const wrong = lines.filter((one) => one.result === 'not_proven').map((one) => barOf(one.step));
  return level.bars.map((step) => {
    const error = envelope.errors.findIndex((one) => one.step === step);
    if (error >= 0) return proven.has(error) ? 'proven' : 'missed';
    return wrong.includes(step) ? 'false' : 'fine';
  });
}

// The moves of the player

const without = (list, others) => list.filter((one) => !others.includes(one));
const including = (list, one) => (list.includes(one) ? list : [...list, one]);

export function enter(level, game, step) {
  const searches = isHard(level) && !isPayment(level, step) && !game.pairs[step];
  const phase = proofOf(level, game, step) ? 'verdict' : searches ? 'search' : 'question';
  return { ...game, step, phase, reason: '', chosen: game.pairs[step] ?? [] };
}

function leftOver(level, game) {
  return level.bank.map(({ id }) => id).filter((id) => !ownerOf(level, game, id));
}

/** The step is reviewed: go to the next one that is not. */
export function advance(level, game) {
  const next = { ...game, done: including(game.done, game.step) };
  if (isHard(level) && level.steps.every((step) => next.done.includes(step))) {
    next.leftOver = leftOver(level, next);
  }
  const steps = stepsOf(level, next);
  const here = steps.indexOf(next.step);
  const order = [...steps.slice(here + 1), ...steps.slice(0, here + 1)];
  const step = order.find((one) => !next.done.includes(one));
  return step ? enter(level, next, step) : { ...next, phase: 'finished', reason: '' };
}

/** A payment that already proved an error does not move. */
export const isFixed = (level, game, payment) =>
  answered(level, game).some(
    (one) => one.error !== undefined && one.documents.includes(payment),
  );

export function choose(level, game, payment) {
  if (isFixed(level, game, payment)) return game;
  const chosen = game.chosen.includes(payment)
    ? without(game.chosen, [payment])
    : [...game.chosen, payment];
  return { ...game, chosen };
}

/** Put the payments in this step. The invoices that lose one are asked again. */
export function match(level, game, payments) {
  const pairs = {};
  const losers = [];
  for (const [step, mine] of Object.entries(game.pairs)) {
    if (step === game.step) continue;
    const kept = without(mine, payments);
    if (kept.length < mine.length) losers.push(step);
    if (kept.length || kept.length === mine.length) pairs[step] = kept;
  }
  pairs[game.step] = payments;
  const done = without(game.done, [...losers, ...payments]);
  const next = { ...game, pairs, done, phase: 'question', reason: '' };
  return game.leftOver.length ? { ...next, leftOver: leftOver(level, next) } : next;
}

export const searchAgain = (game) => ({
  ...game,
  phase: 'search',
  chosen: game.pairs[game.step] ?? [],
});

/** Accuse of the chosen reason. If there is a problem of another type, the step is not reviewed. */
export function accuse(level, game) {
  const { step, reason } = game;
  const accusation = { step, reason, documents: accused(level, game, step, reason) };
  const next = { ...game, phase: 'verdict', accusations: [...game.accusations, accusation] };
  const { result } = verdictOf(level, next);
  return result === 'wrong_type' ? next : { ...next, done: including(game.done, step) };
}

// A saved game

/** Whether a game that was saved can go on with this level. */
export function canContinue(level, game) {
  const known = (one) => level.movements.has(one) || Boolean(paperOf(level, one));
  try {
    return (
      game.seal === level.seal &&
      stepsOf(level, game).includes(game.step) &&
      ['search', 'question', 'reasons', 'verdict', 'finished'].includes(game.phase) &&
      [...game.done, ...game.leftOver, ...game.chosen].every(known) &&
      Object.entries(game.pairs).every(([step, mine]) => known(step) && mine.every(known)) &&
      game.accusations.every(
        (one) => level.reasons.includes(one.reason) && [one.step, ...one.documents].every(known),
      ) &&
      (game.phase !== 'verdict' || Boolean(verdictOf(level, game)))
    );
  } catch {
    return false;
  }
}
