// RL-Stream viewer: the video engine of the fast desktop, with the same surface that desktop.html uses on noVNC's RFB object
// (sendKey, clipboardPasteFrom, _display, _sock, 'connect' / 'disconnect' / 'clipboard' events, a <canvas> inside the screen element), so every gesture,
// zoom, cursor, text, clipboard and key feature of the existing screen works unchanged. The wire format is documented in rackd/rdstream.py.
//
// Video: H.264 through WebCodecs (hardware decoder on iPhone); where WebCodecs is missing (a plain http:// address is not a secure context, older iOS)
// the agent sends JPEG frames instead. Only the newest frame is ever drawn — a slow phone skips frames, it does not fall behind.
import Keyboard from '/vendor/novnc/core/input/keyboard.js';

const FRAME_HEAD = 10;
const LEVELS = { 3: 'fast', 6: 'balanced', 9: 'sharp' };

export default class RLStream extends EventTarget {
    static messages = {
        pointerEvent(sock, x, y, mask) { sock.pointer(x, y, mask); },
    };

    constructor(target, url, options = {}) {
        super();
        this._target = target;
        this._url = url;
        this._options = options;
        this.isStream = true;
        // noVNC-compatible knobs the screen sets; here they only need to exist
        this.scaleViewport = false;
        this.clipViewport = false;
        this.resizeSession = false;
        this.compressionLevel = 3;
        this._updateScale = () => {};
        this._isSupportedSecurityType = () => true;
        this._clipboardServerCapabilitiesFormats = { 1: true };
        this._clipboardServerCapabilitiesActions = { [1 << 27]: true };
        this._viewOnly = false;
        this._quality = 6;

        this._screen = document.createElement('div');
        Object.assign(this._screen.style, { display: 'flex', width: '100%', height: '100%', overflow: 'auto', background: 'rgb(40, 40, 40)' });
        this._canvas = document.createElement('canvas');
        Object.assign(this._canvas.style, { margin: 'auto', outline: 'none' });
        this._canvas.width = 0;
        this._canvas.height = 0;
        this._canvas.tabIndex = -1;
        this._screen.appendChild(this._canvas);
        target.appendChild(this._screen);
        this._ctx = this._canvas.getContext('2d', { alpha: false, desynchronized: true });

        this._display = { scale: 1, absX: x => Math.max(0, Math.min(this._canvas.width - 1, Math.floor(x))), absY: y => Math.max(0, Math.min(this._canvas.height - 1, Math.floor(y))) };
        this._sock = { pointer: (x, y, m) => this._pointer(x, y, m) };

        this.stats = { codec: '', enc: '', w: 0, h: 0, fps: 0, kbps: 0, rtt: null, decoded: 0, dropped: 0, level: 'balanced' };
        this._state = 'connecting';
        this._closing = false;
        this._decoder = null;
        this._needKey = true;
        this._latest = null;
        this._drawQueued = false;
        this._jpegBusy = false;
        this._jpegNext = null;
        this._generation = 0;
        this._lastAck = -1;
        this._lastAckAt = 0;
        this._lastSeq = -1;
        this._fpsCount = 0;
        this._fpsAt = performance.now();
        this._lastMask = 0;
        this._ptrPending = null;
        this._ptrAt = 0;
        this._sid = '';

        this._keyboard = new Keyboard(this._canvas);
        this._keyboard.onkeyevent = (keysym, code, down) => this._key(keysym, code, down);
        this._bindMouse();
        this._open();
    }

    // ───────── connection ─────────
    async _open() {
        const codecs = await RLStream.supportedCodecs();
        if (this._closing) return;
        let ws;
        try {
            ws = new WebSocket(this._url);
        } catch (e) {
            return this._fail('Не удалось открыть соединение: ' + e.message);
        }
        ws.binaryType = 'arraybuffer';
        this._ws = ws;
        this._openTimer = setTimeout(() => { if (this._state === 'connecting') this._fail('Агент на компьютере не ответил. Проверь, что он запущен и ПК не спит.'); }, 20000);
        ws.onopen = () => {
            const dpr = window.devicePixelRatio || 1;
            this._send({ t: 'open', codecs, q: LEVELS[this._quality] || 'balanced', w: Math.round(this._target.clientWidth * dpr), h: Math.round(this._target.clientHeight * dpr), dpr });
            this._pingTimer = setInterval(() => this._send({ t: 'ping', n: Math.round(performance.now()) % 2000000000 }), 2000);
            this._statTimer = setInterval(() => this._tick(), 1000);
        };
        ws.onmessage = ev => (typeof ev.data === 'string' ? this._text(ev.data) : this._binary(ev.data));
        ws.onclose = () => this._closed(false);
        ws.onerror = () => {};
    }

