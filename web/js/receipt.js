// The picture to share. It says how the player did, and never which errors there were.

import { money, write } from './format.js';
import { barsOf, isHard, matched, tally } from './game.js';

const [WIDTH, HEIGHT] = [1080, 1350];
const INK = '#17130A';
const BLUE = '#1C3FD1';
const RED = '#C2181F';
const PAPER = 780;
const [LEFT, RIGHT] = [50, PAPER - 50];
const title = (size) => `900 expanded ${size}px Archivo, Arial, sans-serif`;
const mono = (size, weight = 600) => `${weight} ${size}px "IBM Plex Mono", monospace`;

/** Returns the picture as a PNG file. */
export async function picture({ t, level, game, envelope, address, levelTitle }) {
  const fonts = [title(60), mono(30), mono(30, 700)];
  await Promise.all(fonts.map((font) => document.fonts.load(font).catch(() => null)));
  const canvas = document.createElement('canvas');
  Object.assign(canvas, { width: WIDTH, height: HEIGHT });
  const pen = canvas.getContext('2d');
  const { proven, cents, falseOnes, wrongReasons } = tally(level, game);

  function text(words, x, y, font, colour = INK, align = 'center') {
    Object.assign(pen, { font, fillStyle: colour, textAlign: align });
    pen.fillText(words, x, y, RIGHT - LEFT);
  }
  function dashes(y) {
    Object.assign(pen, { strokeStyle: INK, lineWidth: 4 });
    pen.setLineDash([13, 9]);
    pen.beginPath();
    pen.moveTo(LEFT, y);
    pen.lineTo(RIGHT, y);
    pen.stroke();
    pen.setLineDash([]);
  }
  function paper(colour) {
    pen.fillStyle = colour;
    pen.beginPath();
    pen.moveTo(0, 0);
    pen.lineTo(PAPER, 0);
    pen.lineTo(PAPER, 1030);
    for (let x = PAPER; x > 0; x -= 26) {
      pen.lineTo(x - 13, 1046);
      pen.lineTo(x - 26, 1030);
    }
    pen.fill();
  }

  pen.fillStyle = '#FFC72E';
  pen.fillRect(0, 0, WIDTH, HEIGHT);
  pen.save();
  pen.translate(141, 86);
  pen.rotate(-0.02);
  pen.translate(16, 18);
  paper('rgba(23, 19, 10, 0.18)');
  pen.translate(-16, -18);
  paper('#FFFFFF');

  const middle = PAPER / 2;
  const progress = (number, count) =>
    write(t.progress, { number: String(number), count: String(count) });
  text('bring the receipts', middle, 100, title(60));
  text(levelTitle, middle, 150, mono(30));
  dashes(190);
  text(t.errors_proven, middle, 256, mono(32, 700));
  text(progress(proven.size, envelope.errors.length), middle, 404, title(146), BLUE);
  dashes(452);
  const { number, count } = matched(level, game);
  const rows = [
    [t.money_found, money(cents)],
    [t.false_accusations, falseOnes],
    isHard(level) ? [t.payments_matched, progress(number, count)] : [t.wrong_reasons, wrongReasons],
  ];
  rows.forEach(([name, value], i) => {
    text(name, LEFT, 514 + i * 50, mono(30), INK, 'left');
    text(String(value), RIGHT, 514 + i * 50, mono(30, 700), INK, 'right');
  });
  pen.fillStyle = INK;
  pen.fillRect(LEFT, 650, RIGHT - LEFT, 7);

  const bars = barsOf(level, game, envelope);
  const step = (RIGHT - LEFT) / bars.length;
  const width = step * 0.62;
  bars.forEach((bar, i) => {
    const x = LEFT + i * step + (step - width) / 2;
    if (bar === 'missed') {
      Object.assign(pen, { strokeStyle: INK, lineWidth: Math.min(5, width / 3) });
      const edge = pen.lineWidth / 2;
      pen.strokeRect(x + edge, 685 + edge, width - 2 * edge, 190 - 2 * edge);
    } else {
      pen.fillStyle = { proven: BLUE, false: RED, fine: INK }[bar];
      pen.fillRect(x, 685, width, bar === 'false' ? 110 : 190);
    }
  });
  text(t.bars, middle, 934, mono(26));
  text(t.bar_colours, middle, 972, mono(24));
  pen.restore();
  text(t.challenge, WIDTH / 2, 1232, title(60));
  text(address, WIDTH / 2, 1296, mono(30));
  return new Promise((done) => canvas.toBlob(done, 'image/png'));
}
