# Experimentele de structurare pe ECAI-400: rezumat

Data: 2026-11-24 (toate cele 19 rulari complete, inclusiv M1-4B, G2-M1-4B, M1-gemma4B, G2-M1-gemma4B si M1-fep). Este varianta scurta a
raportului complet `experimente_complet.md`, care contine in plus toate codurile de eroare, episoadele care difera intre rulari si comenzile
de reproducere. Toate cifrele de aici au fost verificate pe 2026-11-24 cu tabelele regenerate de `work/reports/experiments_summary.py`
din fisierele rularilor.

## 1. Setup

- **Episoade**: aceleasi 400 (ECAI-400) in toate rularile; `environment: on`, memoria si garda oprite.
- **Pipeline**: segmentare (Qwen3-8B) -> **structurare** (variaza) -> planificare + raspuns (Qwen2.5-Coder-7B) -> executie in simulator.
  Aproape toate bratele schimba doar pasul de structurare.
- **Metrica principala**: un episod trece daca toate partile gold sunt indeplinite (o parte = o comanda sau o cerere infezabila care trebuie refuzata).
- **Episoadele de infrastructura** (scor -1: API, simulator sau judecator cazut) sunt scoase din rate si din perechi.
- **Interval 95%**: Wilson. **Perechi**: acelasi episod in doua rulari; castigate = A pica si B trece, pierdute = invers; test McNemar exact (bilateral).
- **Podeaua**: un agent care nu face nimic trece 100% din cererile infezabile si ~10,7% din cele fezabile; de aceea partile fezabile si cele
  infezabile sunt raportate separat.

## 2. Bratele

| brat | model de structurare | decodare | ce schimba |
|---|---|---|---|
| **M3** | DeepSeek-R1-Distill-Qwen-7B | libera | control pentru bratele cu DeepSeek |
| M3L | idem | libera | M3 rulat a doua oara, pe laptop (masoara zgomotul) |
| M4 | idem | libera | M3 cu planificator si raspuns Qwen3-4B |
| F | idem | libera | contextul casei trimis ca JSON (`json_v2`), nu ca text indentat |
| G | idem | `iri_trie` | fiecare slot IRI e redecodat token cu token, constrans la un trie cu IRI-urile valide ale casei (Ollama) |
| H | idem (Hugging Face, bf16) | `genre` | GENRE: beam search (4 fascicule) sub o masca de logits (trie de tokeni + validitate JSON) |
| G2 | idem | `iri_trie_v2` | G + regula evidentei + abstinenta (un dispozitiv absent devine `unmatched_device`, nu e inlocuit cu cel mai apropiat) |
| H2 | idem (Hugging Face, bf16) | `genre_v2` | H + `no_null` + `keys` + inchiderea gandirii taiate + abstinenta |
| **M1** | Qwen3-8B | libera | control pentru bratele cu Qwen3-8B (laptop) |
| M2 | Qwen3-8B | libera | M1 cu planificator Qwen3-4B |
| M1-fep | Qwen3-8B | libera | acelasi M1, rulat pe fep (commit `577e8980`), nu pe laptop: controlul curat pentru perechile cu Qwen3-4B |
| G2-M1 | Qwen3-8B | `iri_trie_v2` | G2 cu Qwen3-8B la structurare |
| H2-M1 | Qwen3-8B (Hugging Face, bf16) | `genre_v2` | H2 cu Qwen3-8B la structurare |
| M1-4B | Qwen3-4B | libera | M1 cu Qwen3-4B la structurare (rulat pe fep) |
| G2-M1-4B | Qwen3-4B | `iri_trie_v2` | G2-M1 cu Qwen3-4B la structurare; controlul curat e M1-4B |
| M1-gemma4B | Gemma 3 4B (`gemma3-4b-16k`, fara gandire) | libera | M1 cu Gemma 3 4B la structurare (rulat pe fep) |
| G2-M1-gemma4B | Gemma 3 4B | `iri_trie_v2` | G2-M1 cu Gemma 3 4B la structurare; controlul curat e M1-gemma4B |
| gpt-5-mini / nano | modelul OpenAI la toti pasii | libera | referinta |

