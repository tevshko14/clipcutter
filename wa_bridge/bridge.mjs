/**
 * ClipCutter Local WhatsApp Group Bridge (Baileys)
 * ------------------------------------------------
 * Runs strictly on 127.0.0.1 with a per-launch bearer token from ClipCutter.
 * Persists multi-device credentials in WA_AUTH_DIR (~/.clipcutter/whatsapp_auth).
 * Zero headless browser, auto-reconnects after Mac sleep, lists WhatsApp Groups,
 * and sends livestream announcements on demand.
 */

import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import os from 'node:os';
import makeWASocket, {
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
  Browsers,
} from '@whiskeysockets/baileys';
import { Boom } from '@hapi/boom';
import pino from 'pino';
import QRCode from 'qrcode';

const PORT = Number(process.env.WA_BRIDGE_PORT || 5559);
const TOKEN = (process.env.WA_BRIDGE_TOKEN || '').trim();
const AUTH_DIR = process.env.WA_AUTH_DIR || path.join(os.homedir(), '.clipcutter', 'whatsapp_auth');
const DEDUP_FILE = path.join(AUTH_DIR, 'sent_dedup.json');

function loadSentDedup() {
  try {
    const raw = fs.readFileSync(DEDUP_FILE, 'utf8');
    const obj = JSON.parse(raw);
    return obj && typeof obj === 'object' ? obj : {};
  } catch {
    return {};
  }
}

