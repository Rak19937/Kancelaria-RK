"""Bounded Cloud response reads, without changing snapshot wire formats."""
from __future__ import annotations

CLOUD_JSON_BYTES=1024*1024
CLOUD_ERROR_BYTES=64*1024
# The existing restoration path accepts at most 512 MiB of ZIP; RKCLD2 adds
# 6-byte magic + 16 salt + 12 nonce + 16 authentication tag.
CLOUD_SNAPSHOT_BYTES=512*1024*1024+50
CHUNK_BYTES=1024*1024

class TransferLimitError(ValueError):
    pass

def read_limited(response, maximum):
    """Reject oversized, malformed or incomplete responses; no unbounded read."""
    if not isinstance(maximum,int) or maximum<0:raise ValueError('Nieprawidłowy limit odpowiedzi.')
    length=response.headers.get('Content-Length')
    expected=None
    if length is not None:
        try:
            if not isinstance(length,str) or not length.strip().isascii() or not length.strip().isdigit():raise ValueError('Content-Length')
            expected=int(length)
        except (ValueError,TypeError) as exc:
            raise TransferLimitError('Nieprawidłowy rozmiar odpowiedzi Cloud.') from exc
        if expected>maximum:raise TransferLimitError('Odpowiedź Cloud przekracza bezpieczny limit rozmiaru.')
    data=bytearray()
    while True:
        chunk=response.read(min(CHUNK_BYTES,maximum-len(data)+1))
        if not chunk:break
        if len(chunk)>maximum-len(data):raise TransferLimitError('Odpowiedź Cloud przekracza bezpieczny limit rozmiaru.')
        data.extend(chunk)
    if expected is not None and len(data)!=expected:raise TransferLimitError('Niekompletna odpowiedź Cloud.')
    return bytes(data)
