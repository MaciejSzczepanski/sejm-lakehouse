# How we find duplicate interpellations and written questions

In this document, "inquiry" means an interpellation or a written question.

## Why we do this

Some deputies file inquiries in bulk. In one day, the Sejm can get tens or hundreds of inquiries with the same text. Only the name of a municipality, a ministry or a sports federation changes. Example:

> Zapytanie w sprawie przebudowy dróg na terenie gminy **Rząśnik**
> Zapytanie w sprawie przebudowy dróg na terenie gminy **Wilga**

("Question about rebuilding roads in the municipality of Rząśnik / Wilga")

If we counted all of them, such a deputy would look very active. So we mark each inquiry as an **original** or a **copy**, and we count only the originals.

## When an inquiry is a copy

An inquiry is a copy when all three things are true:

1. **The same deputy** filed it **on the same day** as another inquiry. We use the receipt date.
2. Both inquiries are **of the same kind**. We do not compare interpellations with written questions.
3. The text (title and body) is **almost the same**: only a few words are different.

Inquiries from different days or from different deputies are never copies of each other.

If several deputies signed an inquiry, we check it separately for each of them. It can be a copy for one deputy, who filed a similar inquiry alone on the same day, and an original for the other.

## How it works, step by step

### 1. Get the plain text

We get the body of the inquiry from the Sejm API as HTML. We remove the HTML tags and the header: the number, the recipient, the authors and the receipt date. The header is different in every inquiry, so it does not tell us if the text is the same. We keep the title and the body.

### 2. Quickly remove pairs that are clearly different

Comparing texts word by word is exact but slow. So first we take each pair of inquiries from one deputy and one day, and we compute a simple score: **cosine similarity**. It shows how much the words and word pairs in the two texts overlap, from 0 to 1. We drop pairs below **0.8**, because they are clearly different.

This score is not enough on its own. Inquiries with the same long introduction (for example, a paragraph about the Polski Ład programme) score above 0.9, even when one is about a road and the other is about a sports hall.

### 3. Compare word by word

For the pairs that are left, we check **how many words must change** to turn one text into the other. The same change in many places counts once. If "Lelis" changes to "Somianka" in five paragraphs, that is one change, not five.

An inquiry is a copy when it differs from the original by **4 words or fewer**.

Example: inquiries 816 and 832 from the deputy with id 243 differ only in these words:

| in inquiry 816 | in inquiry 832 | what it is |
|---|---|---|
| Lelis | Somianka | name of the municipality |
| ostrołęckim | wyszkowskim | name of the county |
| kanalizacji sanitarnej | kanalizacyjnej | "sanitary sewer" / "sewer" |

So 832 is a copy of 816.

### 4. Group copies around originals

We go through the inquiries in order of their numbers. We compare each one **only with the originals** found so far, not with other copies:

- if it is almost the same as one of the originals, it becomes a copy of that original;
- if not, it becomes a new original.

So the original is always the inquiry with the lowest number in its group. Comparing only with originals stops "chains". Without this rule, A would be similar to B, B to C, and C to D. In the end, one group would hold inquiries that have little in common with the first one.

## What the limit of 4 words means

We chose the limit by looking at pairs from term 10:

| words that differ | what it usually is |
|---|---|
| 1–2 | only a name changed: a municipality, a ministry, a federation |
| 3–4 | a name changed and a small change in wording ("ile środków" → "jakie środki", "how much money" → "what money"); sometimes it is already a different topic |
| 5 or more | most often a different investment, written from the same template |

The range 3–4 is a grey area. If you want to be more strict, lower the limit to 2.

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

## How to change the limits

You set both limits in the config of the `derived/inquiry_duplicates` asset in Dagster. You do not need to change the code:

- `max_edit_words` (default 4): how many words can be different in a copy;
- `similarity_threshold` (default 0.8): the filter from step 2.

The asset runs separately for each term. Every run replaces the old results for that term.

## Limits of this method

- It looks at the **text, not the meaning**. Changing "drogowej" ("road") to "edukacyjnej" ("education") is one word, the same as changing the name of a municipality. So with the limit of 4, a few copies are really about a different topic.
- Inquiries rewritten in other words (the same topic, different sentences) are **not** marked as copies.
- Inquiries from different days are never copies of each other, even when they are identical.

Code: [`src/sejm/derived/inquiry_duplicates.py`](../src/sejm/derived/inquiry_duplicates.py) (logic) and [`orchestration/assets/sejm/derived/inquiry.py`](../orchestration/assets/sejm/derived/inquiry.py) (asset).