function saveSentDedup(mapObj) {
  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true, mode: 0o700 });
    const entries = Object.entries(mapObj).sort((a, b) => (b[1]?.ts || 0) - (a[1]?.ts || 0)).slice(0, 250);
    const trimmed = Object.fromEntries(entries);
    const tmp = `${DEDUP_FILE}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(trimmed, null, 2), { encoding: 'utf8', mode: 0o600 });
    fs.renameSync(tmp, DEDUP_FILE);
  } catch {}
}

let sentDedup = loadSentDedup();
const inFlightDedup = new Set();

fs.mkdirSync(AUTH_DIR, { recursive: true, mode: 0o700 });
try {
  fs.chmodSync(AUTH_DIR, 0o700);
} catch {}

let sock = null;
let state = 'disconnected'; // disconnected | connecting | qr | connected | logged_out
let qrDataUrl = '';
let lastError = '';
let meInfo = null;
let reconnectTimer = null;
let reconnectAttempt = 0;
let manualDisconnect = false;
let connectInFlight = false;
let cachedGroups = [];

const logger = pino({ level: 'silent' });

function clearReconnect() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
}

function hasSavedCreds() {
  try {
    return fs.existsSync(path.join(AUTH_DIR, 'creds.json'));
  } catch {
    return false;
  }
}

function wipeAuthDir() {
  try {
    fs.rmSync(AUTH_DIR, { recursive: true, force: true });
    fs.mkdirSync(AUTH_DIR, { recursive: true, mode: 0o700 });
  } catch {}
}

async function refreshGroups() {
  if (!sock || state !== 'connected') return cachedGroups;
  try {
    const raw = await sock.groupFetchAllParticipating();
    const list = Object.values(raw || {}).map((g) => ({
      jid: String(g.id || ''),
      name: String(g.subject || '(Unnamed Group)'),
      participants: Array.isArray(g.participants) ? g.participants.length : 0,
      announce: Boolean(g.announce),
    }));
    list.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
    cachedGroups = list;
  } catch (err) {
    lastError = `Group sync warning: ${err?.message || err}`;
  }
  return cachedGroups;
}

async function connectSocket() {
  if (connectInFlight) return;
  if (sock && (state === 'connected' || state === 'connecting' || state === 'qr')) return;

  connectInFlight = true;
  manualDisconnect = false;
  clearReconnect();
  state = 'connecting';
  lastError = '';

  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true, mode: 0o700 });
    const { state: authState, saveCreds } = await useMultiFileAuthState(AUTH_DIR);

    let version;
    try {
      const v = await fetchLatestBaileysVersion();
      version = v?.version;
    } catch {
      version = undefined;
    }

    const socket = makeWASocket({
      auth: authState,
      ...(version ? { version } : {}),
      browser: Browsers.macOS('ClipCutter'),
      logger,
      printQRInTerminal: false,
      markOnlineOnConnect: false,
      syncFullHistory: false,
    });

    sock = socket;
    socket.ev.on('creds.update', saveCreds);

    socket.ev.on('connection.update', async (update) => {
      if (sock !== socket) return;
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        state = 'qr';
        try {
          qrDataUrl = await QRCode.toDataURL(qr, {
            width: 260,
            margin: 2,
            color: { dark: '#000000', light: '#FFFFFF' },
          });
        } catch (err) {
          lastError = `QR render error: ${err?.message || err}`;
        }
      }

      if (connection === 'open') {
        state = 'connected';
        qrDataUrl = '';
        lastError = '';
        reconnectAttempt = 0;
        const user = socket.user || {};
        meInfo = {
          id: String(user.id || '').split(':')[0],
          name: String(user.name || ''),
        };
        refreshGroups().catch(() => {});
      }

      if (connection === 'close') {
        const boomErr = lastDisconnect?.error;
        const statusCode =
          boomErr instanceof Boom
            ? boomErr.output?.statusCode
            : boomErr?.output?.statusCode;

        sock = null;
        qrDataUrl = '';

        if (manualDisconnect) {
          state = 'disconnected';
          return;
        }

        if (statusCode === DisconnectReason.loggedOut) {
          state = 'logged_out';
          meInfo = null;
          cachedGroups = [];
          lastError = 'WhatsApp device was logged out. Scan a new QR code to re-link.';
          wipeAuthDir();
          return;
        }

        // Code 515 (restartRequired) is WhatsApp's normal post-QR pairing handshake.
        // Stay in 'connecting' state with no error banner and reconnect immediately.
        if (statusCode === DisconnectReason.restartRequired) {
          state = 'connecting';
          lastError = '';
          reconnectAttempt = 0;
          clearReconnect();
          reconnectTimer = setTimeout(() => {
            connectSocket().catch(() => {});
          }, 250);
          return;
        }

        state = 'disconnected';
        lastError = boomErr?.message ? String(boomErr.message) : 'Connection interrupted — reconnecting…';
        reconnectAttempt = Math.min(reconnectAttempt + 1, 6);
        const delayMs = Math.min(30000, 1500 * Math.pow(2, reconnectAttempt - 1));
        clearReconnect();
        reconnectTimer = setTimeout(() => {
          connectSocket().catch(() => {});
        }, delayMs);
      }
    });
  } catch (err) {
    state = 'disconnected';
    lastError = String(err?.message || err);
    sock = null;
  } finally {
    connectInFlight = false;
  }
}

async function disconnectSocket({ logout = false } = {}) {
  manualDisconnect = true;
  clearReconnect();
  const active = sock;
  sock = null;
  qrDataUrl = '';

  if (active) {
    try {
      if (logout) {
        await active.logout();
      } else {
        active.end(undefined);
      }
    } catch {}
  }

  if (logout) {
    wipeAuthDir();
    meInfo = null;
    cachedGroups = [];
    state = 'logged_out';
    lastError = '';
  } else {
    state = 'disconnected';
  }
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (c) => {
      size += c.length;
      if (size > 256 * 1024) {
        reject(new Error('Body too large'));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve({});
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      } catch {
        reject(new Error('Invalid JSON'));
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

const server = http.createServer(async (req, res) => {
  // Enforce shared bearer token when configured
  if (TOKEN) {
    const auth = String(req.headers.authorization || '');
    if (auth !== `Bearer ${TOKEN}`) {
      return sendJson(res, 403, { ok: false, error: 'Forbidden' });
    }
  }

  const urlPath = (req.url || '/').split('?')[0];

  try {
    if (req.method === 'GET' && urlPath === '/status') {
      return sendJson(res, 200, {
        ok: true,
        state,
        has_creds: hasSavedCreds(),
        qr_data_url: state === 'qr' ? qrDataUrl : '',
        me: meInfo,
        groups_count: cachedGroups.length,
        last_error: lastError,
      });
    }

    if (req.method === 'POST' && urlPath === '/connect') {
      connectSocket().catch(() => {});
      return sendJson(res, 200, { ok: true, state });
    }

    if (req.method === 'POST' && urlPath === '/disconnect') {
      await disconnectSocket({ logout: false });
      return sendJson(res, 200, { ok: true, state });
    }

    if (req.method === 'POST' && urlPath === '/logout') {
      await disconnectSocket({ logout: true });
      return sendJson(res, 200, { ok: true, state });
    }

    if (req.method === 'GET' && urlPath === '/groups') {
      if (state !== 'connected') {
        return sendJson(res, 200, { ok: true, groups: cachedGroups, connected: false });
      }
      const groups = await refreshGroups();
      return sendJson(res, 200, { ok: true, groups, connected: true });
    }

    if (req.method === 'POST' && urlPath === '/send') {
      if (!sock || state !== 'connected') {
        return sendJson(res, 503, { ok: false, error: 'WhatsApp is not connected yet. Link your device via QR first.' });
      }
      const body = await readJsonBody(req);
      const jid = String(body.jid || '').trim();
      const text = String(body.text || '').trim();
      const dedupKey = String(body.dedup_key || '').trim();
      if (!jid || (!jid.endsWith('@g.us') && !jid.endsWith('@s.whatsapp.net'))) {
        return sendJson(res, 400, { ok: false, error: 'Invalid WhatsApp target JID.' });
      }
      if (!text) {
        return sendJson(res, 400, { ok: false, error: 'Message text cannot be empty.' });
      }
      if (dedupKey) {
        if (sentDedup[dedupKey]) {
          return sendJson(res, 200, {
            ok: true,
            message_id: sentDedup[dedupKey].message_id || '',
            deduplicated: true,
          });
        }
        if (inFlightDedup.has(dedupKey)) {
          return sendJson(res, 409, { ok: false, error: 'This alert is already being sent.' });
        }
        inFlightDedup.add(dedupKey);
      }
      try {
        const sent = await sock.sendMessage(jid, { text });
        const msgId = sent?.key?.id || '';
        if (dedupKey) {
          sentDedup[dedupKey] = { message_id: msgId, ts: Date.now() };
          saveSentDedup(sentDedup);
        }
        return sendJson(res, 200, {
          ok: true,
          message_id: msgId,
        });
      } finally {
        if (dedupKey) inFlightDedup.delete(dedupKey);
      }
    }

    return sendJson(res, 404, { ok: false, error: 'Not found' });
  } catch (err) {
    return sendJson(res, 500, { ok: false, error: String(err?.message || err) });
  }
});

// Without a listener this process is useless, and an unhandled 'error' event would hide why.
server.on('error', (err) => {
  console.error(`WA_BRIDGE_LISTEN_FAILED ${err?.code || err}`);
  process.exit(1);
});

// ClipCutter stops us from an atexit hook, which never runs if it is killed or crashes. An
// orphan would keep the port (with a token nobody knows) and block every later launch.
const PARENT_PID = process.ppid;
setInterval(() => {
  if (process.ppid !== PARENT_PID) {
    disconnectSocket({ logout: false }).catch(() => {}).finally(() => process.exit(0));
  }
}, 5000).unref();

server.listen(PORT, '127.0.0.1', () => {
  console.log(`WA_BRIDGE_READY http://127.0.0.1:${PORT}`);
  // Auto-connect immediately if credentials already exist from a previous QR scan
  if (hasSavedCreds()) {
    connectSocket().catch(() => {});
  }
});

process.on('SIGTERM', async () => {
  await disconnectSocket({ logout: false });
  server.close(() => process.exit(0));
});
process.on('SIGINT', async () => {
  await disconnectSocket({ logout: false });
  server.close(() => process.exit(0));
});
