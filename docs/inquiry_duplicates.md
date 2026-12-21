# How we find duplicate interpellations and written questions

In this document, "inquiry" means an interpellation or a written question.

## Why we do this

Some deputies file inquiries in bulk. In one day, the Sejm can get tens or hundreds of inquiries with the same text. Only the name of a municipality, a ministry or a sports federation changes. Example:

> Zapytanie w sprawie przebudowy dróg na terenie gminy **Rząśnik**
> Zapytanie w sprawie przebudowy dróg na terenie gminy **Wilga**

("Question about rebuilding roads in the municipality of Rząśnik / Wilga")

The deputy could send one inquiry with a list of municipalities. If we counted every inquiry, such a deputy would look very active. So we mark each inquiry as an **original** or a **copy**, and we count only the originals.

## When an inquiry is a copy

An inquiry is a copy when all three things are true:

1. **The same deputy** filed it **on the same day** as another inquiry. We use the receipt date.
2. Both inquiries are **of the same kind**. We do not compare interpellations with written questions.
3. The text (title and body) is **almost the same**: at most **10% of the words** are different.

Inquiries from different days or from different deputies are never copies of each other.

If several deputies signed an inquiry, we check it separately for each of them. It can be a copy for one deputy, who filed a similar inquiry alone on the same day, and an original for the other.

## How it works, step by step

### 1. Get the plain text

We get the body of the inquiry from the Sejm API as HTML. We remove the HTML tags and the header: the number, the recipient, the authors and the receipt date. The header is different in every inquiry, so it does not tell us if the text is the same. We keep the title and the body.

### 2. Quickly remove pairs that are clearly different

Comparing texts word by word is exact but slow. So first we take each pair of inquiries from one deputy and one day, and we compute a simple score: **cosine similarity**. It shows how much the words and word pairs in the two texts overlap, from 0 to 1. We drop pairs below **0.75**, because they are clearly different. In term 10 we lose no copies this way: the lowest score of a pair within the 10% limit is 0.79.

This score is not enough on its own. Between 0.8 and 0.9 there are both copies and different inquiries. For example, when a long name changes in every paragraph, the score goes down, but it is still only one change.

### 3. Compare word by word

For the pairs that are left, we check **how many words must change** to turn one text into the other. The same change in many places counts once. If "Lelis" changes to "Somianka" in five paragraphs, that is one change, not five.

Then we divide this number by the number of words in the longer text. An inquiry is a copy when the result is **10% or less**.

Example: inquiries 1169 and 1322 from the deputy with id 243 differ only in these words:

| in inquiry 1169 | in inquiry 1322 | what it is | words |
|---|---|---|---|
| rozbudowy, Rozbudowa | przebudowy, Przebudowa | "extension" / "rebuilding", in two forms | 2 |
| gminnej nr 250118W Czerwińskie-Czarnotrzew | w miejscowości Stare Rzewuski | name of the road / the village | 5 |
| ostrołęckim | siedleckim | name of the county | 1 |
| Baranowo | Przesmyki | name of the municipality | 1 |

That is 9 words. The longer text has 321 words, so 2.8% of the words are different, and 1322 is a copy of 1169.

A copy can also be about a different investment. Inquiry 1169 is about a road, and inquiry 1328 is about a sewer in another municipality. The rest of the letter is the same: 17 of 321 words are different (5.3%), so 1328 is a copy of 1169 too.

### 4. Group copies around originals

We go through the inquiries in order of their numbers. We compare each one **only with the originals** found so far, not with other copies:

- if it is almost the same as one of the originals, it becomes a copy of that original;
- if not, it becomes a new original.

So the original is always the inquiry with the lowest number in its group. Comparing only with originals stops "chains". Without this rule, A would be similar to B, B to C, and C to D. In the end, one group would hold inquiries that have little in common with the first one.

## How we chose the limit

### Why a share of the text