    static async supportedCodecs() {
        const list = [];
        try {
            if (typeof VideoDecoder !== 'undefined' && (await VideoDecoder.isConfigSupported({ codec: 'avc1.4D0028', optimizeForLatency: true })).supported) list.push('h264');
        } catch (e) { /* no WebCodecs */ }
        if (typeof createImageBitmap === 'function') list.push('jpeg');
        return list;
    }

    _send(obj) {
        if (this._ws && this._ws.readyState === 1) this._ws.send(JSON.stringify(obj));
    }

    _fail(reason) {
        this._reason = reason;
        this.disconnect(false);
    }

    disconnect(clean = true) {
        if (this._closing) return;
        this._closing = true;
        this._clean = clean;
        try { this._ws && this._ws.close(1000); } catch (e) { /* closed */ }
        this._closed(true);
    }

    _closed(byUs) {
        if (this._finished) return;
        this._finished = true;
        this._closing = true;
        clearTimeout(this._openTimer);
        clearInterval(this._pingTimer);
        clearInterval(this._statTimer);
        try { this._keyboard.ungrab(); } catch (e) { /* not grabbed */ }
        this._closeDecoder();
        if (this._latest) { try { this._latest.close(); } catch (e) { /* closed */ } this._latest = null; }
        const wasConnected = this._state === 'connected';
        this._state = 'disconnected';
        const clean = this._clean !== undefined ? this._clean : byUs;
        this.dispatchEvent(new CustomEvent('disconnect', { detail: { clean: clean && this._reason === undefined, reason: this._reason || '', wasConnected, why: this._why || '' } }));
    }

    // ───────── messages from the agent ─────────
    _text(raw) {
        let m;
        try { m = JSON.parse(raw); } catch (e) { return; }
        switch (m.t) {
        case 'ready': return this._ready(m);
        case 'clip': return this.dispatchEvent(new CustomEvent('clipboard', { detail: { text: String(m.text || '') } }));
        case 'stat': this.stats.fps = m.fps; this.stats.kbps = m.kbps; this.stats.inputs = m.in; this.stats.inerr = m.inerr; return;
        case 'pong': if (Number.isFinite(m.n)) this.stats.rtt = Math.max(0, Math.round(performance.now()) % 2000000000 - m.n); return;
        case 'err':
            // Older Windows agents report DXGI_ERROR_ACCESS_LOST as an FFmpeg trace.
            if (/887a0026/i.test(m.msg || '')) m.msg = 'Windows сменила рабочий стол. Восстанавливаем изображение…';
            this.dispatchEvent(new CustomEvent('rlnotice', { detail: { text: m.msg || 'Ошибка агента', fatal: !!m.fatal } }));
            if (m.fatal) this._fail(m.msg || 'Агент остановил трансляцию');
            return;
        case 'bye':
            this._why = m.why;
            this._reason = { taken: 'Рабочий стол открыт на другом устройстве.', auth: 'Сеанс Rack Live закончился. Войди ещё раз.', limit: 'Достигнут предел времени сеанса (8 часов).', agent: 'Агент на компьютере отключился.' }[m.why] || 'Сеанс закрыт.';
            this._clean = false;
            return this.disconnect(false);
        default:
        }
    }