Fara rezultate pe 400: B (`pv-schema`), C (`pv-json`), D (`pv-focused`); E (`pv-repair`) a rulat doar pe 20 de episoade.
Bratele cu modele mai mici (Gemma 3 1B si DeepSeek-R1-Distill-Qwen-1.5B, fiecare liber si cu `iri_trie_v2`) sunt configurate, dar nu au fost
rulate pe cele 400 de episoade (doar un test de 12 episoade pentru Gemma 3 1B cu trie, care arata ca bratul functioneaza, nu cat de bun e).

## 3. Rezultate (episoadele de infrastructura scoase)

| rulare | scorate | trecute | 95% | hb1 fezabile | hb1 infezabile | multi fezabile | mixed | parti fezabile | parti infezabile | EM | P | R | F1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-5-mini | 400 | **83,5%** | 80-87 | 99,1% | 83,7% | 87,5% | 60,4% | 96,0% | 79,8% | 83 | 92 | 92 | 92 |
| gpt-5-nano | 400 | 73,8% | 69-78 | 93,9% | 75,6% | 67,3% | 55,2% | 89,0% | 77,4% | 72 | 92 | 85 | 88 |
| M1 | 385 | 72,7% | 68-77 | 89,9% | 85,2% | 66,7% | 48,4% | 84,1% | 79,9% | 72 | 87 | 82 | 85 |
| M2 | 388 | 75,0% | 70-79 | 93,0% | 88,9% | 67,6% | 48,4% | 84,7% | 82,8% | 75 | 88 | 84 | 86 |
| M1-fep | 394 | 74,6% | 70-79 | 90,4% | 86,7% | 66,7% | 53,7% | 87,3% | 83,0% | 74 | 89 | 86 | 88 |
| G2-M1 | 392 | **76,3%** | 72-80 | 91,9% | 84,3% | 76,7% | 50,5% | 90,6% | 79,4% | 76 | 90 | 88 | 89 |
| H2-M1 | 400 | 74,2% | 70-78 | 90,4% | 87,2% | 71,2% | 46,9% | 88,7% | 81,7% | 74 | 90 | 87 | 88 |
| M1-4B | 397 | 67,0% | 62-71 | 84,2% | 90,7% | 51,0% | 42,1% | 78,7% | 92,5% | 67 | 83 | 82 | 83 |
| G2-M1-4B | 397 | 66,2% | 61-71 | 84,2% | 87,2% | 50,0% | 43,2% | 78,8% | 87,8% | 66 | 82 | 81 | 82 |
| M1-gemma4B | 397 | 35,5% | 31-40 | 30,7% | 90,7% | 9,8% | 18,9% | 38,1% | 95,7% | 33 | 51 | 50 | 50 |
| G2-M1-gemma4B | 397 | **49,1%** | 44-54 | 63,2% | 74,4% | 40,2% | 18,9% | 63,7% | 79,5% | 47 | 70 | 66 | 68 |
| M3 | 399 | 22,6% | 19-27 | 7,9% | 88,2% | 0,0% | 6,2% | 12,4% | 95,7% | 20 | 29 | 27 | 28 |
| M3L | 399 | 22,8% | 19-27 | 7,0% | 91,9% | 0,0% | 4,2% | 11,4% | 97,3% | 20 | 29 | 27 | 28 |
| M4 | 399 | 22,6% | 19-27 | 7,0% | 91,9% | 0,0% | 3,1% | 11,1% | 97,3% | 20 | 29 | 27 | 28 |
| F | 396 | 19,2% | 16-23 | 8,8% | 74,1% | 0,0% | 3,2% | 11,0% | 89,7% | 16 | 29 | 25 | 26 |
| G | 394 | 34,3% | 30-39 | 51,3% | 48,8% | 27,5% | 8,4% | 55,3% | 57,2% | 32 | 62 | 53 | 57 |
| H | 397 | 32,0% | 28-37 | 64,9% | 32,6% | 20,6% | 4,2% | 59,4% | 33,5% | 30 | 70 | 51 | 59 |
| G2 | 393 | **43,8%** | 39-49 | 66,1% | 58,3% | 32,4% | 16,8% | 64,3% | 64,7% | 42 | 69 | 62 | 66 |
| H2 | 397 | 41,3% | 37-46 | 67,5% | 59,3% | 24,5% | 11,6% | 62,0% | 61,8% | 40 | 72 | 60 | 66 |

