"""Evaluate answers against independent read-only SQL on the local database."""

import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database


def category_metric(kind, metric):
    table, link, key, label = (("genres", "movie_genres", "genre_id", "genre") if kind == "genre"
                              else ("countries", "movie_countries", "country_id", "country_name"))
    measure = "COUNT(DISTINCT m.show_id)" if metric == "count" else "ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2)"
    return (f"SELECT {measure} FROM movies m JOIN {link} l ON l.show_id=m.show_id "
            f"JOIN {table} c ON c.{key}=l.{key} WHERE c.{label}=?")


COUNT = "SELECT COUNT(*) FROM movies"
AVG = "SELECT ROUND(AVG(CASE WHEN vote_count>0 THEN vote_average END),2) FROM movies WHERE 1=1"
TITLE = "SELECT title,vote_average FROM movies WHERE title=?"
GENRE = category_metric("genre", "count")
COUNTRY = category_metric("country", "average")
CASES = [
    ("How many titles are in the database?", COUNT, (), "rows"),
    ("What is the total number of movies?", COUNT, (), "rows"),
    ("How many movies came out in 2022?", COUNT + " WHERE release_year=2022", (), "rows"),
    ("How many titles were released after 2021?", COUNT + " WHERE release_year>2021", (), "rows"),
    ("Count the Drama movies", GENRE, ("Drama",), "rows"),
    ("How many comedy movies are there?", GENRE, ("Comedy",), "rows"),
    ("What is the average score of all movies?", AVG, (), "rows"),
    ("What is the mean rating of Japanese movies?", COUNTRY, ("Japan",), "rows"),
    ("What is the average score of movies from France?", COUNTRY, ("France",), "rows"),
    ("What is the average score of movies released in 2023?", AVG + " AND release_year=2023", (), "rows"),
    ("How many movies have popularity above 100?", COUNT + " WHERE popularity>100", (), "rows"),
    ("How many titles have at least 10000 votes?", COUNT + " WHERE vote_count>=10000", (), "rows"),
    ("What is the score of Interstellar?", TITLE, ("Interstellar",), "rows"),
    ("What is the rating of Inception?", TITLE, ("Inception",), "rows"),
    ("Show the 3 titles with the most votes", "SELECT title,vote_count FROM movies ORDER BY vote_count DESC,show_id LIMIT 3", (), "rows"),
    ("Show titles by release year", "SELECT release_year,COUNT(*) FROM movies GROUP BY release_year ORDER BY release_year", (), "rows"),
    ("What are the most common genres?", "SELECT g.genre,COUNT(DISTINCT m.show_id) n FROM movies m JOIN movie_genres l ON l.show_id=m.show_id JOIN genres g ON g.genre_id=l.genre_id WHERE g.genre<>'Unknown' GROUP BY g.genre ORDER BY n DESC LIMIT 10", (), "rows"),
    ("Which genre has the highest average score?", "SELECT g.genre,ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) a FROM movies m JOIN movie_genres l ON l.show_id=m.show_id JOIN genres g ON g.genre_id=l.genre_id GROUP BY g.genre ORDER BY a DESC LIMIT 1", (), "rows"),
    ("Which 5 movies released after 2020 have the highest scores with at least 1000 votes?", "SELECT title,vote_average FROM movies WHERE release_year>2020 AND vote_count>=1000 ORDER BY vote_average DESC,vote_count DESC,show_id LIMIT 5", (), "first_two"),
]

