WITH date_seq AS (
    SELECT generate_series(
        DATE '2019-10-01',
        current_date,
        INTERVAL '1 day'
    )::DATE AS date
)

SELECT
    date,
    extract(YEAR FROM date) AS year,
    extract(MONTH FROM date) AS month,
    extract(DAY FROM date) AS day,
    extract(DOW FROM date) AS day_of_week,
    to_char(date, 'FMDay') AS day_name

FROM date_seq