Grupe: hb1 fezabile = o comanda; hb1 infezabile = o comanda de refuzat; multi fezabile = 2-10 comenzi; mixed = comenzi fezabile + de refuzat.
EM / P / R / F1 (in %) sunt metricile oficiale HomeBench (EM pe multiset, precizie / recall / F1 micro, pe toate episoadele scorate),
reimplementate dupa `code/eval.py`.

Ce se vede [masurat]:

- **M1 s-a reprodus pe fep**: M1-fep (acelasi config, job 304386, `wn12`, 3 h 10 min) are 74,6%, M1 pe laptop 72,7%; 33 castigate / 26 pierdute (p = 0,44).
  Fata de controlul curat: M1-fep -> M1-4B 31 / 62 (p = 0,002; 4B e cu 7,6 puncte sub 8B), M1-fep -> G2-M1 31 / 24 (p = 0,42),
  M1-fep -> H2-M1 33 / 34 (p = 1,00), M1-fep -> M1-gemma4B 21 / 177 (p < 0,001).
  `struct_parameter_name` la Qwen3-8B: 20 de parti pe fep (29 pe laptop), deci eroarea de notatie tine de model, nu de laptop; 11 din cele 31
  de episoade castigate de G2-M1 o aveau in control (fara ele 20 / 24, p = 0,65; exploratoriu). Detalii: raportul complet, sectiunea 17.
- **Modelul de structurare ordoneaza rularile**: Qwen3-8B 72,7% (liber) / 76,3% (trie v2), Qwen3-4B 67,0% / 66,2%, Gemma 3 4B 35,5% / 49,1%,
  DeepSeek-R1-7B 22,6% / 43,8%. M3 -> M1-4B: 186 castigate / 11 pierdute.
- **Trie-ul v2 ridica DeepSeek** (M3 -> G2: 22,6% -> 43,8%, 116 / 33, p < 0,001), dar nu are un efect semnificativ la Qwen3-8B (M1 -> G2-M1:
  42 / 28, p = 0,12) si nici la Qwen3-4B (M1-4B -> G2-M1-4B: 12 / 15, p = 0,70).
  La 8B castigul vine din `struct_parameter_name` (19 din cele 42 de episoade castigate; fara ele 23 / 28, p = 0,58): M1 scria numele
  parametrului in loc de `NA`, iar trie-ul il corecteaza; 4B nu face aceasta eroare, iar clarificarile lui false nu sunt un slot IRI (raportul complet, 15.7).
- **La Gemma 3 4B trie-ul ajuta semnificativ**: M1-gemma4B -> G2-M1-gemma4B 81 castigate / 27 pierdute, p < 0,001 (+13,6 puncte; partile
  fezabile cresc de la 38,1% la 63,7%, cele infezabile scad de la 95,7% la 79,5%; hb1 infezabile 90,7% -> 74,4%).
  Cauza este tot o eroare de notatie: controlul scrie un nume in `parameter_name` (`level`, `interval`, `intensity`, ...) in 468 din 962 de scopuri,
  in loc de `NA`; `struct_parameter_name` are 179 de parti, iar cu trie 0. 69 din cele 81 de episoade castigate aveau acest cod in control;
  fara ele raman 12 castigate / 27 pierdute (p = 0,024; partitie facuta dupa rezultat, deci exploratorie). Ce ramane gresit este valoarea
  (`struct_wrong_value` 154 -> 162, jumatate din valori negative: diferenta scrisa ca tinta). Controlul incheie 182 din 400 de episoade cu
  `impossible`, de aceea are 90,7% pe hb1 infezabile (raportul complet, sectiunea 16).
- **Qwen3-4B pierde fata de 8B mai ales pe cererile relative** ("reduce ... by 2 levels"), la care cere clarificari false (sectiunea 5);
  pe cererile absolute este cel putin la nivelul lui 8B.

## 4. Comparatii pe perechi

