"""Frame boundaries of what ffmpeg writes to a pipe.

H.264 comes as FLV: every packet carries its own size, so one read of the pipe never has to guess where an access unit ends (raw Annex-B needs
the NEXT unit to know — one extra frame of delay). JPEG comes as a plain MJPEG sequence (SOI … EOI)."""
import struct


class FlvDemux:
    """feed(bytes) → [('config', avcC bytes), ('frame', is_key, ms, avcc_access_unit)]"""

    def __init__(self):
        self.buf = bytearray()
        self.header = False

    def feed(self, data):
        self.buf += data
        out = []
        b = self.buf
        if not self.header:
            if len(b) < 13:
                return out
            if bytes(b[:3]) != b'FLV':
                raise ValueError('ffmpeg вернул не FLV')
            hlen = struct.unpack('>I', b[5:9])[0]
            if len(b) < hlen + 4:
                return out
            del b[:hlen + 4]
            self.header = True
        while len(b) >= 11:
            kind = b[0]
            size = (b[1] << 16) | (b[2] << 8) | b[3]
            if len(b) < 11 + size + 4:
                break
            ms = (b[7] << 24) | (b[4] << 16) | (b[5] << 8) | b[6]
            body = bytes(b[11:11 + size])
            del b[:11 + size + 4]
            if kind != 9 or len(body) < 5 or (body[0] & 0x0F) != 7:
                continue
            ptype = body[1]
            if ptype == 0:
                out.append(('config', body[5:]))
            elif ptype == 1:
                out.append(('frame', (body[0] >> 4) == 1, ms, body[5:]))
        return out


class JpegSplit:
    def __init__(self):
        self.buf = bytearray()
        self.scan = 0

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            start = self.buf.find(b'\xff\xd8')
            if start < 0:
                self.buf.clear()
                self.scan = 0
                break
            if start:
                del self.buf[:start]
            end = self.buf.find(b'\xff\xd9', max(2, self.scan))
            if end < 0:
                self.scan = max(0, len(self.buf) - 1)
                break
            out.append(bytes(self.buf[:end + 2]))
            del self.buf[:end + 2]
            self.scan = 0
        return out
