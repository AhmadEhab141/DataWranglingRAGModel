"""Regression checks for the trained classifier and multi-turn planning."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database
import semantic


def as_turn(question, result):
    return {"question": question, "answer": result["answer"],
            "plan": result.get("plan", {}), "ids": result.get("ids", [])}


class SemanticTests(unittest.TestCase):
    def test_trained_model_loaded(self):
        self.assertTrue(semantic.MODEL.weights)
        for question, intent in (("Count the Drama movies", "count"),
                                 ("What is the mean rating of Japanese movies?", "avg_score")):
            retrieved = assistant.CATALOG.retrieve(question)
            self.assertEqual(semantic.classify(question, retrieved)["intent"], intent)

    def test_numeric_filters(self):
        result = assistant.answer("How many movies have popularity above 100?")
        expected = database.query("SELECT COUNT(*) FROM movies WHERE popularity>100")["rows"]
        self.assertEqual(result["rows"], expected)

    def test_unparsed_constraints_are_not_fast_planned(self):
        question = "How many movies won awards?"
        retrieved = assistant.CATALOG.retrieve(question)
        self.assertIsNone(semantic.simple_plan(question, retrieved, {"intent": "count", "margin": 2}))
        question = "How many movies have votes?"
        retrieved = assistant.CATALOG.retrieve(question)
        self.assertIsNone(semantic.simple_plan(question, retrieved, {"intent": "count", "margin": 2}))

    def test_unknown_quoted_title_is_not_invented(self):
        result = assistant.answer('What is the score of "zzzznotamovie"?')
        self.assertFalse(result["sql"])
        self.assertIn("couldn't find", result["answer"])

    def test_excluded_category_uses_not_exists(self):
        question = "How many movies are not in Horror?"
        retrieved = assistant.CATALOG.retrieve(question)
        plan = assistant.constrain_plan(question, {"fields": ["total_titles"], "filters": [],
                                      "order_by": "", "direction": "desc", "limit": 1}, retrieved)
        sql, params = assistant.valid_plan(plan)
        self.assertIn("NOT EXISTS", sql)
        actual = database.query(sql, params)["rows"]
        expected = database.query("SELECT COUNT(*) FROM movies m WHERE NOT EXISTS "
                                  "(SELECT 1 FROM movie_genres l JOIN genres g ON g.genre_id=l.genre_id "
                                  "WHERE l.show_id=m.show_id AND g.genre=?)", ("Horror",))["rows"]
        self.assertEqual(actual, expected)

    def test_ambiguous_then_ordinal(self):
        q = "Show the 3 titles with the most votes"
        first = assistant.answer(q)
        history = [as_turn(q, first)]
        second = assistant.answer("What's its rating?", history)
        self.assertFalse(second["sql"])
        history.append(as_turn("What's its rating?", second))
        result = assistant.answer("Second one", history)
        expected = database.query("SELECT title,vote_average FROM movies WHERE show_id=?",
                                  (first["ids"][1],))["rows"]
        self.assertEqual(result["rows"], expected)

    def test_plural_count_and_scores(self):
        q = "Show the 3 titles with the most votes"
        first = assistant.answer(q)
        history = [as_turn(q, first)]
        self.assertEqual(assistant.answer("How many of them are there?", history)["rows"], [[len(first["ids"])]])
        result = assistant.answer("What are their ratings?", history)
        self.assertEqual({r[0] for r in result["rows"]}, {r[0] for r in first["rows"]})

    def test_followup_filter_added_to_global_average(self):
        q = "What is the average score of all movies?"
        first = assistant.answer(q)
        result = assistant.answer("What about France?", [as_turn(q, first)])
        expected = database.query("SELECT ROUND(AVG(CASE WHEN m.vote_count>0 THEN m.vote_average END),2) "
                                  "FROM movies m JOIN movie_countries l ON l.show_id=m.show_id "
                                  "JOIN countries c ON c.country_id=l.country_id WHERE c.country_name=?",
                                  ("France",))["rows"]
        self.assertEqual(result["rows"], expected)


if __name__ == "__main__":
    unittest.main()
