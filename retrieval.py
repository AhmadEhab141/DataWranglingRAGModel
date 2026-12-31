"""Retrieve names and identities from the actual local database."""

from collections import defaultdict
from contextlib import closing
import re
import unicodedata

import database


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text).casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text, re.UNICODE))


class Catalog:
    def __init__(self):
        self.titles = defaultdict(list)
        self.ids = {}
        with closing(database.connect()) as conn:
            for sid, title, year in conn.execute("SELECT show_id,title,release_year FROM movies"):
                item = {"show_id": sid, "title": title, "release_year": year}
                self.titles[normalize(title)].append(item)
                self.ids[sid] = item
            self.genres = [r[0] for r in conn.execute("SELECT genre FROM genres ORDER BY genre")]
            self.countries = [r[0] for r in conn.execute("SELECT country_name FROM countries ORDER BY country_name")]
        self.title_lengths = sorted({len(t.split()) for t in self.titles if t}, reverse=True)
        self.categories = {}
        for kind, values in (("genre", self.genres), ("country", self.countries)):
            for value in values:
                if value != "Unknown":
                    self.categories[normalize(value)] = (kind, value)
        aliases = {"sci fi": ("genre", "Science Fiction"), "scifi": ("genre", "Science Fiction"),
                   "usa": ("country", "United States of America"), "us": ("country", "United States of America"),
                   "uk": ("country", "United Kingdom"), "british": ("country", "United Kingdom"),
                   "japanese": ("country", "Japan"), "american": ("country", "United States of America")}
        for alias, (kind, value) in aliases.items():
            if value in (self.genres if kind == "genre" else self.countries):
                self.categories[alias] = (kind, value)

    def retrieve(self, question):
        q = normalize(question)
        words = q.split()
        found, occupied = [], set()
        for size in self.title_lengths:
            for start in range(len(words) - size + 1):
                if any(i in occupied for i in range(start, start + size)):
                    continue
                key = " ".join(words[start:start + size])
                if key in self.categories and not re.search(
                    r"\b(?:movie|film|title|called|named)\s+" + re.escape(key) + r"\b", q
                ) and not re.search(r'["“\']' + re.escape(key) + r'["”\']', question, re.I):
                    continue
                # Single-word titles are often ordinary words. Require a clear title cue.
                proper_name = bool(re.search(r"\b(?:of|for|about|called|named)\s+" + re.escape(key) + r"\b", question, re.I)
                                   and re.search(r"\b" + re.escape(key.capitalize()) + r"\b", question)
                                   and key not in {"it", "us", "her", "up", "no", "the", "a", "an", "you"})
                if size == 1 and key != q and not proper_name and not re.search(
                    r"(?:movie|film|title|called|named)\s+" + re.escape(key) + r"\b", q
                ) and not re.search(r'["“\']' + re.escape(key) + r'["”\']', question, re.I):
                    continue
                if key in self.titles:
                    found.extend(self.titles[key][:5])
                    occupied.update(range(start, start + size))
                    if len(found) >= 5:
                        break
            if len(found) >= 5:
                break
        categories = []
        padded = " " + q + " "
        for key, (kind, value) in sorted(self.categories.items(), key=lambda x: -len(x[0])):
            if " " + key + " " in padded:
                if key == "us" and not re.search(r"\bUS\b", question):
                    continue
                if not any(k == kind and v == value for k, v, _ in categories):
                    categories.append((kind, value, key))
                padded = padded.replace(" " + key + " ", " ")
        return {"titles": found, "categories": [{"field": k, "value": v, "mention": m} for k, v, m in categories]}


CATALOG = Catalog()
