"""Wire format shared with rackd/rdstream.py (kept tiny on purpose; see the docstring there)."""
import hashlib
import hmac
import struct

PROTO = 1
FRAME = struct.Struct('>BBII')          # kind (1 video, 2 image), flags (bit 0: key frame), sequence, milliseconds
KIND_VIDEO, KIND_IMAGE = 1, 2
F_KEY = 1


def sign(secret_hex, *parts):
    msg = b'rl-stream-v1|' + b'|'.join(p if isinstance(p, bytes) else str(p).encode() for p in parts)
    return hmac.new(bytes.fromhex(secret_hex), msg, hashlib.sha256).hexdigest()


def pack_frame(kind, key, seq, ms, payload):
    return FRAME.pack(kind, F_KEY if key else 0, seq & 0xFFFFFFFF, ms & 0xFFFFFFFF) + payload


def avc_codec_string(avcc):
    """'avc1.640028' from an avcC record (profile, compatibility, level)"""
    if len(avcc) < 4 or avcc[0] != 1:
        raise ValueError('неверная запись avcC')
    return 'avc1.%02X%02X%02X' % (avcc[1], avcc[2], avcc[3])