| pereche | n | castigate | pierdute | p |
|---|---|---|---|---|
| *Zgomot (aceeasi structurare)* | | | | |
| M3L -> M3 (acelasi config, alta masina) | 398 | 8 | 8 | 1,00 |
| M1 -> M2 (alt planificator) | 375 | 32 | 27 | 0,60 |
| M3 -> M4 (alt planificator) | 398 | 8 | 9 | 1,00 |
| M1 -> M1-fep (acelasi config, laptop -> fep) | 380 | 33 | 26 | 0,44 |
| *Alt model de structurare, decodare libera* | | | | |
| M3L -> M1 (DeepSeek-7B -> Qwen3-8B) | 385 | 207 | 12 | < 0,001 |
| M3 -> M1-fep | 394 | 215 | 10 | < 0,001 |
| M3 -> M1-4B | 396 | 186 | 11 | < 0,001 |
| M3 -> M1-gemma4B | 396 | 62 | 12 | < 0,001 |
| M1-fep -> M1-4B (8B -> 4B, acelasi nod si commit) | 392 | 31 | 62 | 0,002 |
| M1-fep -> M1-gemma4B | 392 | 21 | 177 | < 0,001 |
| M1 -> M1-4B (laptop -> fep) | 382 | 39 | 64 | 0,018 |
| M1 -> M1-gemma4B (laptop -> fep) | 382 | 18 | 166 | < 0,001 |
| M1-4B -> M1-gemma4B | 397 | 26 | 151 | < 0,001 |
| *Formatul contextului* | | | | |
| M3 -> F | 395 | 7 | 21 | 0,013 |
| M3L -> F (aceeasi masina) | 396 | 7 | 21 | 0,013 |
| *Decodare constransa, DeepSeek-7B* | | | | |
| M3 -> G | 393 | 87 | 40 | < 0,001 |
| M3 -> H | 396 | 94 | 57 | 0,003 |
| M3 -> G2 | 393 | 116 | 33 | < 0,001 |
| M3 -> H2 | 396 | 110 | 37 | < 0,001 |
| G -> G2 | 388 | 64 | 30 | < 0,001 |
| H -> H2 | 397 | 67 | 30 | < 0,001 |
| G -> H | 392 | 52 | 63 | 0,35 |
| G2 -> H2 | 393 | 46 | 57 | 0,32 |
| G -> H2 | 392 | 70 | 43 | 0,014 |
| *Decodare constransa, Qwen3-8B / Qwen3-4B / Gemma 3 4B* | | | | |
| M1 -> G2-M1 | 378 | 42 | 28 | 0,12 |
| M1 -> H2-M1 | 385 | 41 | 36 | 0,65 |
| M1-fep -> G2-M1 (trie v2) | 389 | 31 | 24 | 0,42 |
| M1-fep -> H2-M1 (genre_v2) | 394 | 33 | 34 | 1,00 |
| G2-M1 -> H2-M1 | 392 | 27 | 36 | 0,31 |
| M1-4B -> G2-M1-4B (trie v2, acelasi nod) | 397 | 12 | 15 | 0,70 |
| M1-gemma4B -> G2-M1-gemma4B (trie v2, acelasi nod) | 397 | 81 | 27 | < 0,001 |
| *Aceeasi decodare, alt model de structurare* | | | | |
| G2 -> G2-M1 | 387 | 141 | 12 | < 0,001 |
| H2 -> H2-M1 | 397 | 147 | 14 | < 0,001 |
| G2 -> G2-M1-4B | 393 | 111 | 24 | < 0,001 |
| G2 -> G2-M1-gemma4B | 393 | 71 | 50 | 0,069 |
| G2-M1 -> G2-M1-4B | 390 | 21 | 62 | < 0,001 |
| G2-M1 -> G2-M1-gemma4B | 390 | 21 | 130 | < 0,001 |
| G2-M1-4B -> G2-M1-gemma4B | 397 | 33 | 101 | < 0,001 |
| M1-4B -> G2-M1 | 390 | 62 | 24 | < 0,001 |
| M1-4B -> H2-M1 | 397 | 57 | 26 | < 0,001 |
| M1-gemma4B -> G2-M1-4B | 397 | 152 | 30 | < 0,001 |
| *Referinta OpenAI* | | | | |
| gpt-5-mini -> M1 | 385 | 12 | 54 | < 0,001 |
| gpt-5-mini -> M1-fep | 394 | 16 | 53 | < 0,001 |
| gpt-5-mini -> G2-M1 | 392 | 14 | 43 | < 0,001 |
| gpt-5-mini -> H2-M1 | 400 | 20 | 57 | < 0,001 |
| gpt-5-mini -> M1-4B | 397 | 16 | 82 | < 0,001 |
| gpt-5-mini -> G2 | 393 | 14 | 170 | < 0,001 |
| gpt-5-mini -> H2 | 397 | 11 | 179 | < 0,001 |
| gpt-5-nano -> G2-M1-gemma4B | 397 | 37 | 136 | < 0,001 |

