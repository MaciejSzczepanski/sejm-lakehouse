# Jak wyławiamy duplikaty interpelacji i zapytań

## Po co to jest

Część posłów składa interpelacje i zapytania pisemne hurtowo. Jednego dnia trafia do Sejmu kilkadziesiąt albo kilkaset pism o tej samej treści, w których zmienia się tylko nazwa gminy, ministerstwa albo związku sportowego. Przykład:

> Zapytanie w sprawie przebudowy dróg na terenie gminy **Rząśnik**
> Zapytanie w sprawie przebudowy dróg na terenie gminy **Wilga**

Gdyby liczyć wszystkie pisma, taki poseł wyglądałby na bardzo aktywnego. Dlatego każde pismo oznaczamy jako **oryginał** albo **kopię** i liczymy tylko oryginały.

## Kiedy pismo jest kopią

Pismo jest kopią, gdy spełnia trzy warunki naraz:

1. **Ten sam poseł** złożył je **tego samego dnia** co inne pismo (liczy się data wpływu).
2. Oba pisma są **tego samego rodzaju**. Interpelacji nie porównujemy z zapytaniami.
3. Tekst (tytuł i treść) jest **prawie identyczny**: różni się najwyżej o kilka słów.

Pisma złożone innego dnia albo przez innego posła nigdy nie są dla siebie kopiami.

Pismo podpisane przez kilku posłów rozpatrujemy osobno dla każdego z nich. Może się zdarzyć, że dla jednego posła jest kopią, bo tego samego dnia złożył podobne pismo sam, a dla współautora jest oryginałem.

## Jak to działa krok po kroku

### 1. Wyciągamy czysty tekst

Treść pisma pobieramy z API Sejmu jako stronę HTML. Usuwamy z niej znaczniki i nagłówek: numer pisma, adresata, autorów i datę wpływu. Te elementy różnią się w każdym piśmie i nic nie mówią o tym, czy treść jest ta sama. Zostaje tytuł i sam tekst.

### 2. Szybko odsiewamy pary, które na pewno się różnią

Porównywanie słowo po słowie jest dokładne, ale wolne. Najpierw więc dla każdej pary pism jednego posła z danego dnia liczymy prosty wskaźnik podobieństwa: **podobieństwo cosinusowe**. Mówi ono, jak bardzo pokrywają się słowa i pary słów w obu tekstach, w skali od 0 do 1. Pary poniżej **0,8** od razu odrzucamy, bo to na pewno różne pisma.

Sam ten wskaźnik nie wystarcza. Pisma ze wspólnym, długim wstępem (np. akapitem o programie Polski Ład) mają podobieństwo powyżej 0,9, nawet gdy jedno dotyczy drogi, a drugie hali sportowej.

### 3. Porównujemy słowo po słowie

Dla par, które przeszły sito, sprawdzamy, **ile słów trzeba zmienić**, żeby z jednego tekstu dostać drugi. Ta sama zamiana powtórzona w kilku miejscach liczy się raz. Jeśli nazwa gminy „Lelis” zmienia się na „Somianka” w pięciu akapitach, to jest to jedna zmiana, a nie pięć.

Pismo uznajemy za kopię, gdy różni się od oryginału o **najwyżej 4 słowa**.

Przykład: pisma nr 816 i 832 posła o id 243 różnią się tylko tym:

| w piśmie 816 | w piśmie 832 |
|---|---|
| Lelis | Somianka |
| ostrołęckim | wyszkowskim |
| kanalizacji sanitarnej | kanalizacyjnej |

Dlatego 832 jest kopią 816.

### 4. Grupujemy kopie wokół oryginałów

Pisma przeglądamy w kolejności numerów. Każde kolejne porównujemy **tylko z oryginałami** znalezionymi wcześniej, a nie z innymi kopiami:

- jeśli jest prawie identyczne z którymś oryginałem, zostaje jego kopią;
- jeśli nie, staje się nowym oryginałem.

Oryginałem jest więc zawsze pismo o najniższym numerze w grupie. Porównywanie wyłącznie z oryginałem zapobiega „łańcuszkom”. Bez tego A byłoby podobne do B, B do C, C do D i na końcu w jednej grupie lądowałyby pisma, które z pierwszym nie mają już wiele wspólnego.

## Co oznacza próg 4 słów

Próg ustaliliśmy, przeglądając pary z kadencji 10:

| ile słów się różni | co to zwykle jest |
|---|---|
| 1–2 | zamieniona sama nazwa: gminy, ministerstwa, związku |
| 3–4 | zamieniona nazwa plus drobna zmiana sformułowania („ile środków” → „jakie środki”); czasem już inny temat |
| 5 i więcej | najczęściej inna inwestycja napisana według tego samego szablonu |

Przedział 3–4 to szara strefa. Kto chce liczyć ostrzej, może obniżyć próg do 2.

## Gdzie jest wynik

Tabela `derived.inquiry_duplicates` (w dbt: widok `staging.stg_sejm__inquiry_duplicates`) ma jeden wiersz na parę (pismo, poseł). Najważniejsze kolumny:

| kolumna | znaczenie |
|---|---|
| `kind` | `interpellation` albo `written_question` |
| `num`, `deputy_id`, `receipt_date` | numer pisma, poseł, data wpływu |
| `is_duplicate` | `true`, gdy pismo jest kopią |
| `original_num` | numer oryginału (dla oryginału jest to jego własny numer) |
| `edit_words` | o ile słów kopia różni się od oryginału (puste dla oryginałów) |
| `cluster_size` | ile pism liczy grupa: oryginał i jego kopie |
| `max_similarity` | najwyższe podobieństwo cosinusowe do innego pisma tego posła z tego dnia |
| `has_text` | `false`, gdy pismo nie ma jeszcze treści; takiego pisma nie porównujemy |

Liczba wszystkich i unikalnych pism na posła:

```sql
SELECT term, kind, deputy_id,
       count(*) AS wszystkie,
       count(*) FILTER (WHERE NOT is_duplicate) AS unikalne
FROM derived.inquiry_duplicates
GROUP BY 1, 2, 3;
```

## Jak zmienić progi

Oba progi ustawia się w konfiguracji assetu `derived/inquiry_duplicates` w Dagsterze. Kodu nie trzeba ruszać:

- `max_edit_words` (domyślnie 4): ile słów może się różnić kopia;
- `similarity_threshold` (domyślnie 0,8): sito z kroku 2.

Asset liczy się osobno dla każdej kadencji i przy każdym uruchomieniu nadpisuje jej wyniki.

## Ograniczenia

- Metoda patrzy na **tekst, nie na sens**. Zamiana „drogowej” na „edukacyjnej” to dla niej jedno słowo, tak samo jak zamiana nazwy gminy. Dlatego przy progu 4 zdarzają się pojedyncze kopie, które w rzeczywistości dotyczą innego tematu.
- Pisma przeredagowane własnymi słowami (ta sama sprawa, inne zdania) **nie** zostaną uznane za kopie.
- Pisma z różnych dni nigdy nie są dla siebie kopiami, nawet jeśli są identyczne.

Kod: [`src/sejm/derived/inquiry_duplicates.py`](../src/sejm/derived/inquiry_duplicates.py) (logika) i [`orchestration/assets/sejm/derived/inquiry.py`](../orchestration/assets/sejm/derived/inquiry.py) (asset).