    _ready(m) {
        clearTimeout(this._openTimer);
        this._sid = m.sid;
        this._generation = m.g || 0;
        this._lastAck = -1;
        this._lastSeq = -1;
        this._needKey = true;
        this.stats.codec = m.codec;
        this.stats.enc = m.enc || '';
        this.stats.level = m.q;
        this.stats.w = m.w;
        this.stats.h = m.h;
        this.platform = m.platform;
        this.monitors = m.mons || [];
        this.caps = m.caps || {};
        if (this._canvas.width !== m.w || this._canvas.height !== m.h) {
            this._canvas.width = m.w;
            this._canvas.height = m.h;
        }
        this._closeDecoder();
        if (m.codec === 'h264') {
            try {
                const description = Uint8Array.from(atob(m.avcc), c => c.charCodeAt(0));
                this._decoder = new VideoDecoder({ output: f => this._onFrame(f), error: e => this._fail('Ошибка декодера видео: ' + e.message) });
                this._decoder.configure({ codec: m.avc, description, optimizeForLatency: true, hardwareAcceleration: 'no-preference' });
            } catch (e) {
                return this._fail('Браузер не смог настроить декодер H.264: ' + e.message);
            }
        }
        if (this._state !== 'connected') {
            this._state = 'connected';
            try { this._keyboard.grab(); } catch (e) { /* ok */ }
            this.dispatchEvent(new CustomEvent('connect'));
        }
    }

    // ───────── media ─────────
    _binary(buf) {
        if (buf.byteLength <= FRAME_HEAD) return;
        const dv = new DataView(buf);
        const kind = dv.getUint8(0), key = !!(dv.getUint8(1) & 1), seq = dv.getUint32(2);
        const payload = new Uint8Array(buf, FRAME_HEAD);
        this._lastSeq = seq;
        if (kind === 1 && this._decoder && this._decoder.state === 'configured') {
            if (this._needKey) {
                if (!key) { this._ackSoon(seq); return; }
                this._needKey = false;
            }
            if (this._decoder.decodeQueueSize > 12) { this.stats.dropped++; }
            try {
                this._decoder.decode(new EncodedVideoChunk({ type: key ? 'key' : 'delta', timestamp: seq, data: payload }));
                // acknowledge when the frame is handed to the decoder, not when it comes out: a decoder may hold several frames back (reorder buffer), and
                // waiting for its output would stop the agent's window for good. A decoder that really falls behind (queue grows) stops the acks.
                if (this._decoder.decodeQueueSize <= 4) this._ackSoon(seq);
            } catch (e) {
                this._needKey = true;
                this._send({ t: 'kf' });
            }
        } else if (kind === 2) {
            this._jpegNext = { seq, payload };
            this._jpegStep();
        }
    }

    _jpegStep() {
        if (this._jpegBusy || !this._jpegNext) return;
        const { seq, payload } = this._jpegNext;
        this._jpegNext = null;
        this._jpegBusy = true;
        createImageBitmap(new Blob([payload])).then(bmp => {
            this._jpegBusy = false;
            if (this._finished) return bmp.close();
            if (this._canvas.width !== bmp.width || this._canvas.height !== bmp.height) { this._canvas.width = bmp.width; this._canvas.height = bmp.height; }
            this._showLatest(bmp, seq);
            this._jpegStep();
        }, () => { this._jpegBusy = false; this._ackSoon(seq); this._jpegStep(); });
    }

    _onFrame(frame) {
        this._showLatest(frame, frame.timestamp);
    }

    _showLatest(frame, seq) {
        if (this._latest) { try { this._latest.close(); } catch (e) { /* closed */ } this.stats.dropped++; }
        this._latest = frame;
        this._latestSeq = seq;
        if (!this._drawQueued) {
            this._drawQueued = true;
            requestAnimationFrame(() => this._draw());
        }
    }

    _draw() {
        this._drawQueued = false;
        const f = this._latest;
        if (!f) return;
        this._latest = null;
        const w = f.displayWidth || f.width, h = f.displayHeight || f.height;
        if (this._canvas.width !== w || this._canvas.height !== h) { this._canvas.width = w; this._canvas.height = h; }
        this._ctx.drawImage(f, 0, 0);
        try { f.close(); } catch (e) { /* ImageBitmap closes too */ }
        this.stats.decoded++;
        this._fpsCount++;
        this._ackSoon(this._latestSeq);
    }

    _ackSoon(seq) {
        const now = performance.now();
        if (seq - this._lastAck >= 2 || now - this._lastAckAt > 60) {
            this._lastAck = seq;
            this._lastAckAt = now;
            this._send({ t: 'ack', seq, g: this._generation });
        }
    }

    _closeDecoder() {
        if (this._decoder) { try { this._decoder.close(); } catch (e) { /* closed */ } this._decoder = null; }
    }

