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
3. The text (title and body) is **almost the same**: only a few words are different, or only names, numbers and word endings.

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

An inquiry is a copy when one of these is true:

- it differs from the original by **4 words or fewer**;
- it differs by **2 words or fewer when we skip names, numbers and word endings**. The words that are left are called **plain words**.

Example of the first limit: inquiries 816 and 832 from the deputy with id 243 differ only in these words:

| in inquiry 816 | in inquiry 832 | what it is |
|---|---|---|
| Lelis | Somianka | name of the municipality |
| ostrołęckim | wyszkowskim | name of the county |
| kanalizacji sanitarnej | kanalizacyjnej | "sanitary sewer" / "sewer" |

That is 4 words, so 832 is a copy of 816.

Example of the second limit: inquiries 1322 and 1323 from the same deputy differ in these words:

| in inquiry 1322 | in inquiry 1323 | all words | plain words |
|---|---|---|---|
| drogi | dróg | 1 | 0 (only the ending is different: "road" / "roads") |
| miejscowości Stare Rzewuski | miejscowościach Wólka Łysowska i Zawady | 5 | 1 ("i", which means "and") |

That is 6 words, too many for the first limit. But only 1 of them is a plain word, so 1323 is a copy of 1322.

We find names, numbers and endings with simple rules, without a dictionary or a language model:

- a **name** is a word that starts with a capital letter;
- a **number** is a word with a digit in it, for example the road number "250118W";
- two words differ **only in the ending** when they are the same after we replace Polish letters (ó → o) and cut the ending. "Drogi" and "dróg" both become "drog".

### 4. Group copies around originals

We go through the inquiries in order of their numbers. We compare each one **only with the originals** found so far, not with other copies:

- if it is almost the same as one of the originals, it becomes a copy of that original;
- if not, it becomes a new original.

So the original is always the inquiry with the lowest number in its group. Comparing only with originals stops "chains". Without this rule, A would be similar to B, B to C, and C to D. In the end, one group would hold inquiries that have little in common with the first one.

## How we chose the limits

### 4 words

We looked at pairs from term 10:

| words that differ | what it usually is |
|---|---|
| 1–2 | only a name changed: a municipality, a ministry, a federation |
| 3–4 | a name changed and a small change in wording ("ile środków" → "jakie środki", "how much money" → "what money"); sometimes it is already a different topic |
| 5 or more | most often a different investment, written from the same template |

The range 3–4 is a grey area. If you want to be more strict, lower the limit to 2.

### 2 plain words

One name can have many words. When "Ministerstwo Aktywów Państwowych" changes to "Ministerstwo Rodziny, Pracy i Polityki Społecznej", the question is the same, but 5 words are different.

A higher limit of all words does not help, because it also lets in other topics. We compared the rules on term 10 in December 2026:

| rule | copies: written questions | copies: interpellations | copies about a different topic |
|---|---|---|---|
| 4 words | 664 | 2620 | 2.6% |
| 6 words | 795 | 2784 | 9.5% |
| 10 words | 979 | 2959 | 21.1% |
| **4 words or 2 plain words** | 747 | 2827 | 2.1% |
| 4 words or 3 plain words | 812 | 2868 | 2.9% |
| 4 words or 4 plain words | 883 | 2928 | 9.0% |

An inquiry with several authors counts once for each of them. The last column is an estimate: we compared the topics in the titles (a road, a school, a sewer) of the written questions of one deputy, the one with id 243.

3 plain words is a grey area, because a different topic can fit in it. When "infrastruktura drogowa" ("roads") changes to "infrastruktura edukacyjna" ("education"), the word can be in the text in two forms ("drogowej" and "drogową"). That is 2 plain words, and the name of the county is the third. If you want to find more copies, raise the limit to 3.

## Where the result is

The table `derived.inquiry_duplicates` (in dbt: the view `staging.stg_sejm__inquiry_duplicates`) has one row for each pair (inquiry, deputy). The most important columns:

| column | meaning |
|---|---|
| `kind` | `interpellation` or `written_question` |
| `num`, `deputy_id`, `receipt_date` | inquiry number, deputy, receipt date |
| `is_duplicate` | `true` when the inquiry is a copy |
| `original_num` | number of the original (for an original, its own number) |
| `edit_words` | how many words differ between the copy and the original, with names and numbers (empty for originals). If it is more than 4, the inquiry is a copy because of the limit of plain words |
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

You set the limits in the config of the `derived/inquiry_duplicates` asset in Dagster. You do not need to change the code:

- `max_edit_words` (default 4): how many words can be different in a copy;
- `max_plain_words` (default 2): how many words can be different when we skip names, numbers and word endings;
- `similarity_threshold` (default 0.8): the filter from step 2.

The asset runs separately for each term. Every run replaces the old results for that term.

## Limits of this method

- It looks at the **text, not the meaning**. Changing "drogowej" ("road") to "edukacyjnej" ("education") is one word, the same as changing the name of a municipality. So a few copies are really about a different topic.
- **A name can be the topic.** The same question about two different funds is a copy.
- **The rules for names and endings are simple.** Some names have no capital letter, for example counties ("siedleckim"), so they count as plain words and we can miss a copy. The first word of a sentence counts as a name. When more than the ending changes ("droga" → "drodze"), we see two different words.
- Inquiries rewritten in other words (the same topic, different sentences) are **not** marked as copies.
- Inquiries from different days are never copies of each other, even when they are identical.

Code: [`src/sejm/derived/inquiry_duplicates.py`](../src/sejm/derived/inquiry_duplicates.py) (logic) and [`orchestration/assets/sejm/derived/inquiry.py`](../orchestration/assets/sejm/derived/inquiry.py) (asset).
