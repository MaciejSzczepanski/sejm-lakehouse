-- Deputies, one row per term and deputy (deputy_key): who they are and their attributes as they
-- stand now. A type 1 dimension: the latest snapshot of the API's deputy list
-- (stg_sejm__deputies) overwrites the attributes, while raw.deputies keeps every snapshot should
-- their history be needed. The club on the day of an event is not an attribute here - the facts
-- resolve it to a club_key (int_sejm__deputy_club_periods); current_club_id is the club now.
SELECT
    deputy_key,
    term,
    deputy_id,
    first_last_name AS deputy_name,
    last_first_name AS deputy_name_sortable,
    first_name,
    second_name,
    last_name,
    club_id AS current_club_id,
    is_active AS is_deputy_active,
    inactive_cause,
    waiver_desc AS mandate_end_description,
    district_number,
    district_name,
    voivodeship,
    number_of_votes,
    birth_date,
    birth_location,
    education_level,
    profession
FROM {{ ref('stg_sejm__deputies') }}