Primele randuri dau ordinul de marime al zgomotului: 16 episoade (M3L -> M3) si 59 de episoade (M1 -> M2, M1 -> M1-fep) isi schimba verdictul
fara nicio schimbare relevanta.

## 5. Erori

### 5.1 Stadiul care pierde episodul (episoade picate)

Fiecare episod picat este atribuit primului stadiu care a pierdut o parte. "Infrastructura" aici inseamna episoade scorate (nu -1) in care
partea s-a pierdut printr-o eroare `infra_*`.

| rulare | segmentare | structurare | planificare | executie | fezabilitate | evaluare | infrastructura | episoade picate |
|---|---|---|---|---|---|---|---|---|
| gpt-5-mini | 5 | 24 | 1 | 2 | 28 | 6 | 0 | 66 |
| gpt-5-nano | 4 | 52 | 11 | 6 | 28 | 4 | 0 | 105 |
| M1 | 3 | 54 | 1 | 9 | 23 | 4 | 11 | 105 |
| M2 | 3 | 52 | 3 | 7 | 19 | 4 | 9 | 97 |
| M1-fep | 3 | 52 | 1 | 8 | 20 | 4 | 12 | 100 |
| G2-M1 | 3 | 34 | 1 | 11 | 25 | 6 | 13 | 93 |
| H2-M1 | 3 | 55 | 9 | 10 | 22 | 4 | 0 | 103 |
| M1-4B | 1 | 109 | 1 | 2 | 14 | 4 | 0 | 131 |
| G2-M1-4B | 2 | 107 | 1 | 2 | 19 | 3 | 0 | 134 |
| M1-gemma4B | 3 | 218 | 9 | 12 | 10 | 2 | 2 | 256 |
| G2-M1-gemma4B | 4 | 145 | 13 | 8 | 28 | 2 | 2 | 202 |
| M3 | 2 | 296 | 8 | 0 | 1 | 0 | 2 | 309 |
| M3L | 2 | 299 | 6 | 0 | 0 | 0 | 1 | 308 |
| M4 | 2 | 300 | 6 | 0 | 0 | 0 | 1 | 309 |
| F | 6 | 279 | 30 | 0 | 0 | 0 | 5 | 320 |
| G | 7 | 152 | 42 | 23 | 32 | 0 | 3 | 259 |
| H | 48 | 124 | 41 | 19 | 21 | 2 | 15 | 270 |
| G2 | 9 | 124 | 29 | 23 | 34 | 1 | 1 | 221 |
| H2 | 22 | 130 | 30 | 21 | 28 | 2 | 0 | 233 |

### 5.2 Familii de erori (parti picate)

