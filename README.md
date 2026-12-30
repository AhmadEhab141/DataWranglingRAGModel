# Netflix Data Chat

A small, local chat assistant for the Data Wrangling project. Ask questions in
plain English and get answers from the Netflix SQLite database.

## What runs

- **Python** serves a simple browser chat interface.
- **Ollama** runs `qwen2.5:3b` locally and translates questions into SQL.
- **SQLite** stores the five project tables. Queries are read-only.
- Common questions use a checked SQL template for a faster response.

The assistant retrieves the table structure, relevant genre and country names,
and up to two recent turns to give the model context. It displays the actual
query results and lets you inspect the SQL. The app does not invent an answer
when a query fails. This is a lightweight schema-grounded text-to-SQL assistant;
it does not need a vector database or an embedding model.

## Start

1. Install Python 3.10 or newer and Ollama.
2. Start Ollama. If the model is not installed, run `ollama pull qwen2.5:3b`.
3. Open a terminal in this folder and run:

   ```text
   python app.py --open
   ```

4. If the browser does not open, visit `http://127.0.0.1:8000`.
   Press Ctrl+C in the terminal to stop the app.

No additional Python packages are required. To use another installed Ollama
model, set the `OLLAMA_MODEL` environment variable before starting the app.
Use `python app.py --port 8001` if port 8000 is busy.

## Try these questions

- How many titles are in the dataset?
- Which genre has the highest average score?
- How many movies were released in 2020?
- What is the average score of Japanese movies?
- What about the United Kingdom?

Country means country of origin. Average scores exclude titles with no votes
unless the question specifies otherwise. A title can belong to multiple genres
and countries, so category counts can overlap.

## Files

- `app.py` starts the local web server.
- `assistant.py` finds keywords, builds context and calls Ollama.
- `database.py` opens the database read-only and limits queries.
- `static/` contains the chat interface.
- `data/` contains the saved SQLite database and original SQL schema.
- `tests/` contains tests that do not require Ollama.

The database comes from the
[DataWranglingFinal project](https://github.com/AhmadEhab141/DataWranglingFinal).
The chat runs on the local computer and connects to Ollama at
`127.0.0.1:11434`. Model-generated SQL can still misunderstand a question.
Check the displayed SQL or rephrase the question when an answer looks wrong.

## Tests

```text
python -m unittest discover -s tests -v
```
