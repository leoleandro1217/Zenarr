import unittest
from types import SimpleNamespace
from app.selection import Candidate, select, evaluate

def candidate(n, size=4_000_000_000, category=1, authorized=True, freeleech=False):
    return Candidate(format(n, "040x"),size,category,authorized,freeleech)

class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.s = SimpleNamespace(min_gb=3,max_gb=4,quota_tb=10,reserve_tb=2,concurrency=10,freeleech="prefer")
    def plan(self, rows, **kw):
        return select(rows,self.s,**({"free_bytes":20_000_000_000_000}|kw))
    def test_bounds_and_rights(self):
        a,b=candidate(1,3_000_000_000),candidate(2)
        self.assertEqual(self.plan([a,b,candidate(3,2_999_999_999),candidate(4,4_000_000_001),candidate(5,authorized=False),candidate(6,category=8),candidate(7,category=9)]),[b,a])
    def test_duplicate_hash(self):
        a,b=candidate(1),candidate(2)
        self.assertEqual(self.plan([a,a,b],existing_hashes=[a.infohash]),[b])
    def test_freeleech(self):
        a,b=candidate(1),candidate(2,freeleech=True)
        self.assertEqual(self.plan([a,b]),[b,a])
        self.s.freeleech="only"
        self.assertEqual(self.plan([a,b]),[b])
        self.assertEqual(self.plan([a,b],account_freeleech=True),[a,b])
    def test_capacity(self):
        a,b=candidate(1),candidate(2)
        self.assertEqual(self.plan([a,b],free_bytes=2_004_000_000_000),[a])
        self.assertEqual(self.plan([a],free_bytes=None),[])
        self.assertEqual(self.plan([a],download_allowed=False),[])
        self.assertEqual(self.plan([a],active_downloads=10),[])
        self.assertEqual(self.plan([a,b],used_bytes=9_996_000_000_000),[a])

    def test_torznab_categories(self):
        self.s.torznab_categories = [2000]
        a = Candidate("1"*40, 3500000000, 2000, True, True, "torznab")
        b = Candidate("2"*40, 3500000000, 3000, True, True, "torznab")
        c = Candidate("3"*40, 3500000000, 2000, False, True, "torznab")
        self.assertEqual(self.plan([a,b,c]), [a])
        self.s.torznab_categories = []
        self.assertEqual(self.plan([a,b,c]), [])
        self.assertEqual(self.plan([candidate(4)]), [candidate(4)])

    def test_decision_report(self):
        a,b,c = candidate(1),candidate(2,2000000000),candidate(3,authorized=False)
        chosen,reasons = evaluate([a,b,c],self.s,free_bytes=20000000000000)
        self.assertEqual(chosen,[a])
        self.assertEqual(reasons,["Sélectionné","Taille hors limites","Partage non autorisé"])
        chosen,reasons = evaluate([a],self.s,free_bytes=None)
        self.assertEqual(chosen,[])
        self.assertEqual(reasons,["Capacité disque inconnue"])