| rulare | notatie | structurare gresita | raspuns inutilizabil | pierdute intre structurare si plan | executate cu valoare gresita | fezabilitate gestionata gresit | eticheta suspecta | citirea "turn off" | infrastructura | alte coduri | **total parti picate** | parti in episoadele scorate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-5-mini | 0 | 1 | 0 | 11 | 3 | 55 | 1 | 10 | 0 | 0 | **81** | 991 |
| gpt-5-nano | 30 | 20 | 2 | 26 | 7 | 38 | 8 | 7 | 0 | 1 | **139** | 991 |
| M1 | 31 | 23 | 2 | 8 | 13 | 37 | 2 | 10 | 37 | 0 | **163** | 962 |
| M2 | 32 | 21 | 0 | 12 | 10 | 39 | 1 | 10 | 25 | 0 | **150** | 950 |
| M1-fep | 21 | 20 | 1 | 12 | 11 | 43 | 1 | 10 | 15 | 1 | **135** | 980 |
| G2-M1 | 0 | 16 | 0 | 7 | 12 | 60 | 2 | 10 | 13 | 0 | **120** | 979 |
| H2-M1 | 0 | 25 | 0 | 17 | 11 | 61 | 3 | 10 | 0 | 3 | **130** | 991 |
| M1-4B | 1 | 17 | 0 | 5 | 6 | 135 | 1 | 8 | 0 | 0 | **173** | 976 |
| G2-M1-4B | 0 | 16 | 0 | 8 | 6 | 143 | 2 | 9 | 0 | 0 | **184** | 976 |
| M1-gemma4B | 180 | 198 | 0 | 32 | 32 | 10 | 1 | 3 | 2 | 0 | **458** | 976 |
| G2-M1-gemma4B | 0 | 217 | 0 | 31 | 21 | 31 | 8 | 3 | 2 | 1 | **314** | 976 |
| M3 | 403 | 226 | 2 | 15 | 4 | 2 | 0 | 0 | 2 | 0 | **654** | 990 |
| M3L | 409 | 227 | 0 | 13 | 2 | 3 | 0 | 0 | 1 | 0 | **655** | 988 |
| M4 | 416 | 225 | 0 | 13 | 1 | 1 | 0 | 0 | 1 | 0 | **657** | 988 |
| F | 271 | 320 | 1 | 67 | 4 | 2 | 0 | 0 | 6 | 0 | **671** | 977 |
| G | 0 | 217 | 6 | 82 | 59 | 47 | 12 | 3 | 3 | 0 | **429** | 970 |
| H | 7 | 184 | 0 | 143 | 54 | 40 | 11 | 7 | 16 | 0 | **462** | 976 |
| G2 | 1 | 157 | 6 | 64 | 47 | 56 | 10 | 4 | 1 | 0 | **346** | 972 |
| H2 | 0 | 174 | 0 | 84 | 50 | 44 | 14 | 5 | 0 | 0 | **371** | 976 |

Familiile:

- **notatie**: ideea e buna, scrierea e gresita (prefix de clasa, sloturi inversate, nume de dispozitiv invalid, `parameter_name` in loc de `NA`);
- **structurare gresita**: structurarea a ales gresit camera, dispozitivul, actiunea sau valoarea;
- **pierdute intre structurare si plan**: parte pierduta la segmentare sau la planificare (nerutata, esuata, "imposibil" fals);
- **fezabilitate gestionata gresit**: o cerere infezabila substituita, executata pe alt dispozitiv sau ignorata, **sau** o clarificare falsa
  ceruta la o cerere fezabila (`struct_false_clarify_*`);
- **eticheta suspecta**: casa a acceptat actiunea pe dispozitivul pe care gold-ul il considera infezabil (`infeas_accepted_on_target`);
- **citirea "turn off"**: judecatorul citeste "turn off" ca luminozitate 0.

Lista completa a codurilor de eroare (36 de coduri, pe fiecare rulare) se afla in raportul complet, sectiunea 5.3.

Ce se vede in erori [masurat]:

- **DeepSeek liber (M3, M3L, M4)**: erorile sunt in principal de notatie (403 parti la M3: `struct_class_prefix` 234, `struct_slot_confusion` 120,
  `struct_invalid_device_name` 38) si de structurare gresita (226). Cu trie (G / G2) notatia dispare (0 / 1), dar raman alegerile gresite (217 / 157)
  si apar parti pierdute intre structurare si plan (82 / 64) si executii cu valoare gresita (59 / 47).
- **F** (context JSON) muta erorile spre camere gresite (`struct_wrong_room` 82 -> 239) si nume de dispozitiv invalide (38 -> 124).
- **La Gemma 3 4B** familia dominanta e "structurare gresita" (198 / 217 de parti, din care `struct_wrong_value` 154 / 162), iar la control si
  notatia (180 -> 0 cu trie); `struct_false_clarify_attribute` are 0 / 0. Cu trie, partile din familia "fezabilitate gestionata gresit" cresc
  de la 10 la 31 (`infeas_substituted` 10 -> 20, `struct_false_clarify_device` 0 -> 6, `infeas_silent` 0 -> 5), iar etichetele suspecte
  (`infeas_accepted_on_target`) de la 1 la 8.
