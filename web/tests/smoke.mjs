// Browser smoke test of the page: node web/tests/smoke.mjs [--browser chrome|edge] [--shots DIR] [--dir DIR --path SUBPATH]
// Sub-path check: --dir PARENT --path softlock/ serves PARENT (it needs an index.html) and opens
// http://127.0.0.1:8765/softlock/, to confirm that every URL of the page is relative.
// Starts `softlock serve --port 8765`, drives headless Chrome or Edge over the DevTools
// protocol and plays the first level. Not part of `node --test`: it needs a real browser.
// Exit codes: 0 ok, 1 an assertion failed, 3 no browser found.
import { spawn } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { findBrowser, killTree, launch, sleep } from './cdp.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const PORT = 8765;
const BASE = `http://127.0.0.1:${PORT}/${(process.argv.includes('--path') ? process.argv[process.argv.indexOf('--path') + 1] : '').replace(/^\/+/, '')}`;

function option(name) {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : undefined;
}

class Failure extends Error {}
function check(ok, what) {
  if (!ok) throw new Failure(what);
}

function startServer(port = PORT, dir = null) {
  const exe = join(ROOT, '.venv', 'Scripts', 'softlock.exe');
  const [cmd, args] = existsSync(exe) ? [exe, []] : ['softlock', []];
  const proc = spawn(cmd, [...args, 'serve', '--port', String(port), ...(dir ? ['--dir', dir] : [])], {
    cwd: ROOT,
    env: { ...process.env, DO_NOT_TRACK: '1', RELATE_TELEMETRY: '0' },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let out = '';
  let err = '';
  proc.stdout.on('data', (d) => { out += d; });
  proc.stderr.on('data', (d) => { err += d; });
  const ready = (async () => {
    for (let i = 0; i < 100; i++) {
      if (out.includes('serving ')) return;
      if (proc.exitCode !== null) throw new Failure(`softlock serve exited: ${err.trim() || out.trim()}`);
      await sleep(100);
    }
    throw new Failure('softlock serve did not start within 10 s');
  })();
  return { proc, ready };
}

async function main() {
  const wanted = option('--browser');
  const browser = findBrowser(wanted ? [wanted] : undefined);
  if (!browser) {
    console.log('smoke: no Chrome or Edge found');
    return 3;
  }
  const server = startServer(PORT, option('--dir') ?? null);
  let bare = null;
  const extraServers = [];
  const extraDirs = [];
  // A copy of web/ without its tests, for the sites broken on purpose (never the committed files).
  const copySite = (dir, keep) => {
    rmSync(dir, { recursive: true, force: true });
    cpSync(join(ROOT, 'web'), dir, { recursive: true, filter: (src) => !/[\\/]web[\\/]tests([\\/]|$)/.test(src) && keep(src) });
  };
  const bareDir = join(ROOT, '.tmp', 'smoke-site-without-vendor');
  let page = null;
  try {
    await server.ready;
    page = await launch(browser.exe, { tmpRoot: join(ROOT, '.tmp') });
    const problems = [];
    page.on((method, p) => {
      if (method === 'Runtime.consoleAPICalled' && p.type === 'error') {
        problems.push(`console.error: ${p.args.map((a) => a.value ?? a.description).join(' ')}`);
      } else if (method === 'Runtime.exceptionThrown') {
        problems.push(`exception: ${p.exceptionDetails.exception?.description ?? p.exceptionDetails.text}`);
      } else if (method === 'Log.entryAdded' && p.entry.level === 'error') {
        problems.push(`log error: ${p.entry.text} ${p.entry.url ?? ''}`.trim());
      } else if (method === 'Network.loadingFailed' && !p.canceled) {
        problems.push(`network failure: ${p.errorText} (request ${p.requestId})`);
      } else if (method === 'Network.responseReceived' && p.response.status >= 400) {
        problems.push(`HTTP ${p.response.status}: ${p.response.url}`);
      }
    });
    await page.send('Runtime.enable');
    await page.send('Log.enable');
    await page.send('Network.enable');
    await page.send('Page.enable');
    await page.send('Page.navigate', { url: BASE });

    const ev = page.evaluate;
    // How the page's start ends: 'resolved', 'rejected', or why neither happened.
    const settle = () => ev(`(async () => {
      for (let i = 0; i < 200 && !window.softlockReady; i++) await new Promise((r) => setTimeout(r, 25));
      if (!window.softlockReady) return 'softlockReady never appeared';
      return Promise.race([
        window.softlockReady.then(() => 'resolved', () => 'rejected'),
        new Promise((r) => setTimeout(() => r('pending after 10 s'), 10000)),
      ]);
    })()`);
    const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)}).textContent.trim()`);
    const buttons = () => ev(`[...document.querySelectorAll('#moves button')].map((b) => b.dataset.label)`);
    const shown = () => ev(`[...document.querySelectorAll('#moves button .label')].map((b) => b.textContent.trim())`);
    const idle = () => ev(`(async () => {
      for (let i = 0; i < 200 && document.querySelector('main').getAttribute('aria-busy') === 'true'; i++)
        await new Promise((r) => setTimeout(r, 25));
      return document.querySelector('main').getAttribute('aria-busy') !== 'true';
    })()`);
    const click = async (label) => {
      const found = await ev(`(() => {
        const b = [...document.querySelectorAll('#moves button')].find((x) => x.dataset.label === ${JSON.stringify(label)});
        if (!b) return false;
        b.click();
        return true;
      })()`);
      check(found, `move button '${label}' exists`);
      check(await idle(), 'the page finishes the move');
    };
    const logCount = () => ev(`Number(document.querySelector('#log-count').textContent)`);
    // Keyboard: focus an element, then press Enter as a real key event (not a scripted click).
    const enter = async (focusExpr) => {
      check(await ev(`(() => { const x = ${focusExpr}; if (!x) return false; x.focus(); return document.activeElement === x; })()`),
        `${focusExpr} can take focus`);
      const key = { key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 };
      await page.send('Input.dispatchKeyEvent', { type: 'keyDown', text: '\r', ...key });
      await page.send('Input.dispatchKeyEvent', { type: 'keyUp', ...key });
      await sleep(20);
      check(await idle(), `the page finishes Enter on ${focusExpr}`);
    };
    const focused = () => ev(`(() => { const a = document.activeElement;
      if (!a || a === document.body) return 'body';
      if (a.closest('#moves') && a.matches('button')) return 'move ' + [...document.querySelectorAll('#moves button')].indexOf(a);
      return a.id ? '#' + a.id : a.tagName.toLowerCase(); })()`);

    // The scene: a real mouse click (hit-tested by the browser) on the middle of an element of
    // the map; for a corridor, on the middle of its line. Does not wait for the move to end.
    const mapPress = async (sel) => {
      const pt = await ev(`(() => { const n = document.querySelector(${JSON.stringify(sel)});
        if (!n) return null;
        n.scrollIntoView({ block: 'center', inline: 'center' });
        if (n.getTotalLength) {
          const p = n.getPointAtLength(n.getTotalLength() / 2).matrixTransform(n.getScreenCTM());
          return [p.x, p.y];
        }
        const r = n.getBoundingClientRect();
        return [r.left + r.width / 2, r.top + r.height / 2]; })()`);
      check(pt, `${sel} is on the map`);
      const at = { x: pt[0], y: pt[1], button: 'left', clickCount: 1 };
      await page.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: pt[0], y: pt[1] });
      await page.send('Input.dispatchMouseEvent', { type: 'mousePressed', ...at });
      await page.send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...at });
    };
    const mapClick = async (sel) => {
      await mapPress(sel);
      await sleep(20);
      check(await idle(), `the page finishes the click on ${sel}`);
    };
    const hero = () => ev(`document.querySelector('#map .hero')?.dataset.room ?? null`);
    const here = () => ev(`document.querySelector('#map').getAttribute('aria-label')`); // 'Dungeon map. You are in X.'
    const busy = () => ev(`document.querySelector('main').getAttribute('aria-busy') === 'true'`);
    const keyGone = () => ev(`document.querySelector('#map .item[data-item="kitchen/key#0"]').classList.contains('gone')`);
    const passage = (id) => `#map .hit[data-passage=${JSON.stringify(id)}]`;
    const CELLAR = passage('cellar->kitchen / kitchen->cellar');
    const loaded = async () => {
      const ready = await ev(`(async () => {
        for (let i = 0; i < 300 && !window.softlockReady; i++) await new Promise((r) => setTimeout(r, 50));
        if (!window.softlockReady) return 'window.softlockReady never appeared';
        try { await window.softlockReady; return 'ok'; } catch (e) { return 'softlockReady rejected: ' + e.message; }
      })()`);
      check(ready === 'ok', `page ready (${ready}); #error: ${await text('#error').catch(() => '?')}`);
    };

    await loaded();
    check(await focused() === 'body', `loading the page takes no focus (got ${await focused()})`);
    const shots = option('--shots');
    if (shots) mkdirSync(shots, { recursive: true });
    const shoot = async (name, sizes) => {
      if (!shots) return;
      await ev(`document.activeElement?.blur()`); // no focus ring in the pictures
      await sleep(900); // let a slide-in or a burst of light end
      for (const [w, h] of sizes) {
        const size = await page.screenshot(join(shots, `${name}-${w}.png`), w, h);
        check(size.scrollWidth <= w, `no horizontal page scroll at ${w} px (page is ${size.scrollWidth} px wide)`);
        console.log(`shot ${name} ${w}x${h}: page ${size.scrollWidth}x${size.scrollHeight}`);
      }
      await page.send('Emulation.clearDeviceMetricsOverride');
      await sleep(300); // the page is laid out for the window again
    };
    const BOTH = [[1440, 900], [390, 844]];
    const pickVersion = async (v) => {
      await ev(`(() => { const r = document.querySelector('#version input[value=${v}]'); r.checked = true;
        r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
      await sleep(50);
      check(await idle(), `the page finishes loading the ${v} version`);
    };
    const press = async (sel) => {
      check(await ev(`!document.querySelector(${JSON.stringify(sel)}).disabled`), `${sel} is enabled`);
      await ev(`document.querySelector(${JSON.stringify(sel)}).click()`);
      await sleep(20);
      check(await idle(), `the page finishes ${sel}`);
    };
    const trapRooms = () => ev(`[...document.querySelectorAll('#map g.room.trap')].map((g) => g.dataset.room)`);
    const badgeOf = (label) => ev(`(() => {
      const b = [...document.querySelectorAll('#moves button')].find((x) => x.dataset.label === ${JSON.stringify(label)});
      return b ? (b.querySelector('.badge')?.textContent ?? '') : null;
    })()`);
    const STUCK = 'You are stuck: the goal cannot be reached from here.';
    const verdict = async () => [await text('#verdict .headline'), await text('#verdict .detail')];
    const marks = (cls) => ev(`[...document.querySelectorAll('#graph .g-state${cls}')].map((g) => Number(g.dataset.state)).sort((a, b) => a - b)`);
    const you = () => ev(`Number(document.querySelector('#graph .g-state[aria-current]')?.dataset.state ?? -1)`);
    const count = (sel) => ev(`document.querySelectorAll(${JSON.stringify(sel)}).length`);
    let b;
    let startLog;

    // The scenario on the first level: play with the buttons, check it, replay the fatal move.
    // Runs twice: as is, and again with prefers-reduced-motion (`still`, no pictures).
    const scenario = async (still) => {
    const snap = still ? async () => {} : shoot;
    // 1. the first level, broken version, at the start
    check(await ev(`document.querySelector('#version input[value=broken]').checked`), 'the broken version is selected');
    b = await buttons();
    check(b.length === 1 && b[0] === 'take key in kitchen', `one move 'take key in kitchen' (got ${JSON.stringify(b)})`);
    check(JSON.stringify(await shown()) === '["Take the key"]', `the button reads 'Take the key' (got ${JSON.stringify(await shown())})`);
    check((await marks('')).length === 5 && await you() === 0, `the graph shows 5 states, the player at the start (got ${await marks('')}, ${await you()})`);
    check(await count('#graph .safe, #graph .trap, #graph .g-link.fatal') === 0 && !(await text('#graph-legend')).includes('trap')
      && !(await text('#legend')).includes('trap'), 'nothing about traps is in the graph or the legends before the check');
    check(await text('#graph-count') === '5 situations, 5 moves', `graph count (got '${await text('#graph-count')}')`);
    check(await text('#about') === 'Two locked doors and a single key.', `what the level is about (got '${await text('#about')}')`);
    check(await ev(`document.querySelector('#loading').hidden && document.querySelector('#query').hidden`), 'nothing is loading and no query is shown yet');
    check(await text('#pockets') === '—', `#pockets is '—' (got '${await text('#pockets')}')`);
    startLog = await logCount();
    check(startLog > 0, 'the query log lists the queries of the first load');
    check(await hero() === 'kitchen', `the hero stands in the kitchen (got ${await hero()})`);
    check(await count('#map .hero .h-cloak-trim') === 1 && await count('#map #dg-stone-light') === 1,
      'the dungeon renders the traveller and room lighting');
    check(await ev(`document.querySelectorAll('#map .trap, #map .mist.on, #map .trap-mark.on, #map .fatal-sign, #map .dead, #map .doom').length`) === 0
      && await ev(`document.querySelector('#banner').hidden`), 'nothing about traps is drawn before the check');
    await snap('okd-start', BOTH);

    // 2. take the key
    await click('take key in kitchen');
    check((await text('#pockets')).includes('key'), `#pockets contains key (got '${await text('#pockets')}')`);
    check(await text('#status') === 'Moves: 1', `status 'Moves: 1' (got '${await text('#status')}')`);
    check(await you() === 1 && await count('#graph .g-link.walked') === 1, `the graph follows: state 1, one walked line (got ${await you()})`);
    check(await text('#graph-note') === 'You are in kitchen, carrying key.', `the line under the graph (got '${await text('#graph-note')}')`);
    b = await buttons();
    check(b.length === 2, `two move buttons after taking the key (got ${JSON.stringify(b)})`);
    check(await keyGone(), 'the key has left the kitchen floor');
    await snap('okd-key', BOTH);

    // 3. a move, then undo twice
    await click('open kitchen->cellar');
    check(await text('#status') === 'Moves: 2', `status 'Moves: 2' (got '${await text('#status')}')`);
    check(await hero() === 'cellar', `the hero is in the cellar (got ${await hero()})`);
    check(await ev(`document.querySelector('#map .door[data-door="kitchen->cellar"]').dataset.look`) === 'open', 'the cellar door stands open');
    check(await ev(`document.querySelectorAll('#map .trap, #map .mist.on, #map .fatal-sign, #map .dead, #map .doom').length`) === 0
      && await ev(`document.querySelector('#banner').hidden`), 'in the trap, unchecked: still nothing about traps');
    for (let i = 0; i < 2; i++) {
      await ev(`document.querySelector('#undo').click()`);
      check(await idle(), 'the page finishes undo');
    }
    b = await buttons();
    check(b.length === 1, `one move button after two undos (got ${JSON.stringify(b)})`);
    check(await text('#status') === 'Moves: 0', `status 'Moves: 0' after two undos (got '${await text('#status')}')`);

    // keyboard focus survives an action: Enter on a move, then on Undo, lands on the first move
    await enter(`document.querySelector('#moves button')`);
    check(await text('#status') === 'Moves: 1', `Enter on a move makes it (got '${await text('#status')}')`);
    check(await focused() === 'move 0', `after a move, focus is on the first move (got ${await focused()})`);
    await enter(`document.querySelector('#undo')`);
    check(await text('#status') === 'Moves: 0', `Enter on Undo undoes (got '${await text('#status')}')`);
    check(await focused() === 'move 0', `after Undo, focus is on the first move (got ${await focused()})`);

    // 4. two clicks on the same button in one task count once
    await ev(`(() => { const b = document.querySelector('#moves button'); b.click(); b.click(); })()`);
    check(await idle(), 'the page finishes the double click');
    await sleep(200);
    check(await text('#status') === 'Moves: 1', `a double click counts once (got '${await text('#status')}')`);

    // 5. switching to the fixed version starts a new game and a new log
    const before = await logCount();
    await ev(`(() => { const r = document.querySelector('#version input[value=fixed]'); r.checked = true;
      r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(50);
    check(await idle(), 'the page finishes loading the fixed version');
    check(await text('#status') === 'Moves: 0', `status 'Moves: 0' after switching (got '${await text('#status')}')`);
    const after = await logCount();
    check(after === startLog && after < before, `log restarted (${before} before, ${after} after, ${startLog} at start)`);
    check(await text('#error') === '', `no error shown (got '${await text('#error')}')`);

    // Check level, highlights, walkthrough and the fatal-move replay
    await pickVersion('broken');
    // check 1: verdict, findings, trap room (Check level by keyboard: it disables itself, so
    // focus moves on to the next control, Show walkthrough)
    await enter(`document.querySelector('#check')`);
    check(await focused() === '#walkthrough', `after Check level, focus is on Show walkthrough (got ${await focused()})`);
    check(JSON.stringify(await verdict()) === '["1 move makes this level unwinnable","SOFTLOCK (5 states, 2 trap states, 1 fatal move)"]',
      `verdict (got ${JSON.stringify(await verdict())})`);
    const findings = await text('#findings');
    check(findings.includes('Open the door from kitchen to cellar'), `findings name the fatal move (got '${findings}')`);
    check(findings.includes('key is spent, but the way from kitchen to garden still needs it'), `findings say why (got '${findings}')`);
    const traps = await marks('.trap');
    check(traps.length === 2 && (await marks('.safe')).length === 2 && (await marks('.goal')).length === 1, `the graph shows 2 traps, 2 safe states and the goal (got ${traps})`);
    check(await count('#graph .g-link.fatal') === 1 && await text('#graph-count') === '5 situations, 5 moves, 2 traps', 'one fatal line in the graph');
    check(await ev(`document.querySelector('#graph .g-state.trap').getAttribute('aria-label')`).then((l) => l.endsWith('(trap: the goal can no longer be reached)')),
      'a trap says so in its name');
    check((await text('#query-text')).startsWith('MATCH (a:State)-[m:MOVE]->(b:State)') && (await text('#query-caption')).startsWith('A path to the goal before the move, none after it. Asked in this tab: 1 row in') && (await text('#query-text')).includes('NOT EXISTS'),
      `the query is shown (got '${await text('#query-caption')}')`);
    check((await text('#legend')).includes('leads into a trap'), 'the legend of the map now names the trap');
    check(JSON.stringify(await trapRooms()) === '["cellar"]', `only cellar is a trap room (got ${JSON.stringify(await trapRooms())})`);
    check(await ev(`document.querySelector('#map g.room[data-room=cellar] title').textContent.endsWith(' (trap)')`),
      'the cellar title ends with (trap)');
    check(await ev(`document.querySelector('#check').disabled && document.querySelector('#check').textContent === 'Checked'`),
      '#check reads Checked and is disabled');
    // check 2: the fatal badge
    await click('take key in kitchen');
    check((await badgeOf('open kitchen->cellar')).includes('leads into a trap'), `the fatal move has the badge (got '${await badgeOf('open kitchen->cellar')}')`);
    check(await badgeOf('open kitchen->garden') === '', `the good move has no badge (got '${await badgeOf('open kitchen->garden')}')`);
    check(await keyGone(), 'the taken key is gone from the kitchen');
    check(await ev(`document.querySelectorAll('#map .fatal-sign').length`) === 1, 'one warning sign on the map, at the fatal door');
    // check 3: into the trap and back
    await click('open kitchen->cellar');
    check(await text('#status') === STUCK, `stuck status (got '${await text('#status')}')`);
    check(await ev(`document.querySelector('#map .hero').classList.contains('stuck') && document.querySelector('#map g.room[data-room=cellar]').classList.contains('doom')`),
      'the hero is down and the cellar is lit red');
    check(await ev(`!document.querySelector('#banner').hidden && document.querySelector('#banner').textContent`) === STUCK, 'the banner over the scene says stuck');
    check(await ev(`document.querySelector('#map .door[data-door="kitchen->garden"]').dataset.look`) === 'locked'
      && await ev(`document.querySelectorAll('#map .dead, #map .dim').length`) === 0, 'being stuck judges no door and no corridor');
    await press('#undo');
    check(await ev(`document.querySelector('#banner').hidden && !document.querySelector('#map .hero').classList.contains('stuck') && !document.querySelector('#map .doom')`),
      'undo takes the stuck effects away');
    check(await hero() === 'kitchen', `undo puts the hero back in the kitchen (got ${await hero()})`);
    check(await text('#status') === 'Moves: 1', `status 'Moves: 1' after undo (got '${await text('#status')}')`);
    check((await badgeOf('open kitchen->cellar')).includes('leads into a trap'), 'the badge is back after undo');
    await press('#undo');
    check(!(await keyGone()), 'undo puts the key back in the kitchen');
    // check 4: Play it
    await press('#findings button.play');
    check(await text('#status') === STUCK, `Play it ends stuck (got '${await text('#status')}')`);
    check((await marks('.trap')).includes(await you()) && await count('#graph .g-link.walked') === 2, `the graph shows the player in a trap (got ${await you()})`);
    check(await ev(`document.querySelector('#status').dataset.kind`) === 'stuck', 'status kind is stuck');
    check(await ev(`document.querySelector('#undo').disabled === false`), 'undo is enabled after Play it');
    await press('#undo');
    check(await text('#status') === 'Moves: 1', `Play it made 2 moves (got '${await text('#status')}' after one undo)`);
    await click('open kitchen->cellar');
    // check 5: walkthrough
    await press('#walkthrough');
    const steps = await ev(`[...document.querySelectorAll('#walk li')].map((li) => li.textContent)`);
    check(JSON.stringify(steps) === JSON.stringify(['Take the key in kitchen', 'Open the door from kitchen to garden']), `walkthrough steps (got ${JSON.stringify(steps)})`);
    check(await text('#walk h3') === 'One way to win (2 moves)', `walkthrough heading (got '${await text('#walk h3')}')`);
    check(await hero() === 'cellar' && (await here()).endsWith('You are in cellar.'), `Play it leaves the hero in the cellar (got ${await hero()})`);
    await snap('okd-stuck', BOTH);
    // check 6: another version clears everything
    await pickVersion('fixed');
    check(await text('#verdict') === '' && await text('#findings') === '' && await text('#walk') === '',
      'verdict, findings and walkthrough are empty after switching');
    check((await trapRooms()).length === 0, 'no trap room after switching');
    check((await marks('')).length === 10 && await count('#graph .safe, #graph .trap, #graph .g-link.fatal') === 0 && await ev(`document.querySelector('#query').hidden`),
      'the graph of the fixed version is there, unchecked');
    check(await ev(`document.querySelectorAll('#map .hero').length`) === 1 && await hero() === 'kitchen'
      && await ev(`document.querySelector('#banner').hidden && document.querySelectorAll('#map .stuck, #map .doom, #map .dead, #map .fatal-sign, .flyer').length === 0`),
      'a level switch leaves one hero at the start and no effect behind');
    check(await ev(`!document.querySelector('#check').disabled && document.querySelector('#check').textContent === 'Check level'`),
      '#check is enabled again');
    await press('#check');
    check(JSON.stringify(await verdict()) === '["No trap in this level","OK (10 states, no softlocks)"]', `fixed verdict (got ${JSON.stringify(await verdict())})`);
    check((await marks('.trap')).length === 0 && (await text('#query-caption')).endsWith('ms') && (await text('#query-caption')).includes('Asked in this tab: 0 rows in'), 'no trap in the graph, 0 rows');
    };

    await scenario(false);

    // Apply the paired fix directly from the finding and replay the cellar route to the goal.
    await pickVersion('broken');
    await press('#check');
    check((await text('#findings')).includes('Add one more key in the kitchen'), 'the finding describes the exact fix');
    await press('#findings button.fix-replay');
    check(await text('#error') === '', 'the fixed replay runs without errors');
    check((await verdict())[1] === 'OK (10 states, no softlocks)', 'Relate rechecks the fixed rules');
    check(await hero() === 'garden' && await text('#status') === 'You reached the goal in 5 moves.',
      'the fixed replay ends at the goal via the cellar');
    check(await ev(`document.querySelector('#map .door[data-door="kitchen->cellar"]').dataset.look`) === 'open',
      'the fixed replay still uses the original fatal door');

    // The scene itself, played with the mouse (the broken version again).
    await pickVersion('broken');
    // the key on the floor is a button: a click takes it
    check(await ev(`document.querySelector('#map .item[data-item="kitchen/key#0"]').getAttribute('aria-label')`) === 'Take the key',
      'the key on the map is named after its move');
    check(await ev(`document.querySelector(${JSON.stringify(CELLAR)}).getAttribute('tabindex')`) === null, 'a locked door is not a button');
    await mapClick('#map .item[data-item="kitchen/key#0"]');
    check((await text('#pockets')).includes('key') && await text('#status') === 'Moves: 1', `a click on the key takes it (pockets '${await text('#pockets')}', ${await text('#status')})`);
    check(await ev(`document.querySelector('#pockets .slot svg use').getAttribute('href')`) === '#dg-key', 'the pocket shows the key icon');
    check(await ev(`document.querySelector(${JSON.stringify(CELLAR)}).getAttribute('aria-label')`) === 'Open the door to cellar', 'the cellar door is named after its move');
    // a click on the cellar door walks the hero there; a second click during the walk is not a move
    await mapPress('#map .door[data-door="kitchen->cellar"]');
    await sleep(120);
    check(await busy() && await hero() === 'kitchen', 'the hero is on the way (the page is busy, the hero has not arrived)');
    await mapPress(CELLAR);
    await sleep(20);
    check(await idle(), 'the page finishes the walk');
    check(await hero() === 'cellar', `the hero walked to the cellar (got ${await hero()})`);
    check(await text('#status') === 'Moves: 2', `a second click during the walk adds no move (got '${await text('#status')}')`);
    // Undo during a walk: the page is busy, so it does nothing, and the hero ends where the state is
    await mapPress(CELLAR);
    await sleep(120);
    check(await busy(), 'walking back');
    await ev(`document.querySelector('#undo').click()`);
    check(await idle(), 'the page finishes the walk back');
    check(await text('#status') === 'Moves: 3' && await hero() === 'kitchen' && (await here()).endsWith('You are in kitchen.'),
      `after Undo during a walk the hero is where the status says (hero ${await hero()}, ${await text('#status')}, ${await here()})`);
    // a room next door is a mouse target too; Restart leaves one hero at the start, nothing in flight
    await mapClick('#map .room-hit[data-room=cellar]');
    check(await hero() === 'cellar' && await text('#status') === 'Moves: 4', `a click on the next room walks there (got ${await hero()})`);
    await press('#restart');
    check(await hero() === 'kitchen' && !(await keyGone()) && await text('#pockets') === '—'
      && await ev(`document.querySelectorAll('#map .hero').length === 1 && document.querySelectorAll('.flyer').length === 0`),
      'Restart puts the hero and the key back');
    check(await count('#map .hinted, #graph .hinted') === 0, 'a mouse click points out no move');
    check(await ev(`[...document.querySelectorAll('#map .hit:not(.can)')].every((x) => getComputedStyle(x).visibility === 'hidden')`), 'a corridor that cannot be used is no Tab stop');
    // keyboard: Enter on the key in the scene takes it, and focus goes to the first move
    await enter(`document.querySelector('#map .item[data-item="kitchen/key#0"]')`);
    check(await text('#status') === 'Moves: 1' && await focused() === 'move 0', `Enter on the key in the scene takes it (${await text('#status')}, focus ${await focused()})`);
    await enter(`document.querySelector(${JSON.stringify(passage('kitchen->garden'))})`);
    check(await text('#status') === 'You reached the goal in 2 moves.' && await hero() === 'garden', `Enter on the garden door wins (got '${await text('#status')}')`);
    check((await marks('.goal')).includes(await you()), 'the graph shows the player at the goal');
    check(await ev(`!document.querySelector('#banner').hidden && document.querySelector('#banner').dataset.kind`) === 'won', 'the banner says the goal is reached');
    await shoot('okd-won', [[1440, 900]]);
    check(problems.length === 0, `no console errors or failed requests so far:\n  ${problems.join('\n  ')}`);

    // The state graph as a control: a click goes to a state along a shortest path, the arrow
    // keys look around, Enter goes there; the moves made that way can be undone.
    await ev(`document.querySelector('#graph').scrollIntoView({ block: 'center' })`);
    const cellarState = await ev(`Number([...document.querySelectorAll('#graph .g-state')].find((g) => g.getAttribute('aria-label').startsWith('In cellar')).dataset.state)`);
    await mapClick(`#graph .g-state[data-state="${cellarState}"]`);
    check(await you() === cellarState && await hero() === 'cellar' && await text('#status') === 'Moves: 2',
      `a click on a state goes there (state ${await you()}, hero ${await hero()}, ${await text('#status')})`);
    await press('#undo');
    check(await you() === 1 && await text('#status') === 'Moves: 1', 'and can be undone');
    check(await count('#graph .g-state[tabindex="0"]') === 1, 'one state of the graph takes the Tab key');
    const pressKey = async (key, code = key, vk = 0) => {
      const k = { key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk };
      await page.send('Input.dispatchKeyEvent', { type: 'keyDown', ...k });
      await page.send('Input.dispatchKeyEvent', { type: 'keyUp', ...k });
      await sleep(30);
    };
    const onState = () => ev(`Number(document.activeElement?.dataset?.state ?? -1)`);
    await ev(`document.querySelector('#graph .g-state[tabindex="0"]').focus()`);
    await pressKey('Home', 'Home', 36);
    check(await onState() === 0, `Home looks at the start (got ${await onState()})`);
    await pressKey('ArrowRight', 'ArrowRight', 39);
    check(await onState() === 1 && (await text('#graph-note')).startsWith('You are in kitchen'), `the arrow keys look along the lines (got ${await onState()}, '${await text('#graph-note')}')`);
    await pressKey('ArrowLeft', 'ArrowLeft', 37);
    await enter('document.activeElement');
    check(await you() === 0 && await text('#status') === 'Moves: 0' && await onState() === 0, `Enter goes there and keeps the focus (state ${await you()}, focus ${await onState()})`);

    // Where things are seen: on a laptop window the words of a lost game stay on the screen, and on
    // a phone the dungeon does while a replay started far below it plays.
    const inWindow = (sel) => ev(`(() => { const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect();
      return r.top >= -1 && r.bottom <= window.innerHeight + 1; })()`);
    const pickLevel = async (name) => {
      await ev(`(() => { const s = document.querySelector('#level'); s.value = ${JSON.stringify(name)};
        s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
      await sleep(50);
      check(await idle(), `the page loads ${name}`);
    };
    for (const [w, h] of [[1440, 900], [1366, 768], [1280, 720], [1366, 640]]) {
      await page.send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
      for (const name of ['the-manor', 'one-key-two-doors']) {
        await ev(`window.scrollTo(0, 0)`);
        await pickLevel(name);
        await press('#check');
        await press('#findings button.play');
        await sleep(600); // a smooth scroll to the scene
        check(await inWindow('.stage') && await inWindow('#banner') && (h < 650 || await inWindow('.carry')), `${name} at ${w}x${h}: the scene and the banner are in the window`);
      }
    }
    await page.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await pickVersion('broken');
    await press('#check');
    await ev(`document.querySelector('#findings button.play').scrollIntoView({ block: 'center' })`);
    await sleep(200);
    await ev(`document.querySelector('#findings button.play').click()`);
    await sleep(700);
    check(await busy() && await inWindow('.stage'), 'on a phone the dungeon is in sight while Play it plays');
    check(await idle(), 'the replay ends');
    check(await inWindow('.stage') && await inWindow('#banner'), 'on a phone the dungeon and the banner are in sight after it');
    check(await ev(`document.documentElement.scrollWidth`) <= 390, 'no horizontal page scroll on a phone');
    await page.send('Emulation.clearDeviceMetricsOverride');

    // While Relate loads, the first map is already there and says how far the loading is.
    await page.send('Fetch.enable', { patterns: [{ urlPattern: '*relate_bg.wasm' }] });
    let held = null;
    page.on((method, p) => { if (method === 'Fetch.requestPaused') held = p.requestId; });
    await page.send('Page.navigate', { url: BASE });
    for (let i = 0; i < 100 && !(held && await ev(`document.querySelectorAll('#map g.room').length`) > 0); i++) await sleep(50);
    check(held !== null, 'the request for Relate is held back');
    check(await hero() === 'kitchen' && await count('#map g.room') === 3, 'the first map is drawn before Relate is there');
    check(await ev(`!document.querySelector('#loading').hidden && document.querySelector('main').getAttribute('aria-busy') === 'true'`)
      && await ev(`[...document.querySelectorAll('button, select, #version input')].every((x) => x.disabled)`), 'the page says it is loading and nothing can be used');
    check(await count('#map [role=button]') === 0 && await count('#graph .g-state') === 0, 'the preview is only a picture');
    await page.send('Fetch.continueRequest', { requestId: held });
    await page.send('Fetch.disable');
    await loaded();
    check(await ev(`document.querySelector('#loading').hidden`) && (await marks('')).length === 5, 'then the level itself is there');
    check(problems.length === 0, `no console errors or failed requests while loading slowly:\n  ${problems.join('\n  ')}`);
    await mapClick('#map .item[data-item="kitchen/key#0"]');
    await enter(`document.querySelector(${JSON.stringify(passage('kitchen->garden'))})`);

    // The whole scenario again with reduced motion: moves are instant, nothing is left behind.
    await page.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
    await page.send('Page.navigate', { url: BASE });
    await sleep(300);
    await loaded();
    check(await ev(`matchMedia('(prefers-reduced-motion: reduce)').matches`), 'reduced motion is emulated');
    await scenario(true);
    await pickVersion('broken');
    await mapClick('#map .item[data-item="kitchen/key#0"]');
    await mapPress(CELLAR);
    await sleep(60);
    check(!(await busy()) && await hero() === 'cellar' && await text('#status') === 'Moves: 2', `with reduced motion a move is instant (got ${await hero()}, ${await text('#status')})`);
    check(await ev(`getComputedStyle(document.querySelector('#map .h-body')).animationName`) === 'none', 'with reduced motion the hero does not bob');
    await page.send('Emulation.setEmulatedMedia', { features: [] });
    await page.send('Page.navigate', { url: BASE });
    await sleep(300);
    await loaded();
    await ev(`(() => { const s = document.querySelector('#level'); s.value = 'the-well';
      s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(50);
    check(await idle(), 'the page loads the well');
    await shoot('well-start', BOTH);
    await press('#check');
    check((await text('#findings')).includes('It can be made from the start'), 'a fatal move made from the start says so');
    // Other M: no room is a trap there, but the graph shows where the level is lost
    await ev(`(() => { const s = document.querySelector('#level'); s.value = 'other-m-sector-3';
      s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(50);
    check(await idle(), 'the page loads Other M');
    check((await text('#about')).includes('not from game data') && await ev(`document.querySelector('#about a').href`) === 'https://en-americas-support.nintendo.com/app/answers/detail/a_id/2921',
      `Other M says what it is and links its source (got '${await text('#about')}')`);
    check(await ev(`[...document.querySelectorAll('#map .d-sign text')].every((x) => !x.textContent.includes('…'))`), 'no door sign of Other M is cut off');
    await press('#check');
    check(JSON.stringify(await ev(`[...document.querySelectorAll('#findings ol li')].map((li) => li.textContent)`)) === JSON.stringify(['Go from lava area to ice beam room',
      'Battle space pirates', 'Go from ice beam room to next room', 'Go from next room to enemy room', 'Defeat enemies', 'Go from enemy room to next room']),
    'the way to the fatal move of Other M, in order');
    check((await marks('.trap')).length === 15 && await count('#graph .g-link.fatal') === 1 && (await trapRooms()).length === 0,
      `Other M: 15 traps in the graph, none of them a room (got ${(await marks('.trap')).length})`);
    await shoot('other-m-checked', BOTH);
    // Ask the graph: an example, a question of one's own, a mistake, and nothing that changes the graph
    await ev(`document.querySelector('#ask').open = true`);
    const example = (i) => ev(`(() => { const s = document.querySelector('#ask-pick'); s.value = '${i}'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    check(await ev(`(() => { const p = document.querySelector('#ask-paint'), t = document.querySelector('#ask-text');
      return p.textContent.trim() === t.value && p.querySelector('.q-safe').textContent.startsWith('EXISTS') && p.querySelector('.q-doom').textContent.startsWith('NOT EXISTS')
        && p.offsetWidth === t.offsetWidth && p.offsetHeight === t.offsetHeight && getComputedStyle(p).font === getComputedStyle(t).font; })()`), 'the question is painted behind the field, in step with it');
    await press('#ask-run');
    check((await text('#ask-say')).startsWith('1 row in') && (await text('#ask-out')).includes('Go from next room to ice beam room (way 2)'), `the first example names the fatal move (got '${await text('#ask-say')}')`);
    await example(2);
    await press('#ask-run');
    check((await text('#ask-say')).startsWith('1 row in') && (await text('#ask-out')).includes('15 situations') && (await marks('.answer')).length === 15,
      `the third example marks the 15 situations (got '${await text('#ask-say')}', ${(await marks('.answer')).length})`);
    const askFor = async (query) => {
      await ev(`(() => { const t = document.querySelector('#ask-text'); t.value = ${JSON.stringify(query)}; t.dispatchEvent(new Event('input', { bubbles: true })); })()`);
      await press('#ask-run');
      return text('#ask-say');
    };
    check((await askFor('MATCH (s:State {goal: true}) RETURN s.room AS room, s.id AS state')).startsWith('1 row in')
      && (await text('#ask-out')).includes('past_red_door') && (await marks('.answer')).length === 1, 'a question of one\'s own is answered');
    check(await ev(`document.querySelector('#ask-pick').selectedOptions[0].textContent`) === 'a question of your own', 'the list says that the question is one\'s own');
    check((await askFor('MATCH (s:State')).startsWith('Relate says:') && (await marks('.answer')).length === 0, 'a mistake is told, not shown as an error of the page');
    check((await askFor('MATCH (s:State) SET s.goal = true')) === 'This box only asks: SET is not allowed.', 'the box only asks');
    check(await text('#error') === '' && (await marks('')).length === 35, 'and the graph is as it was');
    await example(1);
    await press('#ask-run');
    check(await count('#graph .g-link.answer') === 6 && (await text('#ask-out')).includes('Battle space pirates \u2192 Go from ice beam room'), 'a way is shown as a way: 6 moves');
    check((await askFor('MATCH (s:State) WHERE s.winnable IS NULL RETURN collect(s) AS states')).startsWith('1 row') && (await text('#ask-out')).includes('15 situations')
      && (await marks('.answer')).length === 15, 'a column may be called states');
    check((await askFor("MATCH p = (a:State)-[m:MOVE]->(b:State) WHERE m.kind = 'do' RETURN p")).includes('row') && await count('#graph .g-link.answer') > 1, 'every path of an answer is lit');
    check((await text('#log-lines')).includes('your question'), 'a typed question stands in the list of queries');
    // a question without an end is stopped, and the next one is answered
    await ev(`document.querySelector('#ask').dataset.seconds = '1'`);
    check((await askFor('MATCH (a:State)-[:MOVE*]->(b:State), (c:State)-[:MOVE*]->(d:State) RETURN count(*) AS n')).startsWith('No answer in 1 s'), `a slow question is stopped (got '${await text('#ask-say')}')`);
    await ev(`document.querySelector('#ask').dataset.seconds = '10'`);
    check((await askFor('MATCH (s:State) RETURN count(s) AS n')).startsWith('1 row') && (await text('#ask-out')).includes('35'), 'and the page goes on');
    check((await askFor('INSERT (:State {id: 99})')).includes('INSERT is not allowed') && (await marks('')).length === 35, 'INSERT is refused');
    // check 7: the manor
    await ev(`(() => { const s = document.querySelector('#level'); s.value = 'the-manor';
      s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(50);
    check(await idle(), 'the page loads the manor');
    check(await ev(`document.querySelector('#version input[value=broken]').checked`), 'the manor opens broken');
    check(await ev(`document.querySelectorAll('#map .passage').length`) === 10, 'the manor has 10 corridors for its 18 exits');
    check(await ev(`document.querySelector('#map .action[data-action=pull_lever]').classList.contains('lever')`), 'the manor has its lever');
    await press('#check');
    const manor = await text('#verdict .detail');
    check(manor === 'SOFTLOCK (119 states, 35 trap states, 1 fatal move in 6 situations)', `manor verdict (got '${manor}')`);
    const manorFindings = await text('#findings');
    check(manorFindings.includes('Open the door from hall to cellar'), `manor findings name the cellar door (got '${manorFindings}')`);
    check(manorFindings.includes('Fatal in 6 different situations'), 'manor findings carry the count note');
    check((await marks('.trap')).length === 35 && await count('#graph .g-link.fatal') === 6, 'the manor graph shows 35 traps and 6 fatal lines');
    await shoot('manor-checked', BOTH);
    // Play it on the manor: stuck in the cellar, yet the other doors and corridors are left alone
    await press('#findings button.play');
    check(await text('#status') === STUCK && await hero() === 'cellar', `the manor replay ends stuck in the cellar (got ${await hero()})`);
    check(await ev(`document.querySelectorAll('#map .dead, #map .dim').length`) === 0
      && await ev(`[...document.querySelectorAll('#map .door')].map((d) => d.dataset.look).sort().join()`) === 'gate,locked,locked,open',
      'the manor stuck scene crosses out no door and dims no corridor');
    check(await ev(`(() => { const b = document.querySelector('#banner').getBoundingClientRect();
      return [...document.querySelectorAll('#map g.room .r-wall')].every((r) => { const q = r.getBoundingClientRect();
        return q.bottom <= b.top || q.top >= b.bottom; }); })()`), 'the banner covers no room');
    await shoot('manor-stuck', [[1440, 900]]);
    check(await text('#error') === '', `no error shown (got '${await text('#error')}')`);

    // 5b. the Random level button: a generated level, no versions, checked by Relate
    const levelText = () => ev(`document.querySelector('#level').value`);
    const radiosOff = () => ev(`[...document.querySelectorAll('#version input')].every((r) => r.disabled && !r.checked)`);
    await press('#random');
    let current = await levelText();
    check(current.startsWith('random:gen-') && /^Generated level [0-9]+$/.test(await ev(`document.querySelector('#level').selectedOptions[0].textContent`)),
      `#level shows a random option (got '${current}')`);
    check(await radiosOff(), 'the version radios are disabled and unchecked for a generated level');
    check(await text('#status') === 'Moves: 0', `status 'Moves: 0' on a random level (got '${await text('#status')}')`);
    check(await ev(`document.querySelectorAll('#map g.room').length`) > 0, 'the random level draws rooms');
    check(await ev(`document.querySelectorAll('#map .hero').length`) === 1 && (await hero()) !== null, 'the random level has its hero');
    check(await text('#verdict') === '', 'a random level starts unchecked');
    await press('#check');
    const randomVerdict = await text('#verdict .detail');
    check(/^(SOFTLOCK|OK)/.test(randomVerdict), `the random level gets a verdict (got '${randomVerdict}')`);
    for (let i = 0; i < 5; i++) {
      await press('#random');
      const next = await levelText();
      check(next.startsWith('random:gen-') && next !== current, `Random level changes the level (${current} -> ${next})`);
      check(await ev(`document.querySelectorAll('#level option[data-random]').length`) === 1, 'one random option at most');
      check(await text('#verdict') === '' && await text('#status') === 'Moves: 0', 'a level switch resets verdict and moves');
      current = next;
    }
    // pictures of two chosen generated levels, the second with 9 rooms and checked
    for (const name of shots ? ['gen-0006', 'gen-0130'] : []) {
      // the button picks at random among the other levels: make that pick ${name}, once
      if (await levelText() !== `random:${name}`) {
        await ev(`(async () => { const index = await (await fetch('./data/index.json')).json();
          const others = index.generated.filter((g) => 'random:' + g.name !== document.querySelector('#level').value);
          const i = others.findIndex((g) => g.name === ${JSON.stringify(name)});
          const random = Math.random;
          Math.random = () => (i + 0.5) / others.length;
          document.querySelector('#random').click();
          Math.random = random; })()`);
        await sleep(20);
        check(await idle(), `the page loads ${name}`);
      }
      check(await levelText() === `random:${name}`, `the picture level ${name} is shown (got ${await levelText()})`);
      await press('#check');
      await shoot(name, BOTH);
    }
    await ev(`(() => { const s = document.querySelector('#level'); s.value = 'the-manor';
      s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(50);
    check(await idle(), 'the page loads the manor after a random level');
    check(await ev(`[...document.querySelectorAll('#version input')].every((r) => !r.disabled)`), 'the radios are enabled again');
    check(await ev(`document.querySelector('#version input[value=broken]').checked`), 'the manor opens broken again');
    check(await ev(`document.querySelectorAll('#level option[data-random]').length`) === 0, 'the random option is gone');
    check(await text('#verdict') === '', 'the verdict is cleared by a named level');

    // 6. nothing went wrong on the way
    await sleep(100);
    check(problems.length === 0, `no console errors or failed requests:\n  ${problems.join('\n  ')}`);

    // 7. a site without vendor/ (the Relate glue cannot be imported) says so in #error
    rmSync(bareDir, { recursive: true, force: true });
    cpSync(join(ROOT, 'web'), bareDir, {
      recursive: true, filter: (src) => !/[\\/]web[\\/](vendor|tests)([\\/]|$)/.test(src),
    });
    check(!existsSync(join(bareDir, 'vendor')) && existsSync(join(bareDir, 'app.js')), 'copied web/ without vendor/');
    bare = startServer(PORT + 1, bareDir);
    await bare.ready;
    await page.send('Page.navigate', { url: `http://127.0.0.1:${PORT + 1}/` });
    await sleep(300);
    const settled = await settle();
    check(settled === 'rejected', `without vendor/ softlockReady rejects (got '${settled}')`);
    const bareError = await text('#error');
    check(bareError.includes('cannot load') && await ev(`!document.querySelector('#error').hidden`),
      `without vendor/ #error says what failed (got '${bareError}')`);
    check(await ev(`document.querySelector('main').getAttribute('aria-busy') === 'false'`), 'without vendor/ the page is not busy');

    // 8. a site whose wasm file is missing says so in #error and is not left busy
    const wasmDir = join(ROOT, '.tmp', 'smoke-site-without-wasm');
    extraDirs.push(wasmDir);
    copySite(wasmDir, (src) => !src.endsWith('relate_bg.wasm'));
    check(!existsSync(join(wasmDir, 'vendor', 'relate-wasm', 'relate_bg.wasm'))
      && existsSync(join(wasmDir, 'vendor', 'relate-wasm', 'relate.js')), 'copied web/ without the wasm file');
    const noWasm = startServer(PORT + 2, wasmDir);
    extraServers.push(noWasm);
    await noWasm.ready;
    await page.send('Page.navigate', { url: `http://127.0.0.1:${PORT + 2}/` });
    await sleep(300);
    const wasmSettled = await settle();
    check(wasmSettled === 'rejected', `without the wasm file softlockReady rejects (got '${wasmSettled}')`);
    const wasmError = await text('#error');
    check(wasmError.length > 0 && await ev(`!document.querySelector('#error').hidden`),
      `without the wasm file #error says what failed (got '${wasmError}')`);
    check(await ev(`document.querySelector('main').getAttribute('aria-busy') === 'false'`), 'without the wasm file the page is not busy');

    // 9. markup in level data is shown as text: in a copy of the site, a move label and an
    // exit's `requires` of the first level are replaced with an <img onerror>
    const MARKUP = '<img src=x onerror=alert(1)>';
    const markupDir = join(ROOT, '.tmp', 'smoke-site-with-markup');
    extraDirs.push(markupDir);
    copySite(markupDir, () => true);
    const index = JSON.parse(readFileSync(join(markupDir, 'data', 'index.json'), 'utf8'));
    const levelFile = join(markupDir, ...index.levels[0].broken.split('/'));
    const level = JSON.parse(readFileSync(levelFile, 'utf8'));
    let labels = 0;
    for (const r of level.rels) {
      if (r.t === 'MOVE' && r.p.label === 'take key in kitchen') {
        r.p.label = MARKUP;
        labels++;
      }
    }
    const gate = level.nodes.find((n) => n.l.includes('Exit') && n.p.requires === 'key');
    check(labels > 0 && gate, 'the copy has a move label and an exit requirement to replace');
    gate.p.requires = MARKUP;
    // ...and an item and an action the page has no drawing for
    const kitchen = level.nodes.find((n) => n.l.includes('Room') && n.p.name === 'kitchen');
    const top = Math.max(...level.nodes.map((n) => n.i));
    level.nodes.push({ i: top + 1, l: ['Item'], p: { id: 'kitchen/widget#0', name: 'widget' } }, { i: top + 2, l: ['Action'], p: { id: 'sing', requires: 'true' } });
    level.rels.push({ t: 'LIES_IN', a: top + 1, b: kitchen.i, p: {} }, { t: 'IN_ROOM', a: top + 2, b: kitchen.i, p: {} });
    writeFileSync(levelFile, JSON.stringify(level));
    const dialogs = [];
    page.on((method, p) => {
      if (method !== 'Page.javascriptDialogOpening') return;
      dialogs.push(p.message);
      page.send('Page.handleJavaScriptDialog', { accept: false }).catch(() => {});
    });
    const markup = startServer(PORT + 3, markupDir);
    extraServers.push(markup);
    await markup.ready;
    await page.send('Page.navigate', { url: `http://127.0.0.1:${PORT + 3}/` });
    await sleep(300);
    const markupSettled = await settle();
    check(markupSettled === 'resolved', `the page with markup in its data loads (${markupSettled}; #error: '${await text('#error')}')`);
    b = await buttons();
    check(b.includes(MARKUP) && (await shown()).includes(MARKUP), `the move label is shown literally (got ${JSON.stringify(await shown())})`);
    const mapLabels = await ev(`[...document.querySelectorAll('#map .door title')].map((x) => x.textContent)`);
    check(mapLabels.some((t) => t.endsWith(`needs ${MARKUP}`)), `the exit requirement is shown literally on the map (got ${JSON.stringify(mapLabels)})`);
    // things the page has no drawing for still appear, with their names
    check(await ev(`document.querySelector('#map .item[data-item="kitchen/widget#0"] .tag')?.textContent`) === 'widget', 'an unknown item lies on the floor with its name');
    check(await ev(`document.querySelector('#map .item[data-item="kitchen/widget#0"] use').getAttribute('href')`) === '#dg-pouch', 'an unknown item is a pouch');
    check(await ev(`document.querySelector('#map .action.pedestal[data-action=sing] .tag')?.textContent`) === 'sing', 'an unknown action is a pedestal with its name');
    await press('#check');
    await press('#walkthrough');
    check((await text('#findings')).includes(MARKUP), `the findings show the move label literally (got '${await text('#findings')}')`);
    check((await text('#walk')).includes(MARKUP), `the walkthrough shows the move label literally (got '${await text('#walk')}')`);
    const imgs = await ev(`document.querySelectorAll('img').length`);
    check(imgs === 0, `no img element was created (got ${imgs})`);
    await sleep(100);
    check(dialogs.length === 0, `no dialog opened (got ${JSON.stringify(dialogs)})`);
    check(await text('#error') === '', `no error with markup in the data (got '${await text('#error')}')`);

    const version = page.product.split('/')[1] ?? page.product;
    console.log(`smoke: ok (${browser.name} ${version})`);
    return 0;
  } catch (e) {
    console.log(`smoke: FAILED: ${e instanceof Failure ? e.message : e.stack ?? e}`);
    return 1;
  } finally {
    if (page) await page.close();
    killTree(server.proc);
    if (bare) killTree(bare.proc);
    for (const s of extraServers) killTree(s.proc);
    rmSync(bareDir, { recursive: true, force: true });
    for (const d of extraDirs) rmSync(d, { recursive: true, force: true });
  }
}

process.exitCode = await main();
