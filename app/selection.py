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

def evaluate(candidates, settings, existing_hashes=(), used_bytes=0,
             free_bytes=None, active_downloads=0, account_freeleech=False,
             download_allowed=True):
    """Return a dry-run plan and per-entry decisions, using the same rules."""
    quota = int(settings.quota_tb * 1e12)-used_bytes
    space = None if free_bytes is None else free_bytes-int(settings.reserve_tb * 1e12)
    slots = max(0, settings.concurrency-active_downloads)
    existing = {h.lower() for h in existing_hashes}
    seen = set(existing)
    decisions = [None] * len(candidates)
    eligible = []
    def mark(i, reason):
        decisions[i] = reason
    for i,c in enumerate(candidates):
        h = c.infohash.lower()
        if not c.authorized:
            mark(i,"Partage non autorisé")
        elif len(h) not in (40,64) or any(x not in "0123456789abcdef" for x in h):
            mark(i,"Infohash invalide")
        elif not ((c.category_scheme == "torznab" and c.category in getattr(settings,"torznab_categories",()))
                  or (c.category_scheme == "native" and c.category in {1,2,3,4,5,6,7,10})):
            mark(i,"Catégorie exclue")
        elif not int(settings.min_gb*1e9) <= c.size <= int(settings.max_gb*1e9):
            mark(i,"Taille hors limites")
        elif settings.freeleech == "only" and not (c.freeleech or account_freeleech):
            mark(i,"Freeleech requis")
        elif h in existing:
            mark(i,"Déjà présent dans qBittorrent")
        elif not download_allowed:
            mark(i,"Compte non autorisé")
        elif space is None:
            mark(i,"Capacité disque inconnue")
        else:
            eligible.append((i,c))
    eligible.sort(key=lambda pair: (settings.freeleech=="prefer" and not (pair[1].freeleech or account_freeleech), -pair[1].size, pair[1].infohash))
    result = []
    for i,c in eligible:
        h = c.infohash.lower()
        if h in seen:
            mark(i,"Doublon du catalogue")
        elif len(result) >= slots:
            mark(i,"Limite de concurrence")
        elif c.size > quota:
            mark(i,"Quota insuffisant")
        elif c.size > space:
            mark(i,"Réserve disque protégée")
        else:
            result.append(c)
            seen.add(h)
            quota -= c.size
            space -= c.size
            mark(i,"Sélectionné")
    return result, decisions

def select(candidates, settings, existing_hashes=(), used_bytes=0,
           free_bytes=None, active_downloads=0, account_freeleech=False,
           download_allowed=True):
    return evaluate(list(candidates), settings, existing_hashes, used_bytes,
                    free_bytes, active_downloads, account_freeleech,
                    download_allowed)[0]
