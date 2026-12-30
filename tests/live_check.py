"""Optional accuracy checks using the installed Ollama model and real database."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database


def query(sql, params=()):
    return database.query(sql, params)["rows"]


def ask(question, expected=None, history=None):
    start = time.monotonic()
    result = assistant.answer(question, history)
    print(f"{question} ({time.monotonic() - start:.1f}s) {result['answer']}", flush=True)
    if expected is not None:
        assert result.get("rows") == expected, (question, result, expected)
    return result


def turn(question, result):
    return {"question": question, "answer": result["answer"],
            "plan": result.get("plan", {}), "ids": result.get("ids", [])}


history = []
q = "Show the highest rated movie"
top = ask(q)
assert len(top["ids"]) == 1
history.append(turn(q, top))
sid = top["ids"][0]
expected = query("SELECT title,vote_average FROM movies WHERE show_id=?", (sid,))
ask("What's its rating?", expected, history)
ask("What is the score of Interstellar?", query("SELECT title,vote_average FROM movies WHERE title=?", ("Interstellar",)))
ask("How many titles were released in 2020?", query("SELECT COUNT(*) FROM movies WHERE release_year=2020"))
q = "What is the average score of Japanese movies?"
sql = ("SELECT ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) "
       "FROM movies m JOIN movie_countries mc ON m.show_id=mc.show_id "
       "JOIN countries c ON c.country_id=mc.country_id WHERE c.country_name=?")
first = ask(q, query(sql, ("Japan",)))
ask("What about the United Kingdom?", query(sql, ("United Kingdom",)), [turn(q, first)])
ask("How many movies have popularity above 100?", query("SELECT COUNT(*) FROM movies WHERE popularity>100"))
ask("Show the 3 titles with the most votes",
    query("SELECT title,vote_count FROM movies ORDER BY vote_count DESC,show_id LIMIT 3"))
ask("Show titles by release year",
    query("SELECT release_year,COUNT(DISTINCT show_id) FROM movies GROUP BY release_year ORDER BY release_year"))
print("Live checks passed.")
