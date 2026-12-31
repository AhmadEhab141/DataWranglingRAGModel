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
        demonyms = {"french": "France", "german": "Germany", "italian": "Italy", "indian": "India",
                    "canadian": "Canada", "australian": "Australia", "spanish": "Spain",
                    "brazilian": "Brazil", "mexican": "Mexico", "chinese": "China",
                    "swedish": "Sweden", "danish": "Denmark", "norwegian": "Norway",
                    "dutch": "Netherlands", "russian": "Russia", "turkish": "Turkey",
                    "egyptian": "Egypt", "south korean": "South Korea", "irish": "Ireland",
                    "argentinian": "Argentina", "polish": "Poland", "thai": "Thailand"}
        aliases.update({name: ("country", country) for name, country in demonyms.items()})
        for genre in self.genres:
            if genre == "Unknown":
                continue
            plural = genre[:-1] + "ies" if genre.endswith("y") else genre + "s"
            aliases[plural.casefold()] = ("genre", genre)
        for alias, (kind, value) in aliases.items():
            if value in (self.genres if kind == "genre" else self.countries):
                self.categories[alias] = (kind, value)

    def retrieve(self, question):
        q = normalize(question)
        words = q.split()
        category_spans = []
        for name in self.categories:
            parts = name.split()
            for start in range(len(words) - len(parts) + 1):
                if words[start:start + len(parts)] == parts:
                    category_spans.append((start, start + len(parts)))
        found, occupied = [], set()
        for size in self.title_lengths:
            for start in range(len(words) - size + 1):
                if any(i in occupied for i in range(start, start + size)):
                    continue
                key = " ".join(words[start:start + size])
                if any(a <= start and start + size <= b for a, b in category_spans):
                    explicit_title = re.search(r"\b(?:movie|film|title|called|named)\s+" + re.escape(key) + r"\b", q)
                    quoted_title = re.search(r'["“\']' + re.escape(key) + r'["”\']', question, re.I)
                    if not explicit_title and not quoted_title:
                        continue
                if key.isdigit() and key != q and not re.search(
                    r'["“\']' + re.escape(key) + r'["”\']|\b(?:called|named|title)\s+' + re.escape(key) + r"\b",
                    question, re.I
                ):
                    continue
                if key in self.categories and not re.search(
                    r"\b(?:movie|film|title|called|named)\s+" + re.escape(key) + r"\b", q
                ) and not re.search(r'["“\']' + re.escape(key) + r'["”\']', question, re.I):
                    continue
                # Single-word titles are often ordinary words. Require a clear title cue.
                proper_name = bool(re.search(r"\b" + re.escape(key.capitalize()) + r"\b", question)
                                   and key not in {"it", "us", "her", "up", "no", "the", "a", "an", "you",
                                                   "what", "which", "how", "show", "count", "list", "give",
                                                   "compare", "calculate", "tell", "find", "most", "top",
                                                   "in", "of", "for", "and", "is", "are", "was", "were",
                                                   "from", "with", "by", "when", "who", "where", "why",
                                                   "there", "its", "number", "total", "average", "rating",
                                                   "score", "votes", "genre", "country", "movies", "titles",
                                                   "films", "highest", "lowest", "popular", "released", "year"})
                if key in {"it", "us", "her", "up", "no"}:
                    proper_name = bool(re.search(r"\b(?:of|called|named|titled)\s+" + re.escape(key.capitalize()) + r"\b", question))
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
