#!/usr/bin/env node
/**
 * ClipCutter Persistent Remotion Batch Renderer (Option A — Zero Quality Loss)
 *
 * Keeps ONE warm Headless Chrome browser open across the entire batch of motion
 * graphics instead of cold-starting Node.js + Chrome per clip (~4–6 min saved on
 * 70-clip batches), recycles Chrome cleanly every 30 clips to keep RAM flat, and
 * auto-retries once on any transient browser error before reporting failure.
 *
 * Protocol (line-delimited JSON on stdin/stdout prefixed with __CC_BATCH__:):
 *   -> stdin line:  {"id":"m_123","outputLocation":"/path/tmp.rendering.mp4","inputProps":{...},"isOverlay":false,"concurrency":8}
 *   <- stdout line: __CC_BATCH__:{"event":"ready"}
 *   <- stdout line: __CC_BATCH__:{"event":"done","id":"m_123","elapsed_sec":3.42}
 *   <- stdout line: __CC_BATCH__:{"event":"error","id":"m_123","error":"..."}
 *   -> stdin line:  {"cmd":"quit"}
 */

import readline from 'node:readline';
import process from 'node:process';
import { openBrowser, renderMedia, renderStill, selectComposition } from '@remotion/renderer';

const PREFIX = '__CC_BATCH__:';
const RECYCLE_EVERY = 30;
const LAYOUT_PREFIX = '__CC_LAYOUT__:'; // printed by src/LayoutCheck.tsx

function emit(obj) {
  process.stdout.write(`${PREFIX}${JSON.stringify(obj)}\n`);
}

function parseArg(name, fallback = '') {
  const pref = `--${name}=`;
  for (const a of process.argv.slice(2)) {
    if (a.startsWith(pref)) return a.slice(pref.length);
  }
  return fallback;
}

const serveUrl = parseArg('serve-url');
const defaultConcurrency = Math.max(2, Math.min(12, parseInt(parseArg('concurrency', '8'), 10) || 8));

if (!serveUrl) {
  emit({ event: 'fatal', error: 'Missing --serve-url argument' });
  process.exit(2);
}

let browser = null;
let renderedWithCurrentBrowser = 0;

async function closeBrowserSafe() {
  if (!browser) return;
  const b = browser;
  browser = null;
  renderedWithCurrentBrowser = 0;
  try {
    await b.close({ silent: true });
  } catch {
    try {
      await b.close();
    } catch {}
  }
}

async function ensureWarmBrowser() {
  if (browser && renderedWithCurrentBrowser < RECYCLE_EVERY) {
    return browser;
  }
  await closeBrowserSafe();
  browser = await openBrowser('chrome', {
    chromiumOptions: {
      enableMultiProcessOnLinux: true,
    },
    logLevel: 'error',
  });
  renderedWithCurrentBrowser = 0;
  return browser;
}

async function renderOneClip(job) {
  const t0 = Date.now();
  const isOverlay = Boolean(job.isOverlay);
  const inputProps = job.inputProps || {};
  const concurrency = Math.max(2, Math.min(12, Number(job.concurrency) || defaultConcurrency));

  let lastErr = null;
  for (let attempt = 1; attempt <= 2; attempt++) {
    const layout = [];
    const onBrowserLog = ({ text }) => {
      if (!text.startsWith(LAYOUT_PREFIX)) return;
      try {
        layout.push(JSON.parse(text.slice(LAYOUT_PREFIX.length)));
      } catch {}
    };
    try {
      const br = await ensureWarmBrowser();
      const composition = await selectComposition({
        serveUrl,
        id: job.compositionId || 'DynamicMotionClip',
        inputProps,
        puppeteerInstance: br,
        logLevel: 'error',
      });

      if (job.still) {
        const stillFrame = Math.max(
          0,
          Math.min(
            Math.max(0, (composition.durationInFrames || 60) - 1),
            Number.isFinite(Number(job.frame)) ? Math.round(Number(job.frame)) : 45
          )
        );
        await renderStill({
          composition,
          serveUrl,
          output: job.outputLocation,
          inputProps,
          puppeteerInstance: br,
          frame: stillFrame,
          imageFormat: 'png',
          logLevel: 'error',
          onBrowserLog,
        });
      } else {
        const opts = {
          composition,
          serveUrl,
          outputLocation: job.outputLocation,
          inputProps,
          puppeteerInstance: br,
          concurrency,
          logLevel: 'error',
          onBrowserLog,
          hardwareAcceleration: 'if-possible',
        };

        if (isOverlay) {
          opts.codec = 'prores';
          opts.proResProfile = '4444';
          opts.pixelFormat = 'yuva444p10le';
          opts.imageFormat = 'png';
        } else {
          opts.codec = 'h264';
          opts.crf = 16;
          opts.pixelFormat = 'yuv420p';
          opts.imageFormat = 'jpeg';
          opts.jpegQuality = 92;
          if (job.colorSpace) opts.colorSpace = job.colorSpace;
        }

        await renderMedia(opts);
      }
      renderedWithCurrentBrowser += 1;
      const elapsedSec = Math.round(((Date.now() - t0) / 1000) * 100) / 100;
      return { ok: true, elapsed_sec: elapsedSec, attempts: attempt, layout };
    } catch (err) {
      lastErr = err;
      // Close and refresh browser before transient 1x retry
      await closeBrowserSafe();
      if (attempt >= 2) break;
    }
  }
  const msg = String(lastErr && (lastErr.stack || lastErr.message || lastErr)).slice(-320);
  return { ok: false, error: msg || 'Remotion batch render failed' };
}

async function main() {
  try {
    await ensureWarmBrowser();
    emit({ event: 'ready', concurrency: defaultConcurrency });
  } catch (err) {
    emit({ event: 'fatal', error: String(err && (err.message || err)).slice(-300) });
    process.exit(1);
  }

  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });

  const shutdown = async () => {
    await closeBrowserSafe();
    process.exit(0);
  };
  process.on('SIGTERM', shutdown);
  process.on('SIGINT', shutdown);

  for await (const rawLine of rl) {
    const line = rawLine.trim();
    if (!line) continue;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      continue;
    }
    if (msg.cmd === 'quit') {
      break;
    }
    const res = await renderOneClip(msg);
    if (res.ok) {
      emit({ event: 'done', id: msg.id, elapsed_sec: res.elapsed_sec, attempts: res.attempts, layout: res.layout });
    } else {
      emit({ event: 'error', id: msg.id, error: res.error });
    }
  }

  await closeBrowserSafe();
  process.exit(0);
}

main().catch(async (err) => {
  emit({ event: 'fatal', error: String(err && (err.message || err)).slice(-300) });
  await closeBrowserSafe();
  process.exit(1);
});
