-- generate_series in FROM yields rows; in the SELECT list DuckDB would return one list.
WITH date_seq AS (
    SELECT CAST(d AS DATE) AS date
    FROM GENERATE_SERIES(DATE '2019-10-01', current_date, INTERVAL '1 day') AS g (d)
)

SELECT
    date,
    extract(YEAR FROM date) AS year,
    extract(MONTH FROM date) AS month,
    extract(DAY FROM date) AS day,
    extract(DOW FROM date) AS day_of_week,
    DAYNAME(date) AS day_name

FROM date_seq
