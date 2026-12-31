"""Independent challenge questions and SQL oracles for evaluating the assistant."""

import time
import assistant
import database

COUNT = "COUNT(DISTINCT m.show_id)"
AVG = "ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2)"
BASE = " FROM movies m "
GENRE = "JOIN movie_genres mg ON mg.show_id=m.show_id JOIN genres g ON g.genre_id=mg.genre_id "
COUNTRY = "JOIN movie_countries mc ON mc.show_id=m.show_id JOIN countries c ON c.country_id=mc.country_id "


def scalar(question, expression, tail="", params=(), column="total_titles"):
    return question, "SELECT " + expression + BASE + tail, params, [column], False


CASES = [
    scalar("Count the horror titles from Japan", COUNT, GENRE + COUNTRY + "WHERE g.genre=? AND c.country_name=?", ("Horror", "Japan")),
    scalar("How many Drama movies from France were released after 2018?", COUNT, GENRE + COUNTRY + "WHERE g.genre=? AND c.country_name=? AND m.release_year>?", ("Drama", "France", 2018)),
    scalar("How many movies are not in the Horror genre?", COUNT, "WHERE NOT EXISTS (SELECT 1 FROM movie_genres x JOIN genres y ON y.genre_id=x.genre_id WHERE x.show_id=m.show_id AND y.genre=?)", ("Horror",)),
    scalar("Count titles from Canada excluding Comedy", COUNT, COUNTRY + "WHERE c.country_name=? AND NOT EXISTS (SELECT 1 FROM movie_genres x JOIN genres y ON y.genre_id=x.genre_id WHERE x.show_id=m.show_id AND y.genre=?)", ("Canada", "Comedy")),
    scalar("How many movies are both Drama and Romance?", COUNT, GENRE + "WHERE g.genre=? AND EXISTS (SELECT 1 FROM movie_genres x JOIN genres y ON y.genre_id=x.genre_id WHERE x.show_id=m.show_id AND y.genre=?)", ("Drama", "Romance")),
    scalar("How many titles were released between 2015 and 2018?", COUNT, "WHERE m.release_year BETWEEN ? AND ?", (2015, 2018)),
    scalar("How many movies have no votes?", COUNT, "WHERE m.vote_count=0"),
    scalar("Count movies with at least 5000 votes", COUNT, "WHERE m.vote_count>=?", (5000,)),
    scalar("How many films have a score above 8 and at least 1000 votes?", COUNT, "WHERE m.vote_average>? AND m.vote_count>=?", (8, 1000)),
    scalar("How many Science Fiction titles came out in 2019?", COUNT, GENRE + "WHERE g.genre=? AND m.release_year=?", ("Science Fiction", 2019)),
    scalar("What is the average score for Drama movies from Japan?", AVG, GENRE + COUNTRY + "WHERE g.genre=? AND c.country_name=?", ("Drama", "Japan"), "average_score"),
    scalar("What is the mean rating of horror movies released before 2017?", AVG, GENRE + "WHERE g.genre=? AND m.release_year<?", ("Horror", 2017), "average_score"),
    scalar("What is the average score for movies from India with at least 100 votes?", AVG, COUNTRY + "WHERE c.country_name=? AND m.vote_count>=?", ("India", 100), "average_score"),
    scalar("What is the average vote count for Comedy movies?", "ROUND(AVG(m.vote_count),2)", GENRE + "WHERE g.genre=?", ("Comedy",), "average_votes"),
    scalar("What is the average popularity of movies from Italy?", "ROUND(AVG(m.popularity),2)", COUNTRY + "WHERE c.country_name=?", ("Italy",), "average_popularity"),
    ("Compare average scores of Action and Drama", "SELECT g.genre," + AVG + " AS average_score" + BASE + GENRE + "WHERE g.genre IN ('Action','Drama') GROUP BY g.genre", (), ["genre", "average_score"], False),
    ("Compare average scores of Japan and France", "SELECT c.country_name," + AVG + " AS average_score" + BASE + COUNTRY + "WHERE c.country_name IN ('Japan','France') GROUP BY c.country_name", (), ["country", "average_score"], False),
    ("Show average score by release year", "SELECT m.release_year," + AVG + " AS average_score" + BASE + "GROUP BY m.release_year", (), ["release_year", "average_score"], False),
    ("Which 3 genres have the most titles?", "SELECT g.genre," + COUNT + " AS total_titles" + BASE + GENRE + "WHERE g.genre<>'Unknown' GROUP BY g.genre ORDER BY total_titles DESC,g.genre LIMIT 3", (), ["genre", "total_titles"], True),
    ("Which country has the most movies?", "SELECT c.country_name," + COUNT + " AS total_titles" + BASE + COUNTRY + "WHERE c.country_name<>'Unknown' GROUP BY c.country_name ORDER BY total_titles DESC,c.country_name LIMIT 1", (), ["country", "total_titles"], True),
    ("Show the 5 highest rated movies with at least 1000 votes", "SELECT m.title,m.vote_average,m.vote_count" + BASE + "WHERE m.vote_count>=1000 ORDER BY m.vote_average DESC,m.vote_count DESC,m.show_id LIMIT 5", (), ["title", "score", "votes"], True),
    ("Which 3 movies from Japan have the highest scores with at least 100 votes?", "SELECT m.title,m.vote_average,m.vote_count" + BASE + COUNTRY + "WHERE c.country_name='Japan' AND m.vote_count>=100 ORDER BY m.vote_average DESC,m.vote_count DESC,m.show_id LIMIT 3", (), ["title", "score", "votes"], True),
    ("List the 4 most popular Drama movies", "SELECT m.title,m.popularity" + BASE + GENRE + "WHERE g.genre='Drama' ORDER BY m.popularity DESC,m.show_id LIMIT 4", (), ["title", "popularity"], True),
    ("What is the vote count of Interstellar?", "SELECT title,vote_count FROM movies WHERE title=?", ("Interstellar",), ["title", "votes"], False),
    ("What genres does Inception have?", "SELECT m.title,g.genre" + BASE + GENRE + "WHERE m.title=?", ("Inception",), ["title", "genre"], False),
    ("What country is Interstellar from?", "SELECT m.title,c.country_name" + BASE + COUNTRY + "WHERE m.title=?", ("Interstellar",), ["title", "country"], False),
]


def run(cases=CASES):
    results = []
    for question, sql, params, columns, ordered in cases:
        start = time.monotonic()
        expected = database.query(sql, params)["rows"]
        try:
            answer = assistant.answer(question)
            actual = ([[row[answer["columns"].index(c)] for c in columns] for row in answer["rows"]]
                      if all(c in answer.get("columns", []) for c in columns) else [])
            if not ordered:
                actual, expected = sorted(actual, key=str), sorted(expected, key=str)
            passed = actual == expected
            detail = "" if passed else str(answer.get("plan", {})) + " " + answer.get("answer", "")
        except Exception as exc:
            passed, detail = False, str(exc)
        results.append({"question": question, "passed": passed, "detail": detail,
                        "seconds": round(time.monotonic() - start, 2)})
        print(("PASS " if passed else "FAIL ") + question + (" " + detail if detail else ""), flush=True)
    return results
