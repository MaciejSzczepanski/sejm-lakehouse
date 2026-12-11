-- generate_series in FROM yields rows; in the SELECT list DuckDB would return one list.
WITH date_seq AS (
    SELECT CAST(d AS DATE) AS date
    FROM GENERATE_SERIES(DATE '2019-10-01', CURRENT_DATE, INTERVAL '1 day') AS g (d)
)

SELECT
    date,
    EXTRACT(YEAR FROM date) AS year,
    EXTRACT(MONTH FROM date) AS month,
    EXTRACT(DAY FROM date) AS day,
    EXTRACT(DOW FROM date) AS day_of_week,
    DAYNAME(date) AS day_name

FROM date_seq
