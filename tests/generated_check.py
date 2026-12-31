"""Generate unseen combinations of filters and check local plans against SQL.

Questions the local planner cannot interpret are counted as deferred. Ollama
is deliberately disabled in this offline check.
"""

from collections import Counter
from pathlib import Path
import random
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database


def cases(size=300):
    rng = random.Random(193)
    genres = [g for g in assistant.CATALOG.genres if g != "Unknown"]
    countries = [c for c in assistant.CATALOG.countries if c != "Unknown"]
    for _ in range(size):
        genre, country = rng.choice(genres), rng.choice(countries)
        year, votes = rng.randint(2011, 2024), rng.choice([10, 100, 500, 1000, 5000])
        kind = rng.choice(["count", "avg", "rank"])
        scope = rng.choice(["genre", "country", "both", "exclude"])
        clauses, params = [], []
        if scope in ("genre", "both", "exclude"):
            neg = "NOT " if scope == "exclude" else ""
            clauses.append(neg + "EXISTS (SELECT 1 FROM movie_genres l JOIN genres g ON g.genre_id=l.genre_id "
                           "WHERE l.show_id=m.show_id AND g.genre=?)")
            params.append(genre)
        if scope in ("country", "both", "exclude"):
            clauses.append("EXISTS (SELECT 1 FROM movie_countries l JOIN countries c ON c.country_id=l.country_id "
                           "WHERE l.show_id=m.show_id AND c.country_name=?)")
            params.append(country)
        label = {"genre": genre + " movies", "country": "movies from " + country,
                 "both": genre + " movies from " + country,
                 "exclude": "movies from " + country + " excluding " + genre}[scope]
        if rng.choice([True, False]):
            clauses.append("m.release_year>?")
            params.append(year)
            label += f" released after {year}"
        if rng.choice([True, False]) or kind == "rank":
            clauses.append("m.vote_count>=?")
            params.append(votes)
            label += f" with at least {votes} votes"
        where = " WHERE " + " AND ".join(clauses)
        if kind == "count":
            question = rng.choice(["How many " + label + " are there?", "Count " + label])
            sql = "SELECT COUNT(DISTINCT m.show_id) FROM movies m" + where
            columns, ordered = ["total_titles"], False
        elif kind == "avg":
            question = rng.choice(["What is the average score of " + label + "?",
                                   "Calculate the mean rating for " + label])
            sql = ("SELECT ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) "
                   "FROM movies m" + where)
            columns, ordered = ["average_score"], False
        else:
            n = rng.randint(1, 5)
            question = f"Show the {n} highest rated {label}"
            sql = ("SELECT m.title,m.vote_average FROM movies m" + where
                   + f" ORDER BY m.vote_average DESC,m.vote_count DESC,m.show_id LIMIT {n}")
            columns, ordered = ["title", "score"], True
        yield question, sql, params, columns, ordered


def run():
    stats = Counter()
    with patch.object(assistant, "plan_question", side_effect=RuntimeError("deferred")):
        for question, sql, params, columns, ordered in cases():
            expected = database.query(sql, params)["rows"]
            try:
                result = assistant.answer(question)
                actual = [[row[result["columns"].index(c)] for c in columns] for row in result["rows"]]
                if not ordered:
                    actual, expected = sorted(actual, key=str), sorted(expected, key=str)
                outcome = "correct" if actual == expected else "wrong"
            except (RuntimeError, KeyError, ValueError):
                outcome = "deferred"
            stats[outcome] += 1
            if outcome == "wrong" and stats[outcome] <= 15:
                print("WRONG", question, flush=True)
            if outcome == "deferred" and stats[outcome] <= 15:
                print("DEFERRED", question, flush=True)
    print(dict(stats), flush=True)
    return stats


if __name__ == "__main__":
    run()
