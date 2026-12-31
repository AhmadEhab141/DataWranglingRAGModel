"""Conservative fast planning for clear aggregate requests."""

import re

from intent_model import IntentModel, abstract, entity_text
from retrieval import normalize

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
    if retrieved["titles"]:
        return None
    text = entity_text(question, retrieved)
    filters = []
    original = normalize(question)
    for item in retrieved["categories"]:
        if sum(c["field"] == item["field"] for c in retrieved["categories"]) > 1:
            return None
        mention = normalize(item.get("mention", item["value"]))
        prefix = original.split(mention, 1)[0].strip()
        excluded = re.search(r"\b(?:excluding|except|without|not from|not in)(?: the)?$", prefix)
        filters.append({"field": item["field"], "op": "ne" if excluded else "eq", "value": item["value"]})
        if excluded:
            text = re.sub(r"\b(?:excluding|except|without|not from|not in)(?: the)?\s+" + item["field"] + "entity\\b", " ", text)
        text = re.sub(r"\b" + item["field"] + r"entity\b", " ", text)
    def year(m):
        filters.append({"field": "release_year", "op": {"in": "eq", "during": "eq", "after": "gt",
                        "before": "lt", "since": "gte"}[m[1]], "value": m[2]})
        return " "
    text = re.sub(r"\b(in|during|after|before|since)\s+((?:19|20)\d{2})\b", year, text)
    words = set(text.split())
    # Explicit grouping language can resolve a low-confidence classifier prediction.
    score_request = bool(re.search(r"\b(average|mean|avg)\b.*\b(score|scores|rating|ratings)\b", text))
    count_request = bool(re.search(r"\b(?:most|fewest|least)\s+(?:movies|titles|films)\b|"
                                   r"\b(?:most common|most frequent|top)\s+(?:genres|countries)\b|"
                                   r"\b(?:movies|titles|films)\s+by\s+(?:release\s+)?year\b|"
                                   r"\b(?:number|count|counts|totals?|many)\b", text))
    if score_request:
        intent = "group_score"
    elif count_request:
        intent = "group_count"
    elif prediction["intent"] in ("group_count", "group_score") and prediction["margin"] >= 0.05:
        intent = prediction["intent"]
    else:
        return None
    dimensions = []
    if words & {"genre", "genres"}:
        dimensions.append("genre")
    if words & {"country", "countries"}:
        dimensions.append("country")
    if "year" in words or "years" in words:
        dimensions.append("release_year")
    if len(dimensions) != 1 or not words & {"by", "per", "each", "which", "every", "group", "top", "most"}:
        return None
    allowed = ALLOWED | set("which genre genres country countries by per each every group breakdown break down "
                            "highest lowest most least top rank ranked list totals counts for has have number "
                            "average mean scores ratings score rating the common frequent".split())
    limit = 100
    number = re.search(r"\b(?:top|which)\s+(\d{1,3})\b", text)
    if number:
        limit = min(100, max(1, int(number.group(1))))
        text = text[:number.start()] + text[number.end():]
    if any(word not in allowed for word in text.split()):
        return None
    if intent == "group_score" and not re.search(r"\b(average|mean|avg)\b.*\b(score|scores|rating|ratings)\b", text):
        return None
    if intent == "group_count" and not words & {"count", "counts", "number", "total", "totals", "many"}:
        if not count_request:
            return None
    if intent == "group_count" and words & {"votes", "vote", "score", "scores", "rating", "ratings", "popularity"}:
        return None
    ranked = bool(words & {"highest", "lowest", "most", "least", "top", "rank", "ranked"})
    if ranked and not number:
        limit = 100 if words & {"rank", "ranked"} else (1 if "which" in words else 10)
    dimension = dimensions[0]
    metric = "total_titles" if intent == "group_count" else "average_score"
    if dimension in ("genre", "country"):
        filters.append({"field": dimension, "op": "ne", "value": "Unknown"})
    return {"fields": [dimension, metric], "filters": filters,
            "order_by": metric if ranked else dimension,
            "direction": "asc" if not ranked or words & {"lowest", "least"} else "desc",
            "limit": limit, "clarification": ""}


