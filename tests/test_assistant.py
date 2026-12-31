"""Offline tests for retrieval, safe query planning and follow-up context."""

from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database
from planning import compile_plan


def turn(question, result):
    return {"question": question, "answer": result["answer"],
            "plan": result.get("plan", {}), "ids": result.get("ids", [])}


def rows(sql, params=()):
    return database.query(sql, params)["rows"]


class DatabaseTests(unittest.TestCase):
    def test_read_only(self):
        for sql in ("DELETE FROM movies", "WITH x AS (SELECT 1) DELETE FROM movies",
                    "SELECT 1; DELETE FROM movies", "SELECT * FROM sqlite_master",
                    "SELECT load_extension('x')", "ATTACH DATABASE 'x.db' AS x"):
            with self.subTest(sql=sql), self.assertRaises((ValueError, sqlite3.Error)):
                database.query(sql)

    def test_parameterized_filters(self):
        plan = {"fields": ["total_titles"], "filters": [
            {"field": "genre", "op": "eq", "value": "Drama' OR 1=1 --"}],
            "order_by": "", "direction": "desc", "limit": 10}
        sql, params = compile_plan(plan)
        self.assertNotIn(params[0], sql)
        self.assertEqual(rows(sql, params), [[0]])

    def test_comparison_does_not_double_count(self):
        plan = {"fields": ["genre", "total_titles"], "filters": [
            {"field": "genre", "op": "eq", "value": "Drama"},
            {"field": "genre", "op": "eq", "value": "Comedy"}],
            "order_by": "", "direction": "desc", "limit": 10}
        sql, params = compile_plan(plan)
        result = dict(rows(sql, params))
        for genre in ("Drama", "Comedy"):
            expected = rows("SELECT COUNT(DISTINCT m.show_id) FROM movies m "
                            "JOIN movie_genres mg ON m.show_id=mg.show_id "
                            "JOIN genres g ON g.genre_id=mg.genre_id WHERE g.genre=?", (genre,))[0][0]
            self.assertEqual(result[genre], expected)


class AssistantTests(unittest.TestCase):
    def test_title_lookup_and_followup(self):
        title = "Inácio Garapa, Um Matuto Sonhador"
        found = assistant.CATALOG.retrieve(title)["titles"]
        self.assertEqual(len(found), 1)
        sid = found[0]["show_id"]
        history = [{"question": "Which movie has the highest score?", "answer": "",
                    "plan": {}, "ids": [sid]}]
        result = assistant.answer("What's its rating?", history)
        expected = rows("SELECT title,vote_average FROM movies WHERE show_id=?", (sid,))
        self.assertEqual(result["rows"], expected)
        self.assertEqual(result["ids"], [sid])

    def test_named_title(self):
        result = assistant.answer("What is the score of Interstellar?")
        self.assertEqual(result["rows"], rows("SELECT title,vote_average FROM movies WHERE title=?", ("Interstellar",)))

    def test_elliptical_category_and_year(self):
        plan = {"fields": ["average_score"], "filters": [
            {"field": "country", "op": "eq", "value": "Japan"}],
            "order_by": "", "direction": "desc", "limit": 10, "clarification": ""}
        history = [{"question": "What is the average score of Japanese movies?", "plan": plan, "ids": []}]
        result = assistant.answer("What about the United Kingdom?", history)
        expected = rows("SELECT ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) "
                        "FROM movies m JOIN movie_countries mc ON m.show_id=mc.show_id "
                        "JOIN countries c ON c.country_id=mc.country_id WHERE c.country_name=?", ("United Kingdom",))
        self.assertEqual(result["rows"], expected)
        plan["filters"] = [{"field": "release_year", "op": "eq", "value": "2020"}]
        plan["fields"] = ["total_titles"]
        result = assistant.answer("What about 2021?", history)
        self.assertEqual(result["rows"], rows("SELECT COUNT(*) FROM movies WHERE release_year=?", (2021,)))

    def test_rankings_and_breakdown(self):
        result = assistant.answer("What are the most common genres?")
        expected = rows("SELECT g.genre,COUNT(DISTINCT m.show_id) AS n FROM movies m "
                        "JOIN movie_genres mg ON m.show_id=mg.show_id JOIN genres g ON g.genre_id=mg.genre_id "
                        "WHERE g.genre <> 'Unknown' GROUP BY g.genre ORDER BY n DESC")
        self.assertEqual(result["rows"], expected[:10])
        result = assistant.answer("Show titles by release year")
        self.assertEqual(result["rows"], rows("SELECT release_year,COUNT(DISTINCT show_id) FROM movies "
                                              "GROUP BY release_year ORDER BY release_year"))

    def test_ambiguous_reference(self):
        ids = list(assistant.CATALOG.ids)[:2]
        result = assistant.answer("What's its rating?", [{"ids": ids, "plan": {}}])
        self.assertFalse(result["sql"])
        self.assertIn("Which title", result["answer"])

    @patch("assistant.plan_question")
    @patch("semantic.simple_plan", return_value=None)
    def test_model_plan_is_grounded(self, simple, model):
        model.return_value = {"fields": ["title", "score", "genre", "country", "average_score"],
                              "filters": [], "order_by": "average_score", "direction": "desc",
                              "limit": 100, "clarification": ""}
        result = assistant.answer("What is the average score of Japanese movies?")
        self.assertEqual(result["columns"], ["average_score"])
        self.assertEqual(result["parameters"], ["Japan"])
        expected = rows("SELECT ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) "
                        "FROM movies m JOIN movie_countries mc ON m.show_id=mc.show_id "
                        "JOIN countries c ON c.country_id=mc.country_id WHERE c.country_name='Japan'")
        self.assertEqual(result["rows"], expected)

    @patch("assistant.plan_question")
    @patch("semantic.simple_plan", return_value=None)
    def test_model_retry_rejects_unknown_fields(self, simple, model):
        model.side_effect = [
            {"fields": ["invented"], "filters": [], "order_by": "", "direction": "desc", "limit": 1},
            {"fields": ["total_titles"], "filters": [], "order_by": "", "direction": "desc", "limit": 1}]
        result = assistant.answer("List unusual results")
        self.assertEqual(model.call_count, 2)
        self.assertEqual(result["rows"], rows("SELECT COUNT(*) FROM movies"))


if __name__ == "__main__":
    unittest.main()