At first, the limit was 4 words, the same for short and long texts. That is enough when only one name changes, but in a long letter small changes add up. On 2024-09-27 the deputy with id 243 filed 67 written questions about sewers, almost all from one template. Usually about 10 of 330 words were different from the closest earlier one: another municipality and county, "budowy" → "modernizacji" ("building" → "modernisation"), "w gminie" → "na terenie gminy" (two ways to say "in the municipality"). With the limit of 4 words, 59 of the 67 were originals. With the limit of 10%, 3 are.

### Why 10%

We compared the limits on term 10 in December 2026:

| limit | copies: written questions | copies: interpellations |
|---|---|---|
| 4 words | 664 | 2620 |
| 5% | 1145 | 2941 |
| 8% | 1307 | 3055 |
| **10%** | 1347 | 3122 |
| 13% | 1376 | 3167 |
| 20% | 1388 | 3280 |

An inquiry with several authors counts once for each of them.

Then we read the titles of the inquiries that each higher limit adds. We left out the deputy with id 243, who uses one letter for many topics:

| words that differ | inquiries added | clearly about something else |
|---|---|---|
| 8–10% | 39 | 2 |
| 10–13% | 34 | 3 |
| 13–20% | 55 | 18 |

Up to 10%, it is almost always the same letter about another place, institution or investment. Above 10%, we start to join short letters that share only the template. For example, inquiries 2172 and 2178 ask about two different election promises: "ograniczenia outsourcingu w instytucjach publicznych" ("less outsourcing in public institutions") and "obniżenia stawki podatku VAT" ("a lower VAT rate"). 10 of 98 words are different, which is 10.2%.

## Where the result is

The table `derived.inquiry_duplicates` (in dbt: the view `staging.stg_sejm__inquiry_duplicates`) has one row for each pair (inquiry, deputy). The most important columns:

| column | meaning |
|---|---|
| `kind` | `interpellation` or `written_question` |
| `num`, `deputy_id`, `receipt_date` | inquiry number, deputy, receipt date |
| `is_duplicate` | `true` when the inquiry is a copy |
| `original_num` | number of the original (for an original, its own number) |
| `edit_words` | how many words differ between the copy and the original (empty for originals) |
| `cluster_size` | how many inquiries are in the group: the original and its copies |
| `max_similarity` | the highest cosine similarity to another inquiry from the same deputy and day |
| `has_text` | `false` when the inquiry has no body yet; we do not compare such inquiries |

Number of all inquiries and unique inquiries for each deputy:

```sql
SELECT term, kind, deputy_id,
       count(*) AS all_count,
       count(*) FILTER (WHERE NOT is_duplicate) AS unique_count
FROM derived.inquiry_duplicates
GROUP BY 1, 2, 3;
```

## How to change the limit

You set the limit in the config of the `derived/inquiry_duplicates` asset in Dagster. You do not need to change the code:

- `max_edit_share` (default 0.1, which means 10%): what part of the words can be different in a copy;
- `similarity_threshold` (default 0.75): the filter from step 2. If you raise `max_edit_share`, lower the filter too. If not, it can remove some copies.

The asset runs separately for each term. Every run replaces the old results for that term.

## Limits of this method

- It looks at the **text, not the meaning**. The same letter about a road and about a sewer is a copy. This matters for the deputy with id 243: about half of the copies have a different topic than their original (an estimate from words in the titles, like "road", "school" or "sewer"). For the other deputies it is rare. They have about 3000 different inquiries that are copies. We read the 73 with the least similar titles and found 2 that clearly ask about something else.
- **In a short letter, a different question can fit in 10%.** Those 2 copies are like this. Inquiries 17904 and 17906 ask about two different election promises, but only 12 of 123 words are different (9.8%).
- Inquiries rewritten in other words (the same topic, different sentences) are **not** marked as copies.
- Inquiries from different days are never copies of each other, even when they are identical.

Code: [`src/sejm/derived/inquiry_duplicates.py`](../src/sejm/derived/inquiry_duplicates.py) (logic) and [`orchestration/assets/sejm/derived/inquiry.py`](../orchestration/assets/sejm/derived/inquiry.py) (asset).