def rank_plan(question, retrieved, prediction):
    """Compile clearly specified movie rankings with grounded filters."""
    if retrieved["titles"]:
        return None
    raw = re.sub(r"(?<=\d),(?=\d{3}\b)", "", question.lower())
    raw = re.sub(r"(?<=\d)\.(?=\d)", "decimalpoint", raw)
    text = entity_text(raw, retrieved)
    if not re.search(r"\b(movies|titles|films|movie|film)\b", text):
        return None
    if re.search(r"\b(compare|versus|vs|or|per|each|group|average|mean|avg|many|by genre|by country|by year)\b|^count\b", text):
        return None
    metric_patterns = {
        "score": r"\b(?:highest|lowest|best|worst)\s+(?:rated|scores?|ratings?)\b|\bby (?:score|rating)\b",
        "votes": r"\b(?:most|highest|fewest|lowest)\s+(?:votes|vote counts?)\b|\bby (?:votes|vote count)\b",
        "popularity": r"\b(?:most|least) popular\b|\b(?:highest|lowest) popularity\b|\bby popularity\b",
        "release_year": r"\b(?:newest|latest|oldest|earliest)\b|\bmost recently released\b|\b(?:sort(?:ed)?|order(?:ed)?) by release year\b",
    }
    matches = [field for field, pattern in metric_patterns.items() if re.search(pattern, text)]
    if len(matches) != 1:
        return None
    metric = matches[0]
    direction = "asc" if re.search(r"\b(lowest|worst|fewest|oldest|earliest)\b|\bleast popular\b", text) else "desc"
    filters = []
    original_text = normalize(raw)
    for item in retrieved["categories"]:
        mention = normalize(item.get("mention", item["value"]))
        prefix = original_text.split(mention, 1)[0].strip()
        excluded = re.search(r"\b(?:except|excluding|without|not|not from|not in)(?: the)?$", prefix)
        filters.append({"field": item["field"], "op": "ne" if excluded else "eq", "value": item["value"]})
        text = text.replace(item["field"] + "entity", " ")
    number = re.search(r"\b(?:top|bottom|show|list|which)\s+(?:the\s+)?(\d{1,3})\b", text)
    singular = bool(re.search(r"\b(?:which|what) (?:movie|title|film)\b", text) or
                    (re.search(r"\b(movie|title|film)\b", text) and not re.search(r"\b(movies|titles|films)\b", text)))
    limit = min(100, max(1, int(number.group(1)))) if number else (1 if singular else 10)
    if number:
        text = text[:number.start()] + " " + text[number.end():]
    operators = {"at least": "gte", "at most": "lte", "more than": "gt", "less than": "lt", "fewer than": "lt",
                 "above": "gt", "below": "lt", "over": "gt", "under": "lt"}
    op = r"at least|at most|more than|less than|fewer than|above|below|over|under"
    def threshold(field, relation, value):
        filters.append({"field": field, "op": operators[relation], "value": value.replace("decimalpoint", ".")})
        return " "
    text = re.sub(r"\b(" + op + r")\s+(\d+(?:decimalpoint\d+)?)\s+(votes|score|popularity)\b",
                  lambda m: threshold(m[3], m[1], m[2]), text)
    text = re.sub(r"\b(votes|score|rating|popularity)\s+(?:of\s+)?(" + op + r")\s+(\d+(?:decimalpoint\d+)?)\b",
                  lambda m: threshold("score" if m[1] == "rating" else m[1], m[2], m[3]), text)
    def year(m):
        filters.append({"field": "release_year", "op": {"in": "eq", "during": "eq", "after": "gt",
                        "before": "lt", "since": "gte"}[m[1]], "value": m[2]})
        return " "
    text = re.sub(r"\b(in|during|after|before|since)\s+((?:19|20)\d{2})\b", year, text)
    allowed = ALLOWED | set("show list which top bottom highest lowest best worst rated popular among "
                            "newest latest oldest earliest recently sort sorted order ordered "
                            "popularity votes score scores rating ratings by rank ranked order "
                            "and excluding except without not the from with at least most".split())
    if any(word not in allowed for word in text.split()):
        return None
    if re.search(r"\b(after|before|since|during|above|below|over|under|than|least|except|excluding|without|not)\b", text):
        # Category exclusions are already captured above.
        if re.search(r"\b(after|before|since|during|above|below|over|under|than|least)\b", text):
            return None
        if not any(f["op"] == "ne" for f in filters):
            return None
    fields = ["title", metric]
    for field, pattern in (("votes", r"\bvotes\b"), ("release_year", r"\brelease year\b")):
        if field != metric and re.search(pattern, question, re.I):
            fields.append(field)
    return {"fields": fields, "filters": filters, "order_by": metric, "direction": direction,
            "limit": limit, "clarification": ""}


