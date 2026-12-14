import unittest

from obsidian_mcp_lite.vault import Vault, VaultError, parse_frontmatter, extract_tags, snippet
from tests.helpers import make_vault


class ParsingTests(unittest.TestCase):
    def test_frontmatter_inline_and_block_lists(self):
        fm, body = parse_frontmatter("---\na: 1\nb: [x, 'y']\nc:\n  - p\n  - q\nd: true\n---\nBody")
        self.assertEqual(fm, {"a": "1", "b": ["x", "y"], "c": ["p", "q"], "d": True})
        self.assertEqual(body, "Body")

    def test_no_or_unclosed_frontmatter(self):
        self.assertEqual(parse_frontmatter("Just text"), ({}, "Just text"))
        self.assertEqual(parse_frontmatter("---\na: 1\nno end"), ({}, "---\na: 1\nno end"))

    def test_tags_ignore_code_and_headings(self):
        body = "# Heading\nText #real and #nested/tag.\n`#inline` \n```\n#fenced\n```\nurl.com/#anchor"
        self.assertEqual(extract_tags(body, {"tags": "fm-tag"}), {"real", "nested/tag", "fm-tag"})

    def test_snippet(self):
        text = "a " * 100 + "needle" + " b" * 100
        s = snippet(text, "needle", radius=10)
        self.assertTrue(s.startswith("...") and s.endswith("...") and "needle" in s)


class VaultTests(unittest.TestCase):
    def setUp(self):
        self._tmp, self.root = make_vault()
        self.vault = Vault(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_vault(self):
        with self.assertRaises(VaultError):
            Vault(self.root / "nope")

    def test_list_skips_hidden_folders(self):
        paths = [self.vault.relative(p) for p in self.vault.iter_paths()]
        self.assertEqual(paths, ["Ideas.md", "Welcome.md", "Daily/2026-12-14.md", "Projects/Roadmap.md"])

    def test_read_with_and_without_extension(self):
        self.assertEqual(self.vault.read("Projects/Roadmap").path, "Projects/Roadmap.md")
        self.assertEqual(self.vault.read("Projects\\Roadmap.md").frontmatter["tags"], ["project", "planning"])

    def test_path_traversal_is_refused(self):
        for bad in ["../outside.md", "/../../etc/passwd", "Projects/../../x.md", ".obsidian/workspace.md", ""]:
            with self.subTest(bad=bad), self.assertRaises(VaultError):
                self.vault.read(bad)

    def test_search_ranks_title_matches_first(self):
        results = self.vault.search("roadmap")
        self.assertEqual(results[0]["path"], "Projects/Roadmap.md")

    def test_search_requires_all_terms_and_ignores_hidden(self):
        paths = {r["path"] for r in self.vault.search("search engine")}
        self.assertEqual(paths, {"Ideas.md", "Projects/Roadmap.md", "Daily/2026-12-14.md"})
        self.assertEqual(self.vault.search("search unicorn"), [])
        with self.assertRaises(VaultError):
            self.vault.search("   ")

    def test_search_in_folder(self):
        self.assertEqual([r["path"] for r in self.vault.search("engine", folder="Daily")], ["Daily/2026-12-14.md"])

    def test_tags(self):
        self.assertEqual(self.vault.read("Ideas").tags, {"ideas", "project/active"})
        self.assertEqual(self.vault.find_by_tag("#project"), ["Ideas.md", "Projects/Roadmap.md"])
        self.assertEqual(self.vault.all_tags()["project"], 1)

    def test_backlinks_by_name_path_and_alias(self):
        self.assertEqual(self.vault.backlinks("Ideas"), ["Welcome.md", "Projects/Roadmap.md"])
        self.assertEqual(self.vault.backlinks("Projects/Roadmap"), ["Welcome.md"])

    def test_outgoing_links_resolve(self):
        links = {l["link"]: l["resolved"] for l in self.vault.outgoing_links("Projects/Roadmap")}
        self.assertEqual(links, {"ideas": "Ideas.md", "missing note": None})

    def test_create_and_append(self):
        self.assertEqual(self.vault.create("Inbox/New", "first"), "Inbox/New.md")
        with self.assertRaises(VaultError):
            self.vault.create("Inbox/New.md", "again")
        self.vault.append("Inbox/New", "second\n")
        self.assertEqual((self.root / "Inbox/New.md").read_text(encoding="utf-8"), "first\nsecond\n")
        with self.assertRaises(VaultError):
            self.vault.create("../escape", "x")


if __name__ == "__main__":
    unittest.main()
