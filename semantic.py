"""Conservative fast planning for clear aggregate requests."""

import re

from intent_model import IntentModel, abstract, entity_text

MODEL = IntentModel.load()
ALLOWED = set("""
what is the a an of for in from by per are there do we have has did get got
how many number total count give me show tell calculate find all our database
dataset data movies movie titles title films film released release came come out
year years during since after before at least most votes vote count score scores
was were is are
rating ratings rated average mean user popularity popularitys with have having
above below over under more than less to on average popular
""".split())


def simple_plan(question, retrieved, prediction):
    """Use the trained intent only when all scope words and constraints are understood."""
    intent = prediction["intent"]
    metrics = {"count": "total_titles", "avg_score": "average_score",
               "avg_votes": "average_votes", "avg_popularity": "average_popularity"}
    if intent not in metrics or prediction["margin"] < 0.02 or retrieved["titles"]:
        return None
    if re.search(r"\d[.,]\d", question):
        return None
    text = entity_text(question, retrieved)
    if not re.search(r"\b(movies|titles|films|movie|film)\b", text):
        return None
    if re.search(r"\b(by|per|each|compare|versus|vs|rank|top|highest|lowest|not|except|between|or)\b", text):
        return None
    checks = {
        "count": r"\b(how many|count|number of|total (?:movies|titles|films))\b",
        "avg_score": r"\b(average|mean|avg)\b.*\b(score|scores|rating|ratings)\b|\b(score|rating)\b.*\b(average|mean)\b",
        "avg_votes": r"\b(average|mean|avg)\b.*\b(votes|vote count)\b|\b(votes|vote count)\b.*\b(average|mean)\b",
        "avg_popularity": r"\b(average|mean|avg)\b.*\bpopularity\b|\bpopularity\b.*\b(average|mean)\b",
    }
    if not re.search(checks[intent], text):
        return None
    if intent == "count" and re.search(r"\b(?:how many|number of|count(?: of)?)\s+(?:the\s+)?(?:votes|scores|popularity)\b", text):
        return None
    filters = []
    for item in retrieved["categories"]:
        if sum(c["field"] == item["field"] for c in retrieved["categories"]) > 1:
            return None
        filters.append({"field": item["field"], "op": "eq", "value": item["value"]})
    text = re.sub(r"\b(?:genreentity|countryentity)\b", " ", text)

    def year(match):
        relation, value = match.groups()
        filters.append({"field": "release_year", "op": {"in": "eq", "during": "eq",
                        "after": "gt", "before": "lt", "since": "gte"}[relation], "value": value})
        return " "

    text = re.sub(r"\b(in|during|after|before|since)\s+((?:19|20)\d{2})\b", year, text)
    operators = {"at least": "gte", "at most": "lte", "more than": "gt", "less than": "lt",
                 "above": "gt", "below": "lt", "over": "gt", "under": "lt"}

    def add_threshold(relation, value, field):
        filters.append({"field": field, "op": operators[relation], "value": value})
        return " "

    op = r"at least|at most|more than|less than|above|below|over|under"
    def threshold(match):
        return add_threshold(*match.groups())

    text = re.sub(r"\b(" + op + r")\s+(\d+)\s+(votes|score|popularity)\b", threshold, text)

    def reverse_threshold(match):
        field, relation, value = match.groups()
        return add_threshold(relation, value, field)

    text = re.sub(r"\b(votes|score|popularity)\s+(" + op + r")\s+(\d+)\b", reverse_threshold, text)
    if any(word not in ALLOWED for word in text.split()):
        return None
    if intent == "count" and re.search(r"\b(votes|score|scores|rating|ratings|rated|popularity|popular)\b", text):
        return None
    # Words left after removing constraints must not imply an unparsed filter.
    if re.search(r"\b(after|before|since|during|above|below|over|under|least|most|than)\b", text):
        return None
    return {"fields": [metrics[intent]], "filters": filters, "order_by": "",
            "direction": "desc", "limit": 1, "clarification": ""}


def classify(question, retrieved):
    return MODEL.predict(abstract(question, retrieved))


def group_plan(question, retrieved, prediction):
    """Plan clear, unfiltered breakdowns and category rankings."""
    intent = prediction["intent"]
    if intent not in ("group_count", "group_score") or prediction["margin"] < 0.05:
        return None
    if retrieved["titles"] or retrieved["categories"]:
        return None
    text = entity_text(question, retrieved)
    words = set(text.split())
    dimensions = []
    if words & {"genre", "genres"}:
        dimensions.append("genre")
    if words & {"country", "countries"}:
        dimensions.append("country")
    if "year" in words or "years" in words:
        dimensions.append("release_year")
    if len(dimensions) != 1 or not words & {"by", "per", "each", "which", "every", "group", "top"}:
        return None
    allowed = ALLOWED | set("which genre genres country countries by per each every group breakdown break down "
                            "highest lowest most least top rank ranked list totals counts for has have number "
                            "average mean scores ratings score rating the".split())
    limit = 100
    number = re.search(r"\btop\s+(\d{1,3})\b", text)
    if number:
        limit = min(100, max(1, int(number.group(1))))
        text = text[:number.start()] + text[number.end():]
    if any(word not in allowed for word in text.split()):
        return None
    if intent == "group_score" and not re.search(r"\b(average|mean|avg)\b.*\b(score|scores|rating|ratings)\b", text):
        return None
    if intent == "group_count" and not words & {"count", "counts", "number", "total", "totals", "many"}:
        return None
    ranked = bool(words & {"highest", "lowest", "most", "least", "top", "rank", "ranked"})
    if ranked and not number:
        limit = 100 if words & {"rank", "ranked"} else (1 if "which" in words else 10)
    dimension = dimensions[0]
    metric = "total_titles" if intent == "group_count" else "average_score"
    filters = ([{"field": dimension, "op": "ne", "value": "Unknown"}]
               if dimension in ("genre", "country") else [])
    return {"fields": [dimension, metric], "filters": filters,
            "order_by": metric if ranked else dimension,
            "direction": "asc" if not ranked or words & {"lowest", "least"} else "desc",
            "limit": limit, "clarification": ""}
