import os
import tempfile
import unittest
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
os.environ["CONFIG_DIR"] = tmp.name
os.environ["ZENARR_PASSWORD"] = "test-only-password"
os.environ.pop("C411_API_KEY", None)

from fastapi.testclient import TestClient
from app.main import app, Settings, destination_category, CatalogEntry, filter_catalog

class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.client.__enter__()
        self.auth = ("admin", "test-only-password")

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def test_auth_required(self):
        self.assertEqual(self.client.get("/api/settings").status_code, 401)

    def test_defaults(self):
        r = self.client.get("/api/settings", auth=self.auth)
        self.assertEqual(r.status_code, 200)
        s = r.json()
        self.assertEqual(s["category"], "Divers")
        self.assertTrue(s["dry_run"])
        self.assertEqual(s["min_gb"], 3)
        self.assertEqual(s["max_gb"], 4)

    def test_invalid_range(self):
        r = self.client.put("/api/settings", auth=self.auth, json={"min_gb": 5, "max_gb": 4})
        self.assertEqual(r.status_code, 400)

    def test_read_only(self):
        r = self.client.put("/api/settings", auth=self.auth, json={"dry_run": False})
        self.assertEqual(r.status_code, 400)

    def test_destination_modes(self):
        self.assertEqual(destination_category(Settings()), "Divers")
        self.assertEqual(destination_category(Settings(destination_mode="default", category="Divers")), "")
        self.assertEqual(destination_category(Settings(category="Films")), "Films")
        try:
            r = self.client.put("/api/settings", auth=self.auth, json={"destination_mode":"default","category":"Divers"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.client.get("/api/settings", auth=self.auth).json()["destination_mode"], "default")
            self.assertEqual(self.client.put("/api/settings", auth=self.auth, json={"destination_mode":"custom","category":""}).status_code,400)
        finally:
            self.client.put("/api/settings", auth=self.auth, json={})

    def test_activation_persistence(self):
        try:
            a = self.client.post("/api/planner/start",auth=self.auth).json()
            self.assertIsNotNone(a["activated_at"])
            self.client.post("/api/planner/pause",auth=self.auth)
            b = self.client.post("/api/planner/start",auth=self.auth).json()
            self.assertEqual(a["activated_at"],b["activated_at"])
        finally:
            self.client.post("/api/planner/reset",auth=self.auth)

    def test_discovery_modes(self):
        a = CatalogEntry(infohash="1"*40,size=3500000000,category=1,authorized=True,published_at=100)
        b = CatalogEntry(infohash="2"*40,size=3500000000,category=1,authorized=True,published_at=200)
        self.assertEqual(filter_catalog([a,b],"new",150),[b])
        self.assertEqual(filter_catalog([a,b],"catalog",150),[a])
        self.assertEqual(filter_catalog([a,b],"both",150),[a,b])
        self.assertEqual(filter_catalog([a,b],"both",None),[])

    def test_torznab_metadata_summary(self):
        from app.main import summarize_torznab_metadata
        payload = b'<rss xmlns:torznab="http://torznab.com/schemas/2015/feed"><channel><item><title>Example</title><link>https://example.invalid/secret</link><size>3500000000</size><pubDate>Tue, 01 Dec 2026 14:00:00 GMT</pubDate><torznab:attr name="infohash" value="1111111111111111111111111111111111111111"/><torznab:attr name="category" value="2000"/><torznab:attr name="downloadvolumefactor" value="0"/><torznab:attr name="license" value="CC0"/></item></channel></rss>'
        result = summarize_torznab_metadata(payload)
        self.assertEqual(result["sample_count"],1)
        self.assertEqual(result["coverage"],dict(size=1,publication=1,infohash=1,category=1,freeleech=1,license=1))
        self.assertEqual(result["authorized_count"],0)
        self.assertNotIn("https://example.invalid/secret",str(result))
        self.assertNotIn("Example",str(result))
        with self.assertRaises(ValueError):
            summarize_torznab_metadata(b'<!DOCTYPE rss><rss/>')

    def test_history(self):
        r = self.client.get("/api/history", auth=self.auth)
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.json(), list)

    def test_settings_roundtrip(self):
        r = self.client.put("/api/settings", auth=self.auth, json={"quota_tb": 12, "freeleech":"only"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/api/settings", auth=self.auth).json()["quota_tb"],12)
        self.client.put("/api/settings", auth=self.auth, json={})

if __name__ == "__main__":
    unittest.main()
