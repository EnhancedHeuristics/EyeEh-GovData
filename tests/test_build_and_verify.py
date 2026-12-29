from __future__ import annotations

import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest

from scripts.build_site import build_all_files, main as build_site_main
from scripts.verify_repo import find_unescaped_currency, verify_repo

REPO_ROOT = Path(__file__).resolve().parents[1]


class _HtmlAuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.html_attrs: dict[str, str | None] = {}
        self.metas: list[dict[str, str | None]] = []
        self.headings: list[tuple[int, str, bool]] = []
        self._h_lvl = 0
        self._h_vis = True
        self._h_buf: list[str] = []
        self._hidden_stack: list[str] = []
        self.tables_without_caption = 0
        self._in_table = False
        self._table_has_caption = False
        self.untranslated_placeholders: list[str] = []
        self.untranslated_aria_labels: list[tuple[str, str]] = []
        self.active_nav_hrefs: list[str] = []
        self.input_placeholders: dict[str, tuple[str, str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = dict(attrs)
        if "hidden" in ad:
            self._hidden_stack.append(tag)
        if tag == "html":
            self.html_attrs = ad
        elif tag == "meta":
            self.metas.append(ad)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._h_lvl = int(tag[1])
            cls_tokens = set((ad.get("class") or "").split())
            self._h_vis = not self._hidden_stack and "visually-hidden" not in cls_tokens
            self._h_buf = []
        elif tag == "table":
            self._in_table = True
            self._table_has_caption = False
        elif tag == "caption" and self._in_table:
            self._table_has_caption = True
        elif tag == "input" and ad.get("placeholder"):
            inp_id = str(ad.get("id") or "")
            if not (ad.get("data-en-placeholder") and ad.get("data-fr-placeholder")):
                self.untranslated_placeholders.append(inp_id)
            else:
                self.input_placeholders[inp_id] = (
                    str(ad.get("data-en-placeholder") or ""),
                    str(ad.get("data-fr-placeholder") or ""),
                )
        if ad.get("aria-label") and not (ad.get("data-en-aria-label") and ad.get("data-fr-aria-label")):
            self.untranslated_aria_labels.append((tag, str(ad["aria-label"])))
        if tag == "a" and ad.get("aria-current") == "page":
            self.active_nav_hrefs.append(str(ad.get("href") or ""))

    def handle_data(self, data: str) -> None:
        if self._h_lvl:
            self._h_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._h_lvl:
            self.headings.append((self._h_lvl, "".join(self._h_buf).strip(), self._h_vis))
            self._h_lvl = 0
        elif tag == "table" and self._in_table:
            if not self._table_has_caption:
                self.tables_without_caption += 1
            self._in_table = False
        if self._hidden_stack and self._hidden_stack[-1] == tag:
            self._hidden_stack.pop()


class BuildAndVerifyTests(unittest.TestCase):
    def test_build_site_is_deterministic_and_complete(self) -> None:
        first = build_all_files(REPO_ROOT)
        second = build_all_files(REPO_ROOT)
        self.assertEqual(first, second)
        for rel in (
            "index.html",
            "explore/index.html",
            "insights/index.html",
            "parliament/index.html",
            "immigration/index.html",
            "changes/index.html",
            "compare/index.html",
            "api/index.html",
            "portals/index.html",
            "about/index.html",
            "region-unavailable/index.html",
            "404.html",
            "domains/spending/index.html",
            "jurisdictions/ca/index.html",
            "jurisdictions/nu/index.html",
            "_headers",
            "sitemap.xml",
            "llms.txt",
        ):
            self.assertIn(rel, first)

    def test_auto_derived_asset_versions_match_sha256(self) -> None:
        expected_js = hashlib.sha256((REPO_ROOT / "site/assets/js/govdata.js").read_bytes()).hexdigest()[:8]
        expected_css = hashlib.sha256((REPO_ROOT / "site/assets/css/govdata.css").read_bytes()).hexdigest()[:8]
        self.assertRegex(expected_js, r"^[0-9a-f]{8}$")
        self.assertRegex(expected_css, r"^[0-9a-f]{8}$")

        files = build_all_files(REPO_ROOT)
        self.assertIn(f'<script src="/assets/js/govdata.js?v={expected_js}" defer></script>', files["index.html"])
        self.assertIn(f'<link rel="stylesheet" href="/assets/css/govdata.css?v={expected_css}">', files["index.html"])
        self.assertIn(f'<link rel="stylesheet" href="/assets/css/govdata.css?v={expected_css}">', files["404.html"])

    def test_bilingual_a11y_seo_and_nav_invariants_across_all_pages(self) -> None:
        files = build_all_files(REPO_ROOT)
        html_pages = {k: v for k, v in files.items() if k.endswith(".html")}
        self.assertEqual(len(html_pages), 33)

        for rel, html in html_pages.items():
            p = _HtmlAuditParser()
            p.feed(html)
            self.assertTrue(p.html_attrs.get("data-en-title"), f"missing data-en-title on {rel}")
            self.assertTrue(p.html_attrs.get("data-fr-title"), f"missing data-fr-title on {rel}")
            self.assertEqual(p.tables_without_caption, 0, f"table missing caption in {rel}")
            self.assertEqual(p.untranslated_placeholders, [], f"untranslated placeholder in {rel}")
            self.assertEqual(p.untranslated_aria_labels, [], f"untranslated aria-label in {rel}")

            # Heading hierarchy must not skip levels (e.g., h1 -> h3) across both
            # full DOM order and initial visible-heading order.
            self.assertTrue(p.headings, f"missing headings in {rel}")
            self.assertEqual(p.headings[0][0], 1, f"first heading is h{p.headings[0][0]} instead of h1 in {rel}")
            prev = 0
            for lvl, txt, _vis in p.headings:
                self.assertFalse(prev and lvl > prev + 1, f"heading skip h{prev}->h{lvl} ({txt}) in {rel}")
                prev = lvl
            prev_vis = 0
            for lvl, txt, vis in p.headings:
                if not vis:
                    continue
                self.assertFalse(prev_vis and lvl > prev_vis + 1, f"visible heading skip h{prev_vis}->h{lvl} ({txt}) in {rel}")
                prev_vis = lvl

            # SEO / Open Graph / theme-color metadata
            og_props = {m.get("property") for m in p.metas if m.get("property")}
            self.assertIn("og:title", og_props, f"missing og:title in {rel}")
            self.assertIn("og:description", og_props, f"missing og:description in {rel}")
            self.assertIn("og:type", og_props, f"missing og:type in {rel}")
            theme_metas = [m for m in p.metas if m.get("name") == "theme-color"]
            self.assertEqual(len(theme_metas), 2, f"expected light & dark theme-color metas in {rel}")
            twitter_cards = [m for m in p.metas if m.get("name") == "twitter:card"]
            self.assertEqual(len(twitter_cards), 1, f"missing twitter:card in {rel}")

        # Verify /jurisdictions/ exposes visible h2 headings before h3 cards (C2)
        p_jurs = _HtmlAuditParser()
        p_jurs.feed(files["jurisdictions/index.html"])
        vis_jurs = [(lvl, txt) for lvl, txt, vis in p_jurs.headings if vis]
        self.assertGreaterEqual(len(vis_jurs), 4)
        self.assertEqual(vis_jurs[0][0], 1)
        self.assertEqual(vis_jurs[1][0], 2)
        self.assertEqual(vis_jurs[2][0], 2)
        self.assertEqual(vis_jurs[3][0], 3)

        # Verify shortened /explore/ search placeholder fits 320px without mid-word clipping (C3)
        p_exp = _HtmlAuditParser()
        p_exp.feed(files["explore/index.html"])
        en_ph, fr_ph = p_exp.input_placeholders["explore-q"]
        self.assertLessEqual(len(en_ph), 28)
        self.assertLessEqual(len(fr_ph), 30)

        # Verify active_nav highlights Portals and maps domains/* to Explore
        p_portals = _HtmlAuditParser()
        p_portals.feed(files["portals/index.html"])
        self.assertEqual(p_portals.active_nav_hrefs, ["/portals/"])

        p_domain = _HtmlAuditParser()
        p_domain.feed(files["domains/spending/index.html"])
        self.assertEqual(p_domain.active_nav_hrefs, ["/explore/"])

        # Verify 404.html & region-unavailable/index.html inline FR copy and zero <script>
        for err_page in ("404.html", "region-unavailable/index.html"):
            self.assertNotIn("<script", files[err_page].lower())
            self.assertIn('lang="fr"', files[err_page])
        self.assertIn("Page introuvable", files["404.html"])

        # Verify homepage avoids internal Wave 7 jargon and hardcoded 343 MPs
        self.assertNotIn("Wave 7", files["index.html"])
        self.assertNotIn("343 MPs", files["index.html"])

    def test_headers_and_llms_txt_contracts(self) -> None:
        files = build_all_files(REPO_ROOT)
        hdrs = files["_headers"]
        self.assertIsNone(re.search(r"\bs-maxage\s*=", hdrs, re.I))
        for route in ("/404\n", "/404.html\n", "/region-unavailable/\n", "/region-unavailable/index.html\n"):
            self.assertIn(route, hdrs)
        self.assertGreaterEqual(hdrs.count("script-src 'none'"), 4)

        llms = files["llms.txt"]
        self.assertIn("https://govdata.eyeeh.ca/jurisdictions/", llms)
        self.assertIn("https://govdata.eyeeh.ca/domains/spending/", llms)
        self.assertIn("https://govdata.eyeeh.ca/domains/regional-municipal/", llms)
        self.assertNotIn("343 MPs", llms)
        self.assertIn("Disallow: /region-unavailable/", files["robots.txt"])

    def test_build_site_check_cli_matches_disk(self) -> None:
        self.assertEqual(build_site_main(["--check"]), 0)

    def test_find_unescaped_currency(self) -> None:
        self.assertEqual(find_unescaped_currency(r"Cost is \$0 and `$10`."), [])
        self.assertEqual(len(find_unescaped_currency("Cost is $10 today.")), 1)

    def test_verify_repo_passes(self) -> None:
        summary = verify_repo(REPO_ROOT)
        self.assertTrue(summary.startswith("verify_repo OK"))


if __name__ == "__main__":
    unittest.main()
