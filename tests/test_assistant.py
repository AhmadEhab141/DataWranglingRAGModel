import sys
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database


class DatabaseTests(unittest.TestCase):
    def test_counts_and_links(self):
        self.assertEqual(database.query("SELECT COUNT(*) AS n FROM movies")["rows"], [[16000]])
        self.assertEqual(database.query("SELECT COUNT(*) AS n FROM movie_genres")["rows"], [[37567]])
        self.assertEqual(database.query("SELECT COUNT(*) AS n FROM movie_countries")["rows"], [[22148]])

    def test_read_only(self):
        for sql in [
            "DELETE FROM movies", "WITH x AS (SELECT 1) DELETE FROM movies",
            "SELECT 1; DELETE FROM movies", "PRAGMA writable_schema=ON",
            "SELECT * FROM sqlite_master", "SELECT load_extension('x')",
            "ATTACH DATABASE 'other.db' AS other",
        ]:
            with self.subTest(sql=sql), self.assertRaises((ValueError, sqlite3.Error)):
                database.query(sql)
        self.assertEqual(database.query("SELECT COUNT(*) FROM movies")["rows"], [[16000]])

    def test_row_limit(self):
        result = database.query("SELECT title FROM movies")
        self.assertEqual(len(result["rows"]), 100)
        self.assertTrue(result["truncated"])


class AssistantTests(unittest.TestCase):
    def test_quick_queries(self):
        self.assertEqual(assistant.answer("How many titles are in the dataset?")["answer"], "total titles: 16000.")
        self.assertEqual(assistant.answer("Which genre has the highest average score?")["rows"][0][0], "Documentary")
        self.assertEqual(assistant.answer("What are the most common genres?")["rows"][0][0], "Drama")
        self.assertEqual(assistant.answer("How many titles were released in 2020?")["rows"], [[1000]])

    def test_category_and_followup(self):
        first = assistant.answer("What is the average score of Japanese movies?")
        self.assertEqual(first["rows"], [[6.84]])
        history = [{"question": "What is the average score of Japanese movies?",
                    "sql": first["sql"], "columns": first["columns"], "rows": first["rows"]}]
        second = assistant.answer("What about the United Kingdom?", history)
        self.assertEqual(second["rows"], [[6.35]])

    def test_reject_text_average(self):
        with self.assertRaises(ValueError):
            assistant.check_score_query("What is the average score?", "SELECT AVG(score_group) FROM movies")

    def test_comparison_and_ranking(self):
        comparison = assistant.answer("Compare average scores of Drama and Comedy")
        self.assertEqual([row[0] for row in comparison["rows"]], ["Drama", "Comedy"])
        ranking = assistant.answer("Which 5 movies released after 2020 have the highest scores with at least 1000 votes?")
        self.assertEqual(len(ranking["rows"]), 5)
        self.assertTrue(all(row[1] > 2020 and row[3] >= 1000 for row in ranking["rows"]))
        votes = assistant.answer("Show the 3 titles with the most votes")["rows"]
        self.assertEqual(len(votes), 3)
        self.assertGreaterEqual(votes[0][2], votes[1][2])

    @patch("assistant.local_request")
    def test_standalone_question_does_not_inherit_filters(self, request):
        request.return_value = {"message": {"content": '{"sql":"SELECT COUNT(*) AS n FROM movies","clarification":""}'}}
        assistant.generate_sql("Count all movies", [{"question": "After 2020?", "sql": "SELECT 1", "columns": [], "rows": []}])
        import json
        payload = json.loads(request.call_args.args[1]["messages"][1]["content"])
        self.assertEqual(payload["recent_turns"], [])

    def test_keyword_hints(self):
        self.assertIn("Science Fiction", assistant.matched_values("sci-fi movies", assistant.GENRES))
        self.assertIn("United States of America", assistant.matched_values("US movies", assistant.COUNTRIES))
        self.assertNotIn("United States of America", assistant.matched_values("tell us more", assistant.COUNTRIES))

    @patch("assistant.local_request")
    def test_model_and_followup_context(self, request):
        request.return_value = {"message": {"content": '{"sql":"SELECT COUNT(*) AS titles FROM movies WHERE release_year=2020","clarification":""}'}}
        history = [{"question": "How many titles?", "sql": "SELECT COUNT(*) FROM movies",
                    "columns": ["count"], "rows": [[16000]]}]
        result = assistant.answer("What about 2020?", history)
        self.assertEqual(result["rows"], [[1000]])
        self.assertIn("recent_turns", request.call_args.args[1]["messages"][1]["content"])

    @patch("assistant.local_request")
    def test_ambiguous_question(self, request):
        request.return_value = {"message": {"content": '{"sql":"","clarification":"Which year do you mean?"}'}}
        self.assertEqual(assistant.answer("Tell me about that")["answer"], "Which year do you mean?")


if __name__ == "__main__":
    unittest.main()
