"""What ``differential.py`` and ``statements.py`` leave out of a comparison."""
import datetime


def plain(v):
    """Without what differs from run to run: times and random generation numbers."""
    if isinstance(v, datetime.datetime) or (isinstance(v, float) and v > 1e9):
        return 'T'
    if isinstance(v, int) and v > 1 << 40:
        return 'G'
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(plain(x) for x in v)
    return v
