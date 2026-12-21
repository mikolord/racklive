"""Rack Live agent — «быстрый рабочий стол»: dials OUT to Rack Live, streams the screen (H.264 / JPEG) and applies the input it receives.

Standard library only (plus an `ffmpeg` binary for capture and encoding). The same code runs on Windows and macOS."""
try:
    from ._version import VERSION
except ImportError:
    VERSION = 'dev'
