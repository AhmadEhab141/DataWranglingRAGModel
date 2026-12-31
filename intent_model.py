"""Small locally trained intent classifier used alongside the Ollama planner."""

from collections import Counter
import json
import math
from pathlib import Path
import re

from retrieval import normalize

MODEL_FILE = Path(__file__).resolve().parent / "data" / "intent_model.json"


def entity_text(question, retrieved):
    text = " " + normalize(question) + " "
    replacements = []
    for movie in retrieved["titles"]:
        replacements.append((normalize(movie["title"]), "movieentity"))
    for item in retrieved["categories"]:
        replacements.append((normalize(item["value"]), item["field"] + "entity"))
        if item.get("mention"):
            replacements.append((normalize(item["mention"]), item["field"] + "entity"))
    for value, token in sorted(replacements, key=lambda pair: -len(pair[0])):
        if value:
            text = text.replace(" " + value + " ", " " + token + " ")
    return " ".join(text.split())


def abstract(question, retrieved):
    text = entity_text(question, retrieved)
    text = re.sub(r"\b(?:19|20)\d{2}\b", "yearvalue", text)
    text = re.sub(r"\b\d+\b", "numbervalue", text)
    return " ".join(text.split())


def features(text):
    words = text.split()
    result = Counter("w:" + word for word in words)
    result.update("b:" + a + "_" + b for a, b in zip(words, words[1:]))
    for i, word in enumerate(words[:4]):
        result["position:" + str(i) + ":" + word] = 2
    if words:
        result["start:" + "_".join(words[:3])] = 2
    for word in words:
        padded = "^" + word + "$"
        for size in (3, 4):
            for i in range(len(padded) - size + 1):
                result["c:" + padded[i:i + size]] = 0.25
    norm = math.sqrt(sum(v * v for v in result.values())) or 1
    return {k: v / norm for k, v in result.items()}


class IntentModel:
    def __init__(self, weights=None):
        self.weights = weights or {}

    @classmethod
    def load(cls):
        if not MODEL_FILE.exists():
            return cls()
        return cls(json.loads(MODEL_FILE.read_text(encoding="utf-8"))["weights"])

    def predict(self, text):
        if not self.weights:
            return {"intent": "unknown", "margin": 0}
        x = features(text)
        scores = sorted(((sum(w.get(k, 0) * v for k, v in x.items()), label)
                         for label, w in self.weights.items()), reverse=True)
        return {"intent": scores[0][1], "margin": round(scores[0][0] - scores[1][0], 4)}
