"""Compile a model-selected analytical plan into parameterized SQLite."""

FIELDS = {
    "title": "m.title", "release_year": "m.release_year",
    "score": "CASE WHEN m.vote_count > 0 THEN m.vote_average END", "votes": "m.vote_count",
    "popularity": "m.popularity", "score_group": "m.score_group",
    "genre": "g.genre", "country": "c.country_name",
}
METRICS = {
    "total_titles": "COUNT(DISTINCT m.show_id)",
    "average_score": "ROUND(AVG(CASE WHEN m.vote_count > 0 THEN m.vote_average END), 2)",
    "average_votes": "ROUND(AVG(m.vote_count), 2)",
    "average_popularity": "ROUND(AVG(m.popularity), 2)",
    "max_score": "MAX(CASE WHEN m.vote_count > 0 THEN m.vote_average END)",
    "min_score": "MIN(CASE WHEN m.vote_count > 0 THEN m.vote_average END)",
    "median_score": "ROUND(MEDIAN(CASE WHEN m.vote_count > 0 THEN m.vote_average END), 2)",
    "median_votes": "MEDIAN(m.vote_count)",
    "median_popularity": "ROUND(MEDIAN(m.popularity), 2)",
    "total_votes": "SUM(m.vote_count)",
}
FILTER_FIELDS = set(FIELDS) | {"show_id"}
OPS = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "any": "IN"}
NUMERIC = {"release_year", "score", "votes", "popularity"}
JOIN = {
    "genre": "JOIN movie_genres mg ON mg.show_id=m.show_id JOIN genres g ON g.genre_id=mg.genre_id",
    "country": "JOIN movie_countries mc ON mc.show_id=m.show_id JOIN countries c ON c.country_id=mc.country_id",
}
EXISTS = {
    "genre": "SELECT 1 FROM movie_genres x JOIN genres y ON y.genre_id=x.genre_id WHERE x.show_id=m.show_id AND y.genre",
    "country": "SELECT 1 FROM movie_countries x JOIN countries y ON y.country_id=x.country_id WHERE x.show_id=m.show_id AND y.country_name",
}


def compile_plan(plan):
    fields = plan.get("fields", [])
    if not fields or len(fields) > 10 or len(set(fields)) != len(fields):
        raise ValueError("Select one or more distinct fields.")
    if any(f not in FIELDS and f not in METRICS for f in fields):
        raise ValueError("Unknown output field.")
    grouped = any(f in METRICS for f in fields)
    dimensions = [f for f in fields if f in FIELDS]
    joins = " ".join(JOIN[f] for f in ("genre", "country") if f in dimensions)
    selections = [f"{(FIELDS | METRICS)[f]} AS {f}" for f in fields]
    # Keep a stable identity for title follow-ups without exposing it as an answer.
    if "title" in dimensions:
        selections.append("m.show_id AS _show_id")
    clauses, params = [], []
    filters = plan.get("filters", [])
    if len(filters) > 112:
        raise ValueError("Too many filters.")
    grouped_filters = {}
    any_filters = {}
    for item in filters:
        field, op, value = item["field"], item["op"], item["value"]
        if field not in FILTER_FIELDS or op not in OPS:
            raise ValueError("Unknown filter.")
        if field in NUMERIC:
            try:
                value = float(value) if field != "release_year" and field != "votes" else int(value)
            except (ValueError, TypeError):
                raise ValueError("A numeric filter needs a number.") from None
            if not (-1e12 < value < 1e12):
                raise ValueError("Numeric filter out of range.")
        elif not isinstance(value, str) or not value or len(value) > 300:
            raise ValueError("Invalid text filter.")
        operator = OPS[op]
        if op == "any":
            if field not in EXISTS:
                raise ValueError("Alternatives are supported for genre and country.")
            any_filters.setdefault(field, []).append(value)
            continue
        if (field in JOIN and field in dimensions or field == "show_id") and op == "eq":
            grouped_filters.setdefault(field, []).append(value)
            continue
        if field in EXISTS and field not in dimensions:
            if op == "ne":
                clauses.append(f"NOT EXISTS ({EXISTS[field]} = ?)")
            else:
                clauses.append(f"EXISTS ({EXISTS[field]} {operator} ?)")
        else:
            column = "m.show_id" if field == "show_id" else FIELDS[field]
            clauses.append(f"{column} {operator} ?")
        params.append(value)
    for field, values in grouped_filters.items():
        column = "m.show_id" if field == "show_id" else FIELDS[field]
        clauses.append(f"{column} IN ({', '.join('?' for _ in values)})")
        params.extend(values)
    for field, values in any_filters.items():
        placeholders = ", ".join("?" for _ in values)
        if field in dimensions:
            clauses.append(f"{FIELDS[field]} IN ({placeholders})")
        else:
            clauses.append(f"EXISTS ({EXISTS[field]} IN ({placeholders}))")
        params.extend(values)
    order = plan.get("order_by", "")
    direction = plan.get("direction", "desc")
    if order and order not in fields:
        raise ValueError("Order by a selected field.")
    if direction not in ("asc", "desc"):
        raise ValueError("Invalid sort direction.")
    if order == "score":
        clauses.append("m.vote_count > 0")
    sql = "SELECT " + ", ".join(selections) + " FROM movies m " + joins
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    if grouped and dimensions:
        groups = [FIELDS[f] for f in dimensions]
        if "title" in dimensions:
            groups.append("m.show_id")
        sql += " GROUP BY " + ", ".join(groups)
    if order:
        sort_expression = {
            "average_score": "AVG(CASE WHEN m.vote_count > 0 THEN m.vote_average END)",
            "average_votes": "AVG(m.vote_count)", "average_popularity": "AVG(m.popularity)",
            "median_score": "MEDIAN(CASE WHEN m.vote_count > 0 THEN m.vote_average END)",
            "median_popularity": "MEDIAN(m.popularity)",
        }.get(order, order)
        sql += f" ORDER BY {sort_expression} {direction.upper()}"
        if order == "score" and "title" in dimensions:
            sql += ", m.vote_count DESC, m.show_id"
        elif "title" in dimensions and not grouped:
            sql += ", m.show_id"
        elif grouped and dimensions:
            sql += ", " + ", ".join(dimensions)
    elif "title" in dimensions:
        ids = grouped_filters.get("show_id", [])
        if len(ids) > 1 and not grouped:
            sql += " ORDER BY CASE m.show_id " + " ".join(f"WHEN ? THEN {i}" for i in range(len(ids))) + " END"
            params.extend(ids)
        else:
            sql += " ORDER BY m.title, m.show_id"
    elif grouped and dimensions:
        sql += " ORDER BY " + ", ".join(dimensions)
    limit = plan.get("limit", 20)
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")
    sql += f" LIMIT {limit}"
    return sql, params