    _tick() {
        const now = performance.now();
        this.stats.shownFps = Math.round(this._fpsCount * 1000 / (now - this._fpsAt));
        this._fpsCount = 0;
        this._fpsAt = now;
        this.dispatchEvent(new CustomEvent('stats', { detail: this.stats }));
    }

    // ───────── input ─────────
    get viewOnly() { return this._viewOnly; }
    set viewOnly(v) { this._viewOnly = !!v; }
    get qualityLevel() { return this._quality; }
    set qualityLevel(v) {
        this._quality = Number(v);
        if (this._state === 'connected') this._send({ t: 'q', level: LEVELS[this._quality] || 'balanced' });
    }

    focus() { try { this._canvas.focus({ preventScroll: true }); } catch (e) { /* ok */ } }
    blur() { try { this._canvas.blur(); } catch (e) { /* ok */ } }

    _pointer(x, y, mask) {
        if (this._viewOnly || this._state !== 'connected') return;
        const now = performance.now();
        if (mask !== this._lastMask || now - this._ptrAt >= 8) {
            this._flushPointer(x, y, mask);
        } else {
            this._ptrPending = [x, y, mask];                 // moves faster than 125 per second are merged into the latest one
            if (!this._ptrTimer) this._ptrTimer = setTimeout(() => { this._ptrTimer = null; if (this._ptrPending) this._flushPointer(...this._ptrPending); }, 8);
        }
    }

    _flushPointer(x, y, mask) {
        this._ptrPending = null;
        this._ptrAt = performance.now();
        this._lastMask = mask;
        this._send({ t: 'ptr', x: Math.round(x), y: Math.round(y), m: mask });
    }

    _key(keysym, code, down) {
        if (this._viewOnly || this._state !== 'connected') return;
        this._send({ t: 'key', k: keysym, c: typeof code === 'string' ? code.slice(0, 24) : '', d: down ? 1 : 0 });
    }

    sendKey(keysym, code, down) {
        if (this._viewOnly || this._state !== 'connected') return;
        if (down === undefined) {
            this._key(keysym, code, true);
            this._key(keysym, code, false);
        } else {
            this._key(keysym, code, down);
        }
    }

    sendCtrlAltDel() { if (!this._viewOnly) this._send({ t: 'cad' }); }

    clipboardPasteFrom(text) {
        if (this._viewOnly || this._state !== 'connected') return;
        this._send({ t: 'clip', text: String(text).slice(0, 262144) });
    }

    // a real mouse (desktop browser); touch is handled by the screen itself and never reaches these handlers
    _bindMouse() {
        const c = this._canvas;
        const pos = e => {
            const r = c.getBoundingClientRect();
            return [this._display.absX(e.clientX - r.left), this._display.absY(e.clientY - r.top)];
        };
        const mask = e => ((e.buttons & 1) ? 1 : 0) | ((e.buttons & 4) ? 2 : 0) | ((e.buttons & 2) ? 4 : 0);
        let wheelX = 0, wheelY = 0;
        c.addEventListener('mousedown', e => { this.focus(); const [x, y] = pos(e); this._flushPointer(x, y, mask(e)); e.preventDefault(); });
        c.addEventListener('mouseup', e => { const [x, y] = pos(e); this._flushPointer(x, y, mask(e)); e.preventDefault(); });
        c.addEventListener('mousemove', e => { const [x, y] = pos(e); this._pointer(x, y, mask(e)); });
        c.addEventListener('contextmenu', e => e.preventDefault());
        c.addEventListener('wheel', e => {
            if (this._viewOnly || this._state !== 'connected') return;
            e.preventDefault();
            const [x, y] = pos(e), m = mask(e);
            wheelY += e.deltaMode === 1 ? e.deltaY * 40 : e.deltaY;
            wheelX += e.deltaMode === 1 ? e.deltaX * 40 : e.deltaX;
            let steps = 0;
            while (Math.abs(wheelY) >= 40 && steps++ < 8) { const up = wheelY < 0; this._flushPointer(x, y, m | (up ? 8 : 16)); this._flushPointer(x, y, m); wheelY -= Math.sign(wheelY) * 40; }
            while (Math.abs(wheelX) >= 40 && steps++ < 8) { const left = wheelX < 0; this._flushPointer(x, y, m | (left ? 32 : 64)); this._flushPointer(x, y, m); wheelX -= Math.sign(wheelX) * 40; }
        }, { passive: false });
    }
}
