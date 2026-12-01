#!/usr/bin/env python3
"""Check links and language isolation in the generated Vigil site."""
import argparse
from collections import defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit

ORIGIN = "https://gvte-kali.github.io"
LOCALES = ("fr", "en")


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.attributes = {}
        self.ids = set()
        self.references = []
        self.alternates = {}
        self.switch = {}
        self.navigation = []
        self.breadcrumbs = []
        self.canonical = None
        self.redirect = None
        self.search = None
        self.nav = None
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "html":
            self.attributes = attrs
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "nav":
            self.nav = attrs.get("id", attrs.get("class"))
        if tag == "link" and attrs.get("rel") == "alternate":
            self.alternates[attrs.get("hreflang")] = attrs.get("href")
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        if attrs.get("data-index"):
            self.search = attrs["data-index"]
            self.references.append(self.search)
        for attribute in ("href", "src"):
            if attrs.get(attribute):
                self.references.append(attrs[attribute])
        if tag != "a" or not attrs.get("href"):
            return
        if attrs.get("id") == "destination":
            self.redirect = attrs["href"]
        if self.nav == "site-nav":
            self.navigation.append(attrs["href"])
        if self.nav == "breadcrumb-nav":
            self.breadcrumbs.append(attrs["href"])
        if self.nav == "vigil-language-menu":
            self.switch[attrs.get("hreflang")] = (
                attrs["href"], attrs.get("aria-current"), attrs.get("aria-describedby"),
            )

    def handle_endtag(self, tag):
        if tag == "nav":
            self.nav = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("--baseurl", default="/vigil")
    args = parser.parse_args()
    base = args.baseurl.rstrip("/")
    errors = []

    def check(condition, message):
        if not condition:
            errors.append(message)

    def generated_url(path):
        url = "/" + path.relative_to(args.site).as_posix()
        return base + url.removesuffix("index.html") if path.name == "index.html" else base + url

    pages = {generated_url(path): Page(path) for path in args.site.rglob("*.html")}
    docs = {url: page for url, page in pages.items() if page.attributes.get("data-translation-key")}
    pairs = defaultdict(dict)

    def target_url(url, ref):
        target = urlsplit(urljoin(ORIGIN + url, ref))
        if (target.scheme, target.netloc) != ("https", "gvte-kali.github.io"):
            return None, None
        return unquote(target.path), unquote(target.fragment)

    for url, page in pages.items():
        for ref in page.references:
            target, anchor = target_url(url, ref)
            if target is None:
                continue
            check(target.startswith(base + "/"), f"{url}: prefix is missing in {ref}")
            if not target.startswith(base + "/"):
                continue
            relative = target[len(base):].lstrip("/")
            target_path = args.site / relative
            if target_path.is_dir():
                target_path /= "index.html"
            check(target_path.is_file(), f"{url}: broken link {ref}")
            html = pages.get(target) or pages.get(target.removesuffix("/index.html") + "/")
            if anchor and html and not html.redirect:
                check(anchor in html.ids, f"{url}: broken anchor {ref}")
        if page.redirect:
            target, _ = target_url(url, page.redirect)
            check(target in docs, f"{url}: redirect must lead directly to a documentation page")
            check(page.canonical == ORIGIN + target, f"{url}: redirect canonical mismatch")

    for url, page in docs.items():
        locale = page.attributes["lang"]
        key = page.attributes["data-translation-key"]
        check(locale in LOCALES and url.startswith(f"{base}/{locale}/"), f"{url}: incorrect locale")
        check(locale not in pairs[key], f"{url}: duplicate {locale} translation for {key}")
        pairs[key][locale] = url
        check(page.canonical == ORIGIN + url, f"{url}: incorrect canonical")
        check(page.search == f"{base}/{locale}/search.json", f"{url}: incorrect search index")

    for url, page in docs.items():
        locale = page.attributes["lang"]
        key = page.attributes["data-translation-key"]
        equivalents = pairs[key]
        for code in LOCALES:
            equivalent = equivalents.get(code)
            switch = page.switch.get(code)
            check(switch is not None, f"{url}: missing {code} language switch")
            if switch:
                href, current, hint = switch
                check(href == (equivalent or f"{base}/{code}/"), f"{url}: incorrect switch target {href}")
                check((current == "page") == (code == locale), f"{url}: incorrect active language")
                check(bool(hint) == (equivalent is None), f"{url}: incorrect fallback label")
            check(page.alternates.get(code) == (ORIGIN + equivalent if equivalent else None),
                  f"{url}: incorrect {code} hreflang")
        check(len(set(page.navigation)) == len(page.navigation), f"{url}: duplicate navigation links")
        expected = {path for path, doc in docs.items() if doc.attributes["lang"] == locale
                    and "data-nav-exclude" not in doc.attributes}
        check(set(page.navigation) == expected,
              f"{url}: wrong navigation entries {sorted(set(page.navigation) ^ expected)}")
        for parent in page.breadcrumbs:
            check(parent in expected, f"{url}: incorrect breadcrumb {parent}")

    for locale in LOCALES:
        index = json.loads((args.site / locale / "search.json").read_text(encoding="utf-8"))
        indexed = [entry["url"] for entry in index]
        expected = {url for url, page in docs.items() if page.attributes["lang"] == locale
                    and "data-search-exclude" not in page.attributes}
        check(set(indexed) == expected and len(indexed) == len(expected), f"{locale}: search index mismatch")
        check(all(entry["title"] and entry["text"].strip() for entry in index), f"{locale}: empty index entry")
        for entry in index:
            if entry["url"] not in docs:
                continue
            for section in entry["sections"]:
                check(section["anchor"] in docs[entry["url"]].ids,
                      f'{entry["url"]}: invalid search section {section["anchor"]}')
        print(f"{locale}: {sum(page.attributes['lang'] == locale for page in docs.values())} documentation pages, "
              f"{len(indexed)} searchable")

    global_index = args.site / "assets/js/search-data.json"
    check(not global_index.exists() or not json.loads(global_index.read_text()), "Global search index must be empty")

    root = pages[base + "/"]
    check(root.canonical == ORIGIN + base + "/", "Language chooser canonical mismatch")
    check(root.alternates == {"fr": f"{ORIGIN}{base}/fr/", "en": f"{ORIGIN}{base}/en/",
                             "x-default": f"{ORIGIN}{base}/"}, "Language chooser hreflang mismatch")
    check(not root.search and not root.navigation and not root.redirect, "Language chooser must be standalone")
    source_root = Path(__file__).resolve().parents[2] / "docs"
    for source in sorted(source_root.glob("*/*.md")) + sorted(source_root.glob("*/*/*.md")):
        frontmatter = source.read_text(encoding="utf-8").split("---", 2)[1]
        aliases = re.findall(r"^  - (/\S+)$", frontmatter, flags=re.MULTILINE)
        permalink = re.search(r"^permalink: (\S+)$", frontmatter, flags=re.MULTILINE)
        for alias in aliases:
            document = pages.get(base + alias)
            check(document is not None and document.redirect == base + permalink[1],
                  f"{source.name}: redirect {alias} is missing or incorrect")
    for key, equivalents in sorted(pairs.items()):
        for locale in LOCALES:
            if locale not in equivalents:
                print(f"Missing translation ({locale}): {key}")
    print(f"{len(pairs)} document identities, {sum(bool(page.redirect) for page in pages.values())} redirects")
    for error in sorted(set(errors)):
        print(f"ERROR: {error}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
