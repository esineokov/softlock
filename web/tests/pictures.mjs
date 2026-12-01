// node web/tests/pictures.mjs
// Retakes the pictures of the page in headless Chrome: docs/page-*.png for the README and the
// docs, and web/preview.png, the picture a link preview shows. Run it when the page's look changes.
import { spawn } from 'node:child_process';
import { existsSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { findBrowser, killTree, launch, sleep } from './cdp.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const PORT = 8769;

const browser = findBrowser(['chrome', 'edge']);
if (!browser) {
  console.log('pictures: no Chrome or Edge found');
  process.exit(3);
}
const exe = join(ROOT, '.venv', 'Scripts', 'softlock.exe');
const server = spawn(existsSync(exe) ? exe : 'softlock', ['serve', '--port', String(PORT)], {
  cwd: ROOT, env: { ...process.env, DO_NOT_TRACK: '1', RELATE_TELEMETRY: '0' }, stdio: ['ignore', 'pipe', 'ignore'],
});
let out = '';
server.stdout.on('data', (d) => { out += d; });
let page = null;
try {
  for (let i = 0; i < 100 && !out.includes('serving '); i++) {
    if (server.exitCode !== null) throw new Error(`softlock serve did not start on port ${PORT}`);
    await sleep(100);
  }
  if (!out.includes('serving ')) throw new Error('softlock serve did not start within 10 s');
  page = await launch(browser.exe, { tmpRoot: join(ROOT, '.tmp') });
  await page.send('Page.enable');
  const ev = page.evaluate;
  const idle = async () => {
    for (let i = 0; i < 400; i++) {
      if (await ev(`document.querySelector('main').getAttribute('aria-busy') === 'false'`)) return;
      await sleep(50);
    }
    throw new Error('the page stays busy');
  };
  const size = (width, height, scale = 1) => page.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: scale, mobile: false });
  const open = async () => {
    await page.send('Page.navigate', { url: `http://127.0.0.1:${PORT}/` });
    await sleep(400);
    await ev(`(async () => { for (let i = 0; i < 300 && !window.softlockReady; i++) await new Promise((r) => setTimeout(r, 50)); await window.softlockReady; })()`);
  };
  const trapped = async (level) => {
    await ev(`(() => { const s = document.querySelector('#level'); s.value = ${JSON.stringify(level)}; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(100);
    await idle();
    await ev(`document.querySelector('#check').click()`);
    await sleep(100);
    await idle();
    await ev(`document.querySelector('#findings button.play').click()`);
    await sleep(100);
    await idle();
    await ev(`document.activeElement?.blur(); window.scrollTo(0, 0)`);
    await sleep(3200); // the wave and the slide-in have ended
  };
  const shoot = async (file, width, height, scale = 1) => {
    const shot = await page.send('Page.captureScreenshot', { format: 'png', clip: { x: 0, y: 0, width, height, scale } });
    writeFileSync(join(ROOT, ...file.split('/')), Buffer.from(shot.data, 'base64'));
    console.log(file, `${width * scale}x${height * scale}`);
  };

  const style = (css) => `(() => { const st = document.createElement('style'); st.textContent = ${JSON.stringify(css)}; document.head.append(st); })()`;
  const BARE = style('html { scrollbar-width: none }');
  for (const [level, height] of [['one-key-two-doors', 1120], ['other-m-sector-3', 1170], ['zork-1-egg', 1450]]) {
    await size(1440, height);
    await open();
    await ev(style('html { scrollbar-width: none } #map { max-height: max(var(--scene-min-h, 0px), 440px) }'));
    await trapped(level);
    await shoot(`docs/page-${level}.png`, 1440, height);
  }
  // the link preview: the scene, the verdict and the graph, without the controls
  await size(1200, 630);
  await open();
  await ev(BARE);
  await ev(style('.intro, .level-bar, .links, .legend, #graph-note, #graph-what, .choices, .side > h2, .side > .row, .checks > h3, .checks > .row, #query, #log, footer, .play, .fix-replay, #status { display: none !important } '
    + '.top { margin-bottom: 12px } .checks { border: 0; padding: 0 } #map { max-height: 285px !important }'));
  await trapped('one-key-two-doors');
  await shoot('web/preview.png', 1200, 630);
} finally {
  if (page) await page.close();
  killTree(server);
}