# Each turn is checked against independent SQL. History is the actual assistant output.
CONVERSATIONS = [
    [("What is the average score of Japanese movies?", COUNTRY, ("Japan",)),
     ("What about France?", COUNTRY, ("France",)),
     ("And the United Kingdom?", COUNTRY, ("United Kingdom",))],
    [("How many titles were released in 2020?", COUNT + " WHERE release_year=2020", ()),
     ("What about 2021?", COUNT + " WHERE release_year=2021", ()),
     ("And 2022?", COUNT + " WHERE release_year=2022", ())],
    [("What is the score of Interstellar?", TITLE, ("Interstellar",)),
     ("How many votes does it have?", "SELECT title,vote_count FROM movies WHERE title=?", ("Interstellar",))],
    [("What is the rating of Inception?", TITLE, ("Inception",)),
     ("What year was it released?", "SELECT title,release_year FROM movies WHERE title=?", ("Inception",))],
    [("Show the 3 titles with the most votes", "SELECT title,vote_count FROM movies ORDER BY vote_count DESC,show_id LIMIT 3", ()),
     ("What's the second one's rating?", "SELECT title,vote_average FROM movies WHERE show_id=(SELECT show_id FROM movies ORDER BY vote_count DESC,show_id LIMIT 1 OFFSET 1)", ())],
    [("Show the 3 titles with the most votes", "SELECT title,vote_count FROM movies ORDER BY vote_count DESC,show_id LIMIT 3", ()),
     ("How many of them are there?", "SELECT COUNT(*) FROM (SELECT show_id FROM movies ORDER BY vote_count DESC,show_id LIMIT 3)", ())],
    [("Show the 3 titles with the most votes", "SELECT title,vote_count FROM movies ORDER BY vote_count DESC,show_id LIMIT 3", ()),
     ("What's its rating?", None, ()),
     ("Second one", "SELECT title,vote_average FROM movies WHERE show_id=(SELECT show_id FROM movies ORDER BY vote_count DESC,show_id LIMIT 1 OFFSET 1)", ())],
]


def comparable(rows, mode):
    if mode == "first_two":
        rows = [row[:2] for row in rows]
    return [[round(v, 3) if isinstance(v, float) else v for v in row] for row in rows]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--challenge", action="store_true", help="Run the additional independent challenge set")
    parser.add_argument("--holdout", action="store_true", help="Run additional paraphrase and edge cases")
    args = parser.parse_args()
    results = []
    for question, sql, params, mode in CASES:
        expected = database.query(sql, params)["rows"]
        start = time.monotonic()
        try:
            result = assistant.answer(question)
            actual = result.get("rows", [])
            if mode == "first_two":
                actual = [[row[i] for i in (result["columns"].index("title"), result["columns"].index("score"))]
                          for row in actual] if "title" in result.get("columns", []) and "score" in result.get("columns", []) else actual
            passed = comparable(actual, mode) == comparable(expected, mode)
            detail = "" if passed else str(result.get("plan", {}))
        except Exception as exc:
            passed, detail = False, str(exc)
        entry = {"question": question, "passed": passed, "seconds": round(time.monotonic() - start, 2), "detail": detail}
        results.append(entry)
        print(("PASS " if passed else "FAIL ") + question + (" " + detail if detail else ""), flush=True)
    for conversation in CONVERSATIONS:
        history = []
        for question, sql, params in conversation:
            start = time.monotonic()
            try:
                result = assistant.answer(question, history)
                actual = result.get("rows", [])
                if sql is None:
                    passed = not result.get("sql") and "which title" in result["answer"].lower()
                else:
                    expected = database.query(sql, params)["rows"]
                    passed = comparable(actual, "rows") == comparable(expected, "rows")
                detail = "" if passed else str(result.get("plan", {})) + " " + result.get("answer", "")
                history.append({"question": question, "answer": result["answer"],
                                "plan": result.get("plan", {}), "ids": result.get("ids", [])})
            except Exception as exc:
                passed, detail = False, str(exc)
            results.append({"question": question, "passed": passed,
                            "seconds": round(time.monotonic() - start, 2), "detail": detail})
            print(("PASS " if passed else "FAIL ") + question + (" " + detail if detail else ""), flush=True)
    if args.challenge:
        import challenge
        results.extend(challenge.run())
    if args.holdout:
        import challenge, holdout
        results.extend(challenge.run(holdout.CASES))
    report = {"passed": sum(r["passed"] for r in results), "total": len(results), "results": results}
    print(f"Score: {report['passed']}/{report['total']}", flush=True)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
