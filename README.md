# Netflix Data Chat

A small, local chat assistant for the Data Wrangling project. Ask questions in
plain English and get answers from the Netflix SQLite database.

## What runs

- **Python** serves a simple browser chat interface.
- **Ollama** runs `qwen2.5:3b` locally and plans questions using the database schema.
- **A trained intent classifier** recognizes common question types and handles
  clear counts and averages locally.
- **SQLite** stores the five project tables. Queries are read-only.
- Clear title lookups, references and some rankings use a faster local query planner.

The assistant retrieves matching movie titles and category names from SQLite.
It includes up to four recent turns and their movie identities when planning
follow-up questions. A checked planner turns the selected fields and filters
into parameterized SQL. Results are calculated from the database, and the SQL
and parameters can be inspected in the chat. The separate intent classifier
is trained on generated questions using database titles, genres and countries.
It predicts intent, never answer values. Ollama's model weights remain unchanged
and it uses retrieved context at question time. All processing stays local.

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

Country means country of origin, not streaming availability. Score means the
user vote average out of 10, and average scores exclude titles with no votes.
A title can belong to multiple genres and countries, so category counts can
overlap. Highest scores can include titles with very few votes. Ask for a
minimum vote count when comparing well-voted titles.

## Files

- `app.py` starts the local web server.
- `assistant.py` builds context, calls Ollama and handles follow-ups.
- `retrieval.py` matches titles and categories against the local database.
- `planning.py` compiles approved fields and filters into SQL.
- `intent_model.py` loads the trained classifier and extracts text features.
- `semantic.py` checks whether a clear aggregate request can use the classifier.
- `train_intent.py` reproduces training and writes `data/intent_model.json`.
- `database.py` opens the database read-only and limits queries.
- `static/` contains the chat interface.
- `data/` contains the saved SQLite database and original SQL schema.
- `tests/` contains tests that do not require Ollama.

The database comes from the
[DataWranglingFinal project](https://github.com/AhmadEhab141/DataWranglingFinal).
The chat runs on the local computer and connects to Ollama at
`127.0.0.1:11434`. The model can still misunderstand a question.
Check the displayed SQL or rephrase the question when an answer looks wrong.

## Tests

```text
python -m unittest discover -s tests -v
```

With Ollama running, use `python tests/live_check.py` to check the installed
model against several database queries and follow-ups.

Run `python train_intent.py` to retrain the lightweight classifier. Run
`python tests/benchmark.py --output tests/current_results.json` with Ollama
running to check answers and conversations against independent SQL queries.
The benchmark covers a limited set of questions and does not guarantee accuracy
on unseen questions.

For the expanded checks, run
`python tests/benchmark.py --challenge --holdout --output tests/holdout_results.json`.
The offline `python tests/generated_check.py` checks 300 generated filter
combinations with Ollama disabled. It reports correct, wrong and deferred
questions separately. These combinations share a small set of language
patterns, so they do not measure accuracy on arbitrary questions.

Median calculations use a read-only SQLite aggregate registered by the app.
The same SQL requires a median function if run in another SQLite tool.
