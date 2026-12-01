// A small DevTools-protocol driver for headless Chrome or Edge, for the browser smoke test.
// No dependencies: Node's built-in fetch and WebSocket. Not a test file itself.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const BROWSERS = {
  chrome: [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ],
  edge: [
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/microsoft-edge',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  ],
};

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// {name, exe} of the first installed browser among `names` (default: chrome, then edge), or null.
export function findBrowser(names = ['chrome', 'edge']) {
  for (const name of names) {
    const exe = (BROWSERS[name] ?? []).find((p) => existsSync(p));
    if (exe) return { name, exe };
  }
  return null;
}

// Ends a process and everything it started (Windows: the whole tree).
export function killTree(proc) {
  if (!proc || proc.exitCode !== null || proc.signalCode !== null) return;
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    proc.kill('SIGKILL');
  }
}

// Windows: ends every process whose command line names `profile` (a path we created).
function killProfileProcesses(profile) {
  const script = `Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:SMOKE_PROFILE) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }`;
  spawnSync('powershell', ['-NoProfile', '-NonInteractive', '-Command', script], {
    stdio: 'ignore', env: { ...process.env, SMOKE_PROFILE: profile },
  });
}

// Starts the browser with a fresh profile under `tmpRoot` and attaches to its first page.
export async function launch(exe, { tmpRoot, width = 1280, height = 720 }) {
  mkdirSync(tmpRoot, { recursive: true });
  const profile = mkdtempSync(join(resolve(tmpRoot), 'browser-profile-'));
  const proc = spawn(exe, [
    '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync',
    '--disable-background-networking', '--disable-component-update', `--window-size=${width},${height}`,
    '--disable-gpu', 'about:blank',
  ], { stdio: 'ignore' });

  let ws = null;
  let send = null;
  // Asks the browser to quit, then kills whatever is left. Edge hands off to a process that is
  // not a child of the one we started, so on Windows every process using our profile is ended.
  const close = async () => {
    if (send) await Promise.race([send('Browser.close').catch(() => {}), sleep(2000)]);
    try { ws?.close(); } catch { /* already closed */ }
    killTree(proc);
    if (process.platform === 'win32') killProfileProcesses(profile);
    for (let i = 0; i < 50; i++) {
      try {
        rmSync(profile, { recursive: true, force: true });
        return;
      } catch {
        await sleep(200);
      }
    }
    process.stderr.write(`warning: could not remove ${profile}\n`);
  };

  try {
    let port = null;
    for (let i = 0; i < 100 && port === null; i++) {
      try {
        port = Number(readFileSync(join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]) || null;
      } catch { /* not written yet */ }
      if (port === null) await sleep(100);
    }
    if (port === null) throw new Error('the browser did not open its DevTools port');
    const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    const page = targets.find((t) => t.type === 'page');
    if (!page) throw new Error('the browser has no page target');
    ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = () => reject(new Error('cannot connect to the browser')); });
  } catch (e) {
    await close();
    throw e;
  }

  let next = 0;
  const pending = new Map();
  const listeners = [];
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id !== undefined && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(`${msg.error.message} (${msg.error.code})`));
      else resolve(msg.result);
    } else if (msg.method) {
      for (const fn of listeners) fn(msg.method, msg.params);
    }
  };
  send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++next;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const on = (fn) => listeners.push(fn);

  // Evaluates an expression in the page (awaiting a returned promise); returns its JSON value.
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) {
      const d = r.exceptionDetails;
      throw new Error(d.exception?.description ?? d.text ?? 'evaluation failed');
    }
    return r.result.value;
  };

  const screenshot = async (file, w, h) => {
    await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: w < 600 });
    await sleep(300);
    const full = await evaluate('[document.documentElement.scrollWidth, document.documentElement.scrollHeight]');
    const shot = await send('Page.captureScreenshot', {
      format: 'png', captureBeyondViewport: true,
      clip: { x: 0, y: 0, width: Math.max(w, full[0]), height: Math.max(h, full[1]), scale: 1 },
    });
    writeFileSync(file, Buffer.from(shot.data, 'base64'));
    return { scrollWidth: full[0], scrollHeight: full[1] };
  };

  const { product } = await send('Browser.getVersion');
  return { send, on, evaluate, screenshot, close, product };
}
