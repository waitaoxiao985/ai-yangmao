import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import linkcheck


def offer(url, title="T"):
    return dict(title=title, line="chatgpt", deal_type="mirror_relay",
                price_cny=3.99, source="xychai", source_url=url)


class TestNormalize(unittest.TestCase):
    def test_old_entry_paths_rewritten_to_spa_hash_routes(self):
        self.assertEqual(linkcheck.normalize_source_url("https://new.xychatai.com/subscribe"),
                         "https://new.xychatai.com/pastel/#/subscribe")
        self.assertEqual(linkcheck.normalize_source_url("https://new.xychatai.com/vibe-code/dashboard"),
                         "https://new.xychatai.com/pastel/#/vibe-code/dashboard")

    def test_idempotent_and_unrelated_urls_untouched(self):
        canon = "https://new.xychatai.com/pastel/#/subscribe"
        self.assertEqual(linkcheck.normalize_source_url(canon), canon)
        for u in ("https://www.xychatai.com/pricing", "https://example.com/subscribe",
                  "https://new.xychatai.com/other"):
            self.assertEqual(linkcheck.normalize_source_url(u), u)


class TestFilterLiveLinks(unittest.TestCase):
    def test_drops_only_confirmed_dead_and_normalizes(self):
        status = {
            "https://new.xychatai.com/pastel/#/subscribe": "dead",
            "https://new.xychatai.com/pastel/#/vibe-code/dashboard": "ok",
            "https://example.com/403": "unverified",
            "https://example.com/410": "dead",
        }
        os_ = [offer("https://new.xychatai.com/subscribe", "A"),
               offer("https://new.xychatai.com/vibe-code/dashboard", "B"),
               offer("https://example.com/403", "C"),
               offer("https://example.com/410", "D")]
        kept, report = linkcheck.filter_live_links(
            os_, checker=lambda u: status[u], sleeper=lambda s: None)
        self.assertEqual([o["title"] for o in kept], ["B", "C"])
        self.assertEqual(kept[0]["source_url"], "https://new.xychatai.com/pastel/#/vibe-code/dashboard")
        self.assertEqual(report["checked"], 4)
        self.assertEqual(report["kept"], 2)
        self.assertEqual(report["removed"], 2)
        self.assertEqual(set(report["dead_urls"]), {
            "https://new.xychatai.com/pastel/#/subscribe", "https://example.com/410"})

    def test_distinct_urls_checked_once(self):
        calls = []
        def checker(u):
            calls.append(u)
            return "ok"
        os_ = [offer("https://example.com/a", "A"), offer("https://example.com/a", "B")]
        kept, report = linkcheck.filter_live_links(os_, checker=checker, sleeper=lambda s: None)
        self.assertEqual(len(kept), 2)
        self.assertEqual(calls, ["https://example.com/a"])
        self.assertEqual(report["checked"], 1)

    def test_check_link_status_classes(self):
        from urllib.error import HTTPError, URLError
        class Resp:
            def __init__(self, code): self.status = code
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return b""
        class Opener:
            def __init__(self, val): self.val = val
            def open(self, req, timeout):
                if isinstance(self.val, Exception): raise self.val
                if self.val >= 400:
                    raise urllib.error.HTTPError(req.full_url, self.val, "err", {}, None)
                return Resp(self.val)
        import urllib.request
        req = urllib.request.Request("https://example.com/x")
        self.assertEqual(linkcheck.check_link("https://example.com/x", opener=Opener(200)), "ok")
        self.assertEqual(linkcheck.check_link("https://example.com/x", opener=Opener(404)), "dead")
        self.assertEqual(linkcheck.check_link("https://example.com/x", opener=Opener(410)), "dead")
        self.assertEqual(linkcheck.check_link("https://example.com/x", opener=Opener(403)), "unverified")
        self.assertEqual(linkcheck.check_link("https://example.com/x",
                                              opener=Opener(URLError("timeout"))), "unverified")