- **La Qwen3-4B** familia "fezabilitate gestionata gresit" (135 / 143) consta aproape in intregime din `struct_false_clarify_attribute`: 118 / 117
  parti in 98 de episoade, fata de 10 / 15 / 29 la M1 / G2-M1 / H2-M1; 113 din cele 118 sunt cereri relative fezabile ("reduce ... by 2 levels")
  pe care structurarea le trateaza ca atribut lipsa. Cauza nu este stabilita (raportul complet, sectiunea 15.3).

Alte cifre masurate:

- **Cereri relative** ("increase ... by 34%"): bratele cu decodare constransa si DeepSeek (G, H, G2, H2) scriu des `goal_effect: set` in loc de
  `modify`; cu `set` trec 0-1 din 19-24 de episoade hb1 fezabile, cu `modify` 58-78%. Qwen3-8B scrie `modify` la 35-40 din 38-43 de astfel de cereri.
  Qwen3-4B scrie `modify` la toate cele 43, dar le trece doar 62,8% (M1-4B) / 60,5% (G2-M1-4B), fata de 92-95% la 8B (cererile absolute: 97,2% / 98,6%).
  Gemma 3 4B scrie `set` la 13 / 16 din 43 (niciuna nu trece), iar cererile absolute trec doar 21,4% liber si 77,1% cu trie (interpretare: efectul reparatiei de notatie).
  Clasificarea cererilor in relative / absolute se face cu o expresie regulata (euristica).
- **Chei omise la GENRE**: la H2, in 110 din 963 de apeluri de structurare (11,4%) raspunsul beam nu contine cheia camerei,
  a clasei dispozitivului sau a clasei actiunii (H: 6,7%; H2-M1: 6,7%). Episoadele atinse trec in 12,2% din cazuri la H2 (celelalte 49,8%)
  si in 69,8% la H2-M1 (celelalte 75,1%).
- **Cat a intervenit decodarea** (sloturi schimbate): G 2329, G2 1932, H 2006, H2 2362; G2-M1 168, H2-M1 174, G2-M1-4B 87,
  G2-M1-gemma4B 800 (din care `parameter_name` 425).

## 6. Timp si cost

| rulare | hardware | workeri | s / episod (medie) | suma timpilor (h) | ore de job pe cluster | episoade trecute / ora | apeluri de structurare / episod | tokeni intrare / episod | tokeni iesire / episod |
|---|---|---|---|---|---|---|---|---|---|
| gpt-5-mini | API | 4 | 16,3 | 1,81 | - | 184,8 | 2,4 | 16,7k | 1,6k |
| gpt-5-nano | API | 4 | 16,8 | 1,87 | - | 158,0 | 2,4 | 17,0k | 2,7k |
| M1 | laptop | 1 | 61,6 | 6,85 | - | 40,9 | 2,4 | 15,7k | 2,9k |
| M2 | laptop | 1 | 76,3 | 8,48 | - | 34,3 | 2,4 | 15,7k | 5,7k |
| M3L | laptop | 1 | 35,3 | 3,92 | - | 23,2 | 2,4 | 16,1k | 1,8k |
| M4 | laptop | 1 | 38,6 | 4,29 | - | 21,0 | 2,4 | 16,1k | 2,2k |
| F | laptop | 1 | 49,7 | 5,52 | - | 13,8 | 2,4 | 18,6k | 1,8k |
| M1-fep | cluster | 1 | 27,5 | 3,06 | 3,17 | 96,1 | 2,4 | 16,4k | 3,1k |
| M3 | cluster | 4 | 33,8 | 3,76 | 1,11 | 23,9 | 2,5 | 16,2k | 1,8k |
| G | cluster | 4 | 61,4 | 6,82 | 1,94 | 19,8 | 16,0 | 100,5k | 2,6k |
| H | cluster | 1 | 41,5 | 4,61 | 4,76 | 27,5 | 2,4 | 17,6k | 2,0k |
| G2 | cluster | 1 | 18,5 | 2,06 | 2,17 | 83,5 | 12,2 | 73,0k | 2,4k |
| H2 | cluster | 1 | 44,0 | 4,89 | 5,06 | 33,5 | 2,4 | 17,8k | 2,1k |
| G2-M1 | cluster | 1 | 28,8 | 3,20 | 3,31 | 93,5 | 3,0 | 20,9k | 3,0k |
| H2-M1 | cluster | 1 | 99,3 | 11,04 | 11,21 (4 joburi) | 26,9 | 2,4 | 16,8k | 4,0k |
| M1-4B | cluster | 1 | 46,9 | 5,21 | 5,32 | 51,0 | 2,4 | 16,5k | 11,1k |
| G2-M1-4B | cluster | 1 | 48,4 | 5,38 | 5,49 | 48,9 | 2,7 | 19,8k | 11,1k |
| M1-gemma4B | cluster | 1 | 10,5 | 1,17 | 1,28 | 120,8 | 2,4 | 16,9k | 1,2k |
| G2-M1-gemma4B | cluster | 1 | 12,0 | 1,33 | 1,44 | 146,4 | 6,0 | 37,4k | 1,4k |

