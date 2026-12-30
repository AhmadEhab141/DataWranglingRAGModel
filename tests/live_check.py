"""Optional local Ollama smoke test. Run from the repository root."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant
import database

history = []
for question in [
    "How many titles were released in 2020?",
    "What about 2021?",
    "What is the average score of Japanese movies?",
    "What about the United Kingdom?",
    "Compare average scores of Drama and Comedy",
    "Which 5 movies released after 2020 have the highest scores with at least 1000 votes?",
    "Show the 3 titles with the most votes",
    "What is the average score of movies released in 2023?",
    "How many movies have popularity above 100?",
]:
    start = time.monotonic()
    result = assistant.answer(question, history)
    print(f"\n{question} ({time.monotonic() - start:.1f}s)")
    print(result["answer"])
    print(result["sql"])
    if question == "How many movies have popularity above 100?":
        expected = database.query("SELECT COUNT(*) FROM movies WHERE popularity > 100")["rows"][0][0]
        assert result["rows"] == [[expected]], "Model count did not match the database."
    if result.get("sql"):
        history.append({"question": question, "sql": result["sql"],
                        "columns": result["columns"], "rows": result["rows"][:5]})
