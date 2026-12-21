"""RFC 6455 framing used by the fast remote desktop (rackd/rdstream.py) and by its agent (agent/rlagent).

The stock reader in terminal.py unmasks byte by byte in Python and caps a frame at 1 MB — fine for a terminal, far too slow for a video
stream on a NAS CPU. Here the mask is applied with one big-integer XOR (C speed), frames may be fragmented, and the limit is explicit.
The module is standard library only so the very same file runs inside the agent on Windows and macOS.
"""
import base64
import hashlib
import os
import struct

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 8, 9, 10


class WSError(ValueError):
    pass


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def unmask(data, mask):
    n = len(data)
    if not n:
        return b''
    key = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, 'big') ^ int.from_bytes(key, 'big')).to_bytes(n, 'big')


def encode(payload, opcode=OP_BIN, mask=False):
    """one complete (FIN) frame. Servers send unmasked frames, clients MUST mask (RFC 6455 §5.1)"""
    n = len(payload)
    head = bytearray([0x80 | opcode])
    flag = 0x80 if mask else 0
    if n < 126:
        head.append(flag | n)
    elif n < 65536:
        head.append(flag | 126)
        head += struct.pack('>H', n)
    else:
        head.append(flag | 127)
        head += struct.pack('>Q', n)
    if mask:
        key = os.urandom(4)
        head += key
        payload = unmask(bytes(payload), key)
    return bytes(head) + bytes(payload)


class Reader:
    """Feeds on raw socket bytes, yields (opcode, payload) for whole messages; control frames may arrive between fragments."""

    def __init__(self, require_mask=False, forbid_mask=False, limit=8 << 20):
        self.buf = bytearray()
        self.require_mask = require_mask
        self.forbid_mask = forbid_mask
        self.limit = limit
        self.msg_op = None
        self.msg = bytearray()

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            b = self.buf
            if len(b) < 2:
                break
            fin, rsv, op = bool(b[0] & 0x80), b[0] & 0x70, b[0] & 0x0F
            masked, ln, i = bool(b[1] & 0x80), b[1] & 0x7F, 2
            if rsv:
                raise WSError('расширения WebSocket не поддерживаются')
            if self.require_mask and not masked:
                raise WSError('кадр клиента должен быть маскирован')
            if self.forbid_mask and masked:
                raise WSError('кадр сервера не должен быть маскирован')
            if ln == 126:
                if len(b) < 4:
                    break
                ln, i = struct.unpack('>H', b[2:4])[0], 4
            elif ln == 127:
                if len(b) < 10:
                    break
                ln, i = struct.unpack('>Q', b[2:10])[0], 10
            if ln > self.limit:
                raise WSError('слишком большой кадр')
            need = i + (4 if masked else 0) + ln
            if len(b) < need:
                break
            mask = bytes(b[i:i + 4]) if masked else b''
            i += 4 if masked else 0
            payload = bytes(b[i:i + ln])
            del self.buf[:need]
            if masked:
                payload = unmask(payload, mask)
            if op >= 8:                                   # control frames: whole, never fragmented
                if not fin or ln > 125:
                    raise WSError('неверный управляющий кадр')
                out.append((op, payload))
                continue
            if op == OP_CONT:
                if self.msg_op is None:
                    raise WSError('продолжение без начала')
            elif self.msg_op is not None:
                raise WSError('новое сообщение до конца прежнего')
            else:
                self.msg_op = op
            self.msg += payload
            if len(self.msg) > self.limit:
                raise WSError('слишком большое сообщение')
            if fin:
                out.append((self.msg_op, bytes(self.msg)))
                self.msg_op, self.msg = None, bytearray()
        return out
