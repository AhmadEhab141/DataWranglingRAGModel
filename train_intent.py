"""Train the lightweight intent classifier on generated, database-grounded questions.

Run: python train_intent.py
No external packages or network access are required.
"""

from collections import defaultdict
import json
import random

from intent_model import abstract, features, IntentModel, MODEL_FILE
from retrieval import CATALOG

# The final template in each family is held out during training.
TEMPLATES = {
    "count": [
        "How many {scope} are there", "Count the {scope}", "What is the total number of {scope}",
        "Give me the number of {scope}", "How many {scope} are in the database",
        "Tell me how many {scope} we have", "What is the count of {scope}"],
    "avg_score": [
        "What is the average score of {scope}", "Calculate the mean rating for {scope}",
        "Give me the average rating of {scope}", "What is the mean score for {scope}",
        "How high is the average score of {scope}", "Show the average user rating for {scope}",
        "What is the typical score of {scope} on average"],
    "avg_votes": [
        "What is the average number of votes for {scope}", "Calculate mean votes for {scope}",
        "Give the average vote count of {scope}", "Show average votes for {scope}",
        "What is the mean vote count for {scope}", "On average how many votes do {scope} get",
        "Tell me the mean number of votes for {scope}"],
    "avg_popularity": [
        "What is the average popularity of {scope}", "Calculate mean popularity for {scope}",
        "Give the average popularity of {scope}", "Show mean popularity for {scope}",
        "How popular are {scope} on average", "What is the mean popularity for {scope}",
        "Tell me the average popularity of {scope}"],
    "rank_score": [
        "Show the highest rated {scope}", "Which {scope} have the highest scores",
        "List the top {n} {scope} by rating", "Rank {scope} by score",
        "Show the {n} lowest rated {scope}", "Which are the best rated {scope}",
        "List {n} {scope} with the highest score"],
    "rank_votes": [
        "Show the {n} {scope} with the most votes", "Rank {scope} by vote count",
        "Which {scope} have the most votes", "List the top {n} {scope} by votes",
        "Find the most voted {scope}", "Show {scope} with the highest vote counts",
        "Which {scope} got the most votes"],
    "rank_popularity": [
        "Show the most popular {scope}", "Rank {scope} by popularity",
        "Which {scope} have the highest popularity", "List the top {n} {scope} by popularity",
        "Find the most popular {scope}", "Show {scope} with the highest popularity",
        "Which {scope} are the most popular"],
    "group_count": [
        "Show the number of titles by {dim}", "Count {scope} by {dim}",
        "How many {scope} per {dim}", "Break down title counts by {dim}",
        "Show {scope} counts by {dim}", "List title totals by {dim}",
        "Give title counts for each {dim}", "Group {scope} counts by {dim}",
        "Give the number of {scope} for each {dim}"],
    "group_score": [
        "Show average scores by {dim}", "Compare average ratings by {dim}",
        "What is the mean score for each {dim}", "Rank {dim} by average score",
        "Break down average ratings by {dim}", "Which {dim} has the highest average score",
        "Give average scores per {dim}", "Show the average rating for every {dim}",
        "Show the mean rating per {dim}"],
    "lookup_score": [
        "What is the score of {movie}", "What is the rating of {movie}",
        "Give me the user score for {movie}", "How is {movie} rated",
        "Tell me the rating for {movie}", "Show the score of {movie}",
        "What score did {movie} receive", "What is {movie} rated",
        "What rating did {movie} get"],
    "lookup_votes": [
        "How many votes does {movie} have", "What is the vote count of {movie}",
        "Give me the number of votes for {movie}", "Show votes for {movie}",
        "How many votes did {movie} get", "Tell me the vote count for {movie}",
        "What is the number of votes for {movie}"],
    "lookup_year": [
        "When was {movie} released", "What year did {movie} come out",
        "Give me the release year of {movie}", "What is the release year of {movie}",
        "Which year was {movie} released", "Show the year for {movie}",
        "Tell me when {movie} came out"],
    "lookup_genre": [
        "What genres does {movie} have", "What is the genre of {movie}",
        "Show genres for {movie}", "Which genres is {movie} in",
        "Give the genre of {movie}", "Tell me the genres of {movie}",
        "Which genre does {movie} belong to"],
    "lookup_country": [
        "What country is {movie} from", "What is the country of origin of {movie}",
        "Where does {movie} come from", "Show countries for {movie}",
        "Give me the origin country of {movie}", "Tell me the countries of {movie}",
        "Which country produced {movie}"],
    "unknown": [
        "Who directed {movie}", "What is the plot of {movie}",
        "Where can I stream {movie}", "What was the budget of {movie}",
        "What awards did {movie} win", "Who stars in {movie}",
        "What is the budget for {movie}", "Tell me the plot of {movie}",
        "What is the box office revenue of {movie}"],
}


def examples():
    rng = random.Random(42)
    movies = list(CATALOG.ids.values())
    genres = [x for x in CATALOG.genres if x != "Unknown"]
    countries = [x for x in CATALOG.countries if x != "Unknown"]
    train, heldout = [], []
    for label, templates in TEMPLATES.items():
        for index, template in enumerate(templates):
            for _ in range(16):
                movie = rng.choice(movies)
                genre, country = rng.choice(genres), rng.choice(countries)
                year = rng.randint(2010, 2025)
                scope = rng.choice(["movies", "titles", "films", genre + " movies",
                                    "movies from " + country, f"movies released in {year}",
                                    f"titles released after {year}", "movies with at least 1000 votes",
                                    "films with popularity above 100"])
                dim = rng.choice(["genre", "country", "release year"])
                question = template.format(scope=scope, movie=movie["title"], dim=dim, n=rng.randint(2, 20))
                retrieved = {"titles": [movie] if movie["title"] in question else [],
                             "categories": [{"field": "genre", "value": genre},
                                            {"field": "country", "value": country}]}
                row = (abstract(question, retrieved), label)
                (heldout if index == len(templates) - 1 else train).append(row)
    return train, heldout


def train_model(examples):
    labels = sorted(TEMPLATES)
    weights = {label: defaultdict(float) for label in labels}
    average = {label: defaultdict(float) for label in labels}
    rng = random.Random(17)
    encoded = [(features(text), label) for text, label in examples]
    for _ in range(15):
        rng.shuffle(encoded)
        for x, target in encoded:
            scores = {label: sum(weights[label].get(k, 0) * v for k, v in x.items()) for label in labels}
            rival = max((label for label in labels if label != target), key=scores.get)
            gap = scores[target] - scores[rival]
            if gap < 1:
                step = min(0.5, (1 - gap) / 2)
                for k, v in x.items():
                    weights[target][k] += step * v
                    weights[rival][k] -= step * v
        for label in labels:
            for k, v in weights[label].items():
                average[label][k] += v / 15
    return {label: {k: round(v, 5) for k, v in values.items()} for label, values in average.items()}


if __name__ == "__main__":
    training, heldout = examples()
    weights = train_model(training)
    model = IntentModel(weights)
    correct = sum(model.predict(text)["intent"] == label for text, label in heldout)
    MODEL_FILE.write_text(json.dumps({"version": 1, "weights": weights}, separators=(",", ":")), encoding="utf-8")
    print(f"Trained on {len(training)} examples. Held-out template accuracy {correct}/{len(heldout)}.")
    print(f"Saved {MODEL_FILE}")