def aggregate_plan(question, retrieved, prediction):
    """Parse explicit aggregates and conjunctions, falling back for unknown language."""
    if retrieved["titles"]:
        return None
    raw = re.sub(r"(?<=\d),(?=\d{3}\b)", "", question.lower())
    raw = re.sub(r"(?<=\d)\.(?=\d)", "decimalpoint", raw)
    text = normalize(raw)
    if not re.search(r"\b(movies|titles|films|movie|film)\b", text) and not (
        re.search(r"\bcompare\b", text) and len(retrieved["categories"]) >= 2
    ) and not any(c["field"] == "genre" for c in retrieved["categories"]):
        return None
    if re.search(r"\b(by|per|each|which|rank|top|highest|lowest|versus|vs)\b", text):
        return None
    filters, markers = [], []
    for i, item in enumerate(retrieved["categories"]):
        mention = normalize(item.get("mention", item["value"]))
        marker = f"categorymarker{i}"
        text, count = re.subn(r"\b" + re.escape(mention) + r"\b", marker, text)
        if not count:
            return None
        markers.append((marker, item))
    comparing = bool(re.search(r"\bcompare\b", text))
    if comparing and (len(markers) < 2 or len({i["field"] for _, i in markers}) != 1):
        return None
    any_markers = set()
    marker_items = dict(markers)
    for match in re.finditer(r"\bcategorymarker\d+(?:\s+or\s+categorymarker\d+)+\b", text):
        group = re.findall(r"categorymarker\d+", match.group())
        if len({marker_items[m]["field"] for m in group}) != 1:
            return None
        any_markers.update(group)
        text = text.replace(match.group(), " and ".join(group), 1)
    if re.search(r"\bor\b", text) or (comparing and any_markers):
        return None
    if not comparing and not re.search(r"\bboth\b", text):
        for field in ("genre", "country"):
            members = [m for m, i in markers if i["field"] == field]
            if len(members) > 1 and not all(m in any_markers for m in members):
                return None
    for marker, item in markers:
        negative = r"(?:not (?:in|from|of)|not|excluding|except|without|other than|apart from)(?: the)?\s+"
        pattern = r"\b" + negative + marker + r"\b"
        excluded = bool(re.search(pattern, text))
        if excluded and marker in any_markers:
            return None
        text = re.sub(pattern, " ", text)
        text = re.sub(r"\b" + marker + r"\b", " ", text)
        filters.append({"field": item["field"], "op": "ne" if excluded else ("any" if marker in any_markers else "eq"),
                        "value": item["value"]})

    def years(m):
        filters.extend([{"field": "release_year", "op": "gte", "value": m[1]},
                        {"field": "release_year", "op": "lte", "value": m[2]}])
        return " "
    text = re.sub(r"\b(?:between|from)\s+((?:19|20)\d{2})\s+(?:and|to|through)\s+((?:19|20)\d{2})\b", years, text)

    def year(m):
        filters.append({"field": "release_year", "op": {"in": "eq", "during": "eq", "after": "gt",
                        "before": "lt", "since": "gte"}[m[1]], "value": m[2]})
        return " "
    text = re.sub(r"\b(in|during|after|before|since)\s+((?:19|20)\d{2})\b", year, text)
    text = re.sub(r"\b(?:no votes|without votes|unrated)\b",
                  lambda m: (filters.append({"field": "votes", "op": "eq", "value": "0"}) or " "), text)
    operators = {"at least": "gte", "at most": "lte", "more than": "gt", "less than": "lt", "fewer than": "lt",
                 "above": "gt", "below": "lt", "over": "gt", "under": "lt"}
    op = r"at least|at most|more than|less than|fewer than|above|below|over|under"
    number = r"\d+(?:decimalpoint\d+)?"
    def threshold(field, relation, value):
        filters.append({"field": field, "op": operators[relation], "value": value.replace("decimalpoint", ".")})
        return " "
    text = re.sub(r"\b(" + op + r")\s+(" + number + r")\s+(votes|score|popularity)\b",
                  lambda m: threshold(m[3], m[1], m[2]), text)
    text = re.sub(r"\b(votes|score|rating|popularity)\s+(?:of\s+)?(" + op + r")\s+(" + number + r")\b",
                  lambda m: threshold("score" if m[1] == "rating" else m[1], m[2], m[3]), text)
    if re.search(r"\band\s+(?:the\s+)?(?:(?:average|mean|median|total)\s+)?"
                 r"(?:scores?|ratings?|votes|popularity|number of votes)\b", text):
        return None
    average = bool(re.search(r"\b(average|mean|avg)\b", text))
    median = bool(re.search(r"\bmedian\b", text))
    if median and average:
        return None
    if median and re.search(r"\b(score|scores|rating|ratings)\b", text):
        metric = "median_score"
    elif median and re.search(r"\b(votes|vote count)\b", text):
        metric = "median_votes"
    elif median and "popularity" in text.split():
        metric = "median_popularity"
    elif re.search(r"\b(total (?:number of )?votes|sum of (?:the )?votes|how many votes|number of votes)\b", text):
        metric = "total_votes"
    elif average and re.search(r"\b(score|scores|rating|ratings)\b", text):
        metric = "average_score"
    elif average and re.search(r"\b(votes|vote count)\b", text):
        metric = "average_votes"
    elif average and "popularity" in text.split():
        metric = "average_popularity"
    elif not average and re.search(r"\b(how many|count|number of|total (?:movies|titles|films))\b", text):
        if re.search(r"\b(?:how many|number of|count)\s+(?:the\s+)?(?:votes|scores|popularity)\b", text):
            return None
        metric = "total_titles"
    else:
        return None
    allowed = ALLOWED | set("compare both and either genres genre countries country origin produced originating "
                            "avg counts totals released came out median sum".split())
    if any(word not in allowed for word in text.split()):
        return None
    if re.search(r"\b(after|before|since|during|above|below|over|under|than|least|most|not|except|excluding|without|between)\b", text):
        return None
    if metric == "total_titles" and re.search(r"\b(votes|score|rating|rated|popularity|popular)\b", text):
        return None
    dimensions = list(dict.fromkeys(item["field"] for _, item in markers)) if comparing else []
    return {"fields": dimensions + [metric], "filters": filters, "order_by": "",
            "direction": "desc", "limit": 100 if dimensions else 1, "clarification": ""}
