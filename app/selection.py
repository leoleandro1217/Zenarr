"""Pure selection rules for explicitly authorized torrent manifests."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Candidate:
    infohash: str
    size: int
    category: int
    authorized: bool = False
    freeleech: bool = False
    category_scheme: str = "native"

def select(candidates, settings, existing_hashes=(), used_bytes=0,
           free_bytes=None, active_downloads=0, account_freeleech=False,
           download_allowed=True):
    """Plan only; no network calls or downloads. Unknown rights fail closed."""
    if not download_allowed or free_bytes is None:
        return []
    budget = min(int(settings.quota_tb * 1e12)-used_bytes,
                 free_bytes-int(settings.reserve_tb * 1e12))
    slots = max(0, settings.concurrency-active_downloads)
    seen = {h.lower() for h in existing_hashes}
    eligible = []
    for c in candidates:
        h = c.infohash.lower()
        if len(h) not in (40,64) or any(x not in "0123456789abcdef" for x in h):
            continue
        if not c.authorized:
            continue
        if c.category_scheme == "torznab":
            if c.category not in getattr(settings, "torznab_categories", ()):
                continue
        elif c.category_scheme == "native":
            if c.category not in {1,2,3,4,5,6,7,10}:
                continue
        else:
            continue
        if not int(settings.min_gb*1e9) <= c.size <= int(settings.max_gb*1e9):
            continue
        if settings.freeleech == "only" and not (c.freeleech or account_freeleech):
            continue
        eligible.append(c)
    eligible.sort(key=lambda c: (settings.freeleech=="prefer" and not (c.freeleech or account_freeleech), -c.size, c.infohash))
    result = []
    for c in eligible:
        if len(result) >= slots:
            break
        h = c.infohash.lower()
        if h in seen or c.size > budget:
            continue
        result.append(c)
        seen.add(h)
        budget -= c.size
    return result