Laptop = Ollama pe RTX 4070 SUPER; cluster = fep, H200. "Episoade trecute / ora" se calculeaza pe suma timpilor episoadelor. Timpii se compara
doar in aceeasi grupa de hardware si la acelasi numar de workeri. Tokenii de iesire includ tokenii de gandire.
H2-M1 a rulat ca patru joburi de cate 100 de episoade, doua in paralel (~8 h 23 min timp real).

- M1-4B si G2-M1-4B au rulat simultan pe acelasi nod (`wn12`); Qwen3-4B produce ~10,5k tokeni de iesire la structurare per episod, fata de
  ~2,3k la Qwen3-8B, si este de ~1,7x mai lent decat G2-M1 (48,4 s fata de 28,8 s); cauza nu a fost masurata.
- M1 pe fep (M1-fep) este de 2,2x mai rapid decat pe laptop (27,5 s fata de 61,6 s), cu un numar apropiat de tokeni.
- M1-gemma4B si G2-M1-gemma4B (simultane pe `wn17`) sunt cele mai rapide rulari: Gemma 3 nu este un model cu gandire (571 / 741 de tokeni de
  iesire la structurare per episod); trie-ul adauga ~14% la timp si creste numarul de apeluri de structurare de la 2,4 la 6,0 per episod.

## 7. Limite

- O singura rulare per brat (`temperature: 0`); diferentele de cateva puncte sunt in banda de zgomot din sectiunea 4.
- Backend-uri diferite: H, H2 si H2-M1 structureaza prin Hugging Face (bf16), restul prin Ollama (cuantizat); nu exista un control cu decodare
  libera pe Hugging Face.
- Comituri si masini diferite intre rulari: controlul M1 a rulat pe laptop, G2-M1 si H2-M1 pe cluster. M1-fep (`577e8980`, `wn12`) este controlul
  curat pe fep pentru M1-4B / G2-M1-4B (acelasi commit si acelasi nod), dar nu si pentru G2-M1 (`0de6ea3f`, `wn17`) si H2-M1 (`e15d5ca1`).
  M1-gemma4B / G2-M1-gemma4B (`wn17`) au in `run.json` commit-ul `577e8980`, dar configurile lor, `Modelfile.gemma3-4b-16k` si `setup.ps1` erau
  necomise la lansare; singura pereche curata la Gemma este M1-gemma4B -> G2-M1-gemma4B. Gemma nu este comparabila curat cu Qwen3 (alta familie,
  fara gandire), iar partitia 69 / 12 este exploratorie.
- Numarul de episoade de infrastructura difera (M1 15, M2 12, M1-fep 6, G2-M1 8, H2-M1 0, M1-4B 3, G2-M1-4B 3, M1-gemma4B 3, G2-M1-gemma4B 3,
  DeepSeek si gpt-5 intre 0 si 7); perechile folosesc doar episoadele scorate in ambele rulari.
- La H2 cele patru reguli noi au fost introduse impreuna (fara ablatie); la fel evidenta si abstinenta la G2.
- Etichete suspecte: 657 de randuri `unexist_attribute` contrazic casa in tot HomeBench, dintre care 11 in cele 400 ECAI (`single_unfeasible`),
  deci plafonul oricarui model este sub 100% (89% la `single_unfeasible`).
