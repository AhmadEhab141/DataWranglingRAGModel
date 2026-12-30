PRAGMA foreign_keys = ON;

CREATE TABLE movies (
    show_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    release_year INTEGER NOT NULL,
    popularity REAL NOT NULL,
    vote_count INTEGER NOT NULL,
    vote_average REAL NOT NULL,
    popularity_norm REAL NOT NULL,
    vote_count_norm REAL NOT NULL,
    score_group TEXT NOT NULL
);

CREATE TABLE genres (
    genre_id INTEGER PRIMARY KEY,
    genre TEXT NOT NULL UNIQUE
);

CREATE TABLE countries (
    country_id INTEGER PRIMARY KEY,
    country_name TEXT NOT NULL UNIQUE
);

CREATE TABLE movie_genres (
    show_id TEXT NOT NULL,
    genre_id INTEGER NOT NULL,
    PRIMARY KEY (show_id, genre_id),
    FOREIGN KEY (show_id) REFERENCES movies(show_id),
    FOREIGN KEY (genre_id) REFERENCES genres(genre_id)
);

CREATE TABLE movie_countries (
    show_id TEXT NOT NULL,
    country_id INTEGER NOT NULL,
    PRIMARY KEY (show_id, country_id),
    FOREIGN KEY (show_id) REFERENCES movies(show_id),
    FOREIGN KEY (country_id) REFERENCES countries(country_id)
);

-- Query: genre_summary
SELECT g.genre, COUNT(*) AS movie_count, AVG(m.vote_average) AS avg_score
FROM movies AS m
JOIN movie_genres AS mg ON m.show_id = mg.show_id
JOIN genres AS g ON mg.genre_id = g.genre_id
WHERE m.vote_count > 0
GROUP BY g.genre
ORDER BY movie_count DESC;

-- Query: country_summary
SELECT c.country_name, COUNT(*) AS movie_count, AVG(m.vote_average) AS avg_score
FROM movies AS m
JOIN movie_countries AS mc ON m.show_id = mc.show_id
JOIN countries AS c ON mc.country_id = c.country_id
WHERE m.vote_count > 0
GROUP BY c.country_name
ORDER BY movie_count DESC;

-- Query: genre_year
SELECT m.release_year, g.genre, COUNT(*) AS movie_count
FROM movies AS m
JOIN movie_genres AS mg ON m.show_id = mg.show_id
JOIN genres AS g ON mg.genre_id = g.genre_id
GROUP BY m.release_year, g.genre
ORDER BY m.release_year, g.genre;

-- Query: top_movies
SELECT title, release_year, vote_average, vote_count
FROM movies
WHERE vote_count >= 1000
ORDER BY vote_average DESC
LIMIT 10;

-- Query: movie_count
SELECT COUNT(*) AS movie_count
FROM movies;

-- Query: genre_match_count
SELECT COUNT(*) AS matched_links
FROM movie_genres AS mg
JOIN movies AS m ON mg.show_id = m.show_id
JOIN genres AS g ON mg.genre_id = g.genre_id;

-- Query: country_match_count
SELECT COUNT(*) AS matched_links
FROM movie_countries AS mc
JOIN movies AS m ON mc.show_id = m.show_id
JOIN countries AS c ON mc.country_id = c.country_id;
