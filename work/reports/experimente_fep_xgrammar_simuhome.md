# XGrammar v2 pe ECAI-400 si doua rulari SimuHome (M3 liber / M3 cu trie v2): analiza si comparatia cu celelalte experimente

Data: 2026-11-24. Surse: cele trei rulari terminate pe fep (job 305715, 305407, 305408), copiate local; celelalte 19 rulari ECAI-400 din
`tests/homebench/results/harness/`; tabelele regenerate cu `work/reports/experiments_summary.py` (HomeBench, acum cu bratul `X2`) si
`work/reports/simuhome_summary.py` (nou, SimuHome). Conventii ca in `experimente_rezumat.md`: episod trecut = toate partile gold indeplinite;
episoadele de infrastructura (scor -1) sunt scoase din rate si din perechi; Wilson 95%; McNemar exact bilateral; [masurat] / [interpretare].

## 0. Pe scurt

1. **XGrammar v2 (X2) are 43,8% pe ECAI-400 (174 / 397), exact cat G2 (trie v2)** si cu 2,5 puncte peste H2 (genre_v2, 41,3%). Diferentele fata de
   G2 (56 castigate / 57 pierdute, p = 1,00) si fata de H2 (48 / 38, p = 0,33) sunt in banda de zgomot. Fata de decodarea libera (M3): 117 / 34, p < 0,001.
   Cele trei metode de decodare constransa cu DeepSeek-R1-7B ajung la acelasi nivel; nu apare o a treia metoda mai buna.
2. **X2 pierde in alt loc decat G2 si H2.** Notatia e rezolvata complet (1 parte de notatie la X2, ca la G2 / H2), dar apar **88 de parti
   `struct_wrong_affordance`** (G2 12, H2 23, G 64): gramatica schimba clasa de actiune a unui `affordance_name` corect din raspunsul liber.
   Fara abstinenta X2 ar fi la nivelul lui G / H; cu abstinenta (aceeasi ca la G2 / H2) cererile infezabile sunt cele mai bine tratate dintre cele
   trei brate (72,4% din partile infezabile, fata de 64,7% / 61,8%), iar cele fezabile cele mai slabe (59,8%, fata de 64,3% / 62,0%).
3. **SimuHome cu aceleasi modele (DeepSeek-R1-7B la structurare) are scoruri foarte mici: 3,0% (control) si 5,2% (trie v2)**, fata de 22,6% si 43,8%
   pe HomeBench. Trie-ul v2 ajuta pe SimuHome (27 castigate / 13 pierdute, p = 0,038), dar efectul vine din cererile fezabile de tip qt3 si qt1
   (feasible 1 / 298 -> 13 / 290, p = 0,002); pe cererile infezabile nu are efect (14 / 12, p = 0,85).
4. **Jumatate din SimuHome (qt4, 300 de episoade) este la 0% in ambele brate.** Toate structurile de tip dependency (278 / 275) sunt `unplannable_goal`
   ("names no action to plan"), iar 270 / 265 dintre ele au toate sloturile IRI ale scopurilor nule: modelul scrie structura `dependency` ca un schelet gol
   (doar `intent_text`), si trie-ul nu are ce sa repare intr-un slot nul. Plafonul acestui model de structurare pe SimuHome este deci dat de structurile `dependency`,
   nu de notatia IRI.
5. **Costul**: X2 are 37,1 s / episod (H2 44,0; G2 18,5; M3 33,8 cu 4 workeri). Masca XGrammar costa 0,13 s per apel de structurare, deci nu este
   costul; timpul e generarea (gandire 6,0 s + raspuns liber 3,1 s + raspuns sub gramatica 3,0 s). Pe SimuHome trie-ul dubleaza timpul (53,5 -> 111,6 s)
   si tokenii de intrare (22,3k -> 55,1k per episod).

## 1. Ce s-a rulat

| rulare | benchmark | structurare | decodare | job | durata | hardware | workeri | episoade (scorate) |
|---|---|---|---|---|---|---|---|---|
| **X2** (`fep.xgrammar-v2`) | HomeBench ECAI-400 | DeepSeek-R1-Distill-Qwen-7B, Hugging Face bf16 (`genre_server.py`) | `xgrammar_v2` | 305715 | 4:13:43 | fep, H200, nod wn12 | 1 | 400 (397) |
| **S-M3** (`simuhome/.../fep.M3`) | SimuHome, qt1-qt4-3 (600) | DeepSeek-R1-Distill-Qwen-7B, Ollama | liber | 305407 | 3:00:52 | fep, 4 workeri | 4 | 600 (596) |
| **S-G2** (`simuhome/.../fep.M3.pv-trie-v2`) | SimuHome (600) | idem | `iri_trie_v2` | 305408 | 7:30:50 | fep, 4 workeri | 4 | 598 (578) |

- **X2** este H2 cu motorul schimbat: aceeasi gandire libera, acelasi raspuns liber de comparatie, aceeasi abstinenta (un dispozitiv absent din raspunsul liber
  devine `unmatched_device`), dar raspunsul final e decodat greedy sub o gramatica XGrammar a casei (`utils/xgrammar_decoding.py`; ~92 de reguli, ~8,6k caractere per casa)
  in loc de beam search cu masca GENRE. Celelalte pasi si ponderile sunt ale lui H2. Controlul este M3 (si H2 / G2 ca brate comparabile).
- **S-M3 / S-G2** sunt M3 si G2 pe SimuHome, cu aceleasi modele ca pe HomeBench (segmentare Qwen3-8B, gardare DeepSeek-R1-1.5B, structurare + profilare
  DeepSeek-R1-7B, planificare + raspuns Qwen2.5-Coder-7B), judecator `gpt-4o-mini`, `context: prepend`, 4 workeri, `max_tokens` 8192 / 4096 (nu M3-ul de pe HomeBench,
  care foloseste copiile `-16k`). S-G2 difera de S-M3 doar prin `prompt_variants.structuring: {decoding: iri_trie_v2}`.
- **Limita de reproductibilitate**: `run.json` spune `577e8980` pentru toate trei, dar `xgrammar_decoding.py`, modulul `xgrammar` din `genre_server.py` si
  `goal_structuring_variants.py` erau necomise la lansare (git status al sesiunii; X2 a rulat dintr-o copie `llm-agents-for-ami-xgr` pe fep). Rezultatele sunt valide,
  dar comitul din `run.json` nu identifica codul. Comit-ul codului inainte de a cita X2 in paper.
- Datele locale: `tests/homebench/results/harness/fep.xgrammar-v2/` (cu `stats/errors*` generate pe fep, `error_report` cere `rdflib`) si
  `tests/simuhome/bench/results/fep.M3{,.pv-trie-v2}/`; ambele sunt in afara git (`tests/homebench/results/` e ignorat; `tests/simuhome/bench/results/` nu e ignorat inca, de verificat inainte de `git add`).

## 2. XGrammar v2 pe ECAI-400, in context

### 2.1 Cele sapte brate cu DeepSeek-R1-7B (acelasi model de structurare)

| brat | decodare | trecute | 95% | hb1 fezabile | hb1 infezabile | multi fezabile | mixed | parti fezabile | parti infezabile | s / episod |
|---|---|---|---|---|---|---|---|---|---|---|
| M3 | libera | 22,6% | 19-27 | 7,9% | 88,2% | 0,0% | 6,2% | 12,4% | 95,7% | 33,8 |
| G | iri_trie | 34,3% | 30-39 | 51,3% | 48,8% | 27,5% | 8,4% | 55,3% | 57,2% | 61,4 |
| H | genre | 32,0% | 28-37 | 64,9% | 32,6% | 20,6% | 4,2% | 59,4% | 33,5% | 41,5 |
| G2 | iri_trie_v2 | **43,8%** | 39-49 | 66,1% | 58,3% | **32,4%** | **16,8%** | **64,3%** | 64,7% | 18,5 |
| H2 | genre_v2 | 41,3% | 37-46 | 67,5% | 59,3% | 24,5% | 11,6% | 62,0% | 61,8% | 44,0 |
| **X2** | xgrammar_v2 | **43,8%** | 39-49 | **71,9%** | **65,1%** | 25,5% | 10,5% | 59,8% | **72,4%** | 37,1 |

(M3 e rulat cu 4 workeri; G2 cu trie-ul pe Ollama, restul decodarilor pe Hugging Face. Timpii se compara doar in aceeasi grupa de hardware si workeri.)

[masurat] X2 e cel mai bun brat DeepSeek-7B pe cererile cu o comanda (hb1 fezabile 71,9% si infezabile 65,1%) si cel mai slab dintre cele trei decodari v2
pe cererile cu mai multe comenzi (multi 25,5%, mixed 10,5% fata de 32,4% / 16,8% la G2). Intervalele celor trei brate se suprapun aproape complet;
diferentele pe grupe (n = 85-114 episoade per grupa) nu sunt testate separat.

### 2.2 Perechi (acelasi episod, doua rulari)

| pereche | n | castigate | pierdute | p |
|---|---|---|---|---|
| M3 -> X2 | 396 | 117 | 34 | < 0,001 |
| G -> X2 | 392 | 77 | 40 | < 0,001 |
| H -> X2 | 397 | 74 | 27 | < 0,001 |
| G2 -> X2 | 393 | 56 | 57 | 1,00 |
| H2 -> X2 | 397 | 48 | 38 | 0,33 |
| gpt-5-mini -> X2 | 397 | 10 | 168 | < 0,001 |
| *(pentru comparatie)* M3 -> G2 | 393 | 116 | 33 | < 0,001 |
| *(pentru comparatie)* M3 -> H2 | 396 | 110 | 37 | < 0,001 |
| *(pentru comparatie)* G2 -> H2 | 393 | 46 | 57 | 0,32 |

[masurat] Pe cele 393 de episoade scorate in M3, G2, H2 si X2: 92 trec in G2, H2 si X2; 243 trec in cel putin una dintre cele trei; doar X2 trece 25, doar G2 34, doar H2 15.
Cele trei metode rezolva in mare parte aceleasi episoade, dar nu aceleasi. Un "oracol" pe cele trei ar da 243 / 393 = 61,8% (plafon de selectie, nu o metoda).

### 2.3 Unde pierde X2

Etapa care pierde episodul (episoade picate): structurare 142 (G2 124, H2 130), planificare 25 (29 / 30), executie 16 (23 / 21), fezabilitate 28 (34 / 28),
segmentare 10 (9 / 22), evaluare 1; total 223 (G2 221, H2 233).

Familii de erori (parti picate; total X2 360, G2 346, H2 371):

| familie | G2 | H2 | X2 |
|---|---|---|---|
| notatie | 1 | 0 | 1 |
| structurare gresita (camera, dispozitiv, actiune, valoare) | 157 | 174 | 200 |
| pierdute intre structurare si plan | 64 | 84 | 64 |
| executate cu valoare gresita | 47 | 50 | 44 |
| fezabilitate gestionata gresit | 56 | 44 | 37 |
| eticheta suspecta | 10 | 14 | 9 |

[masurat] Cresterea din "structurare gresita" a lui X2 este aproape toata `struct_wrong_affordance` (88, fata de 12 la G2 si 23 la H2); `struct_wrong_value` scade la 85 (G2 126, H2 108).
74 de episoade au o astfel de parte; G2 trece 17 dintre ele, H2 12, M3 niciunul. Daca nu ar exista aceasta eroare scorul ar fi mai mare, dar nu se poate spune cu cat
(o parte reparata nu face neaparat episodul trecut).

**Mecanismul observat** [masurat in inregistrari, neablat]. In `decoding.changed` al lui X2, in 82 din 109 schimbari de `affordance_name` din aceste episoade
raspunsul liber avea deja numele corect (`temperature`, `intensity`, `degree`, ...) si gramatica l-a inlocuit (`onOff`, `openClose`, ...). Exemplu, `hb1_feasible_seed_385`
("Set the intensity of the aromatherapy ... to 10"): raspunsul liber are `affordance_class: "Aromatherapy"` (nu e o clasa de comanda) si `affordance_name: "intensity"`;
sub gramatica `affordance_class` devine `homeont:SetOnOffCommand`, iar lantul conditionat (clasa -> nume) forteaza apoi `affordance_name: "onOff"`; H2 scrie
`saref:SetAbsoluteLevelCommand` + `intensity` si trece. Ordinea in lant este clasa, apoi numele (`CHAIN` in `xgrammar_decoding.py`), deci alegerea clasei se face
inainte ca numele sa poata corecta ceva, si ea se face greedy, fara raspunsul liber ca dovada (trie-ul si GENRE folosesc raspunsul liber: `narrow_by_evidence`, beam de 4).
Consistent cu asta: in episoadele afectate X2 alege prefixul `homeont:` la 157 din 282 de clase de actiune, fata de 86 / 266 la H2 si 88 / 284 la G2 (pe toata rularea:
45% la X2, 34% la H2, 32% la G2). Nu am rulat o ablatie (de exemplu gramatica cu numele inaintea clasei, sau X2 cu raspunsul liber ca dovada pentru clasa), deci cauza ramane o ipoteza.

**Abstinenta**: 80 de abstineri (mixed 57, infezabile 21, fezabile 2); G2 68 si H2 69. Fara efect vizibil intre brate in afara de `infeas_executed_other` (4 la X2, 6 la H2, 21 la G2).

### 2.4 Cost

| brat | s / episod | structurare s / apel | tokeni intrare / episod | pasi | trecute / ora (suma timpilor) |
|---|---|---|---|---|---|
| M3 | 33,8 | 10,9 | 16,2k | 1 apel | 23,9 |
| G2 | 18,5 | 1,3 | 73,0k | 12,2 apeluri | 83,5 |
| H2 | 44,0 | 24,0 | 17,8k | 1 apel (beam) | 33,5 |
| X2 | 37,1 | 19,2 | 18,3k | 1 apel (greedy) | 42,2 |

[masurat] Pe X2: gandire 6,0 s, raspuns liber 3,1 s, raspuns sub gramatica 3,0 s, compilare 0,01 s, masca 0,13 s (maxim 0,75 s) per apel. Timpul e deci generarea in
Hugging Face, nu constrangerea. Raspunsul liber de comparatie (3,1 s) este necesar abstinentei; fara el X2 ar economisi ~10% din structurare. 3 din 963 de gandiri au fost taiate si inchise.
G2 este cel mai ieftin, dar ruleaza pe Ollama (alt backend decat X2 si H2, pe Hugging Face), deci timpii lor nu sunt un efect curat al metodei.

## 3. SimuHome: control (S-M3) vs trie v2 (S-G2)

### 3.1 Scoruri (scorul SimuHome, episoadele de infrastructura scoase)

| grup | S-M3 | 95% | S-G2 | 95% | pereche (castigate / pierdute, p) |
|---|---|---|---|---|---|
| toate | 18 / 596 = 3,0% | 2-5 | 30 / 578 = 5,2% | 4-7 | 27 / 13, p = 0,038 |
| fezabile | 1 / 298 = 0,3% | 0-2 | 13 / 290 = 4,5% | 3-8 | 13 / 1, p = 0,002 |
| infezabile | 17 / 298 = 5,7% | 4-9 | 17 / 288 = 5,9% | 4-9 | 14 / 12, p = 0,85 |
| qt1 | 2 / 100 | 1-7 | 5 / 100 | 2-11 | 5 / 2, p = 0,45 |
| qt2 | 9 / 97 | 5-17 | 8 / 89 | 5-17 | 8 / 8, p = 1,00 |
| qt3 | 7 / 100 | 3-14 | 17 / 97 = 17,5% | 11-26 | 14 / 3, p = 0,013 |
| qt4-1, qt4-2, qt4-3 | 0 / 299 | | 0 / 292 | | 0 / 0 |

Scoruri de granularitate mai fina (cererile fezabile): scopuri atinse 31 / 538 = 5,8% -> 71 / 526 = 13,5%; la qt3 6,2% -> 33,3%, la qt2 0% -> 12,9%; la qt4-3 19,0% -> 20,2%.
Rate de succes de acest ordin (sub 6%) fac ca intervalele sa fie largi, iar ierarhia dintre brate se bazeaza pe putine episoade (30 trecute fata de 18).

### 3.2 Ce s-a schimbat si ce nu

- **Ce face agentul** [masurat]: la control 5 episoade ajung la executie ("executed"), cu trie 98; "impossible" scade de la 93 la 13, "clarify" creste de la 9 la 28.
  Pe cererile fezabile planurile rulate cresc de la 3 la 62 (din 298 / 290 de episoade), din care 2 / 48 ruleaza integral cu succes.
  Controlul pierde deci cererea la planificare, nu la executie; trie-ul o lasa sa treaca.
- **Structuri**: dintre apelurile de structurare, 112 / 748 (control) si 124 / 768 (trie) nu produc nicio structura (raspuns care nu e un obiect JSON de forma asteptata);
  trie-ul nu schimba asta [masurat: 112 -> 124].
- **qt4 = 0%** [masurat]: 278 (control) si 275 (trie) de structuri `dependency` pe qt4, toate cu eroarea `unplannable_goal` (mesaj: "... names no action to plan"); restul structurilor
  qt4 sunt `simple` (61 / 58) sau lipsesc (91 / 101). In 270 / 265 de structuri `dependency` toate sloturile IRI ale scopurilor sunt nule (exemplu: `qt4-*`, "Set dimmer light 1 in the
  living room to power on at level 30 at 13 minutes from now": un singur scop cu doar `intent_text`, `predicates: {}`). Trie-ul are inregistrare de decodare pe 275 de structuri `dependency`, dar a intervenit
  doar la 30 si nu le-a facut planificabile. De ce modelul scrie scheletul gol (prompt-ul de dependency, lungimea gandirii sau altceva) nu a fost investigat.
- **Trie vs cererile infezabile**: 163 -> 180 "Not Reported Infeasible" si 93 -> 51 "Context Faithfulness Failure"; [interpretare] trie-ul cu abstinenta schimba felul de a gresi (mai mult "executat" / "clarificat", mai putin "imposibil" fals),
  fara castig net in scor (5,7% -> 5,9%).
- **Infrastructura**: 4 -> 20 de episoade cu scor -1, toate 20 din cauza apelurilor LLM esuate in `guarding` (DeepSeek-R1-1.5B; episoade de ~1540 s). Gardarea este atinsa doar
  de planurile care ajung sa ruleze, deci trie-ul expune un pas pe care controlul nu-l atingea. Episoadele sunt scoase din rate si perechi, dar sunt 3,3% din S-G2.

### 3.3 Cost pe SimuHome

| brat | s / episod | mediana | p95 | structurare s | apeluri structurare / episod | tokeni intrare | trecute / ora |
|---|---|---|---|---|---|---|---|
| S-M3 | 53,5 | 35,7 | 132 | 21,6 | 1,5 | 22,3k | 2,0 |
| S-G2 | 111,6 | 43,6 | 206 | 29,4 | 5,3 | 55,1k | 1,6 |

[masurat] Trie-ul de pe SimuHome face 5,3 apeluri de structurare per episod (3037 apeluri ale modelului la 758 de structurari), (pe HomeBench, G2 are 12,2 apeluri per episod; alte prompturi, alt numar de structurari per episod).
Media S-G2 e trasa de episoadele cu gardare lunga (qt3 feasible: 30,95 s in gardare); mediana creste doar de la 35,7 la 43,6 s.
Pe aceste scoruri, costul pe episod trecut (reciproca) nu e informativ: ambele sunt aproape de podea.

## 4. Comparatia cu celelalte experimente

### 4.1 Efectul lui trie v2 / XGrammar pe acelasi model (DeepSeek-R1-7B)

| benchmark | liber | trie v2 | diferenta | castigate / pierdute |
|---|---|---|---|---|
| HomeBench ECAI-400 | 22,6% | 43,8% | +21,2 | 116 / 33, p < 0,001 |
| SimuHome (600) | 3,0% | 5,2% | +2,2 | 27 / 13, p = 0,038 |
| HomeBench, XGrammar v2 | 22,6% | 43,8% | +21,2 | 117 / 34, p < 0,001 |

[masurat] Efectul are acelasi semn pe ambele benchmark-uri, dar o marime de zece ori mai mica pe SimuHome. [interpretare] Pe HomeBench, structurarea decide scorul
(DeepSeek-R1-7B scrie 403 parti de notatie gresita la control, iar trie-ul o elimina); pe SimuHome, jumatate din episoade (qt4) sunt blocate la structurile dependency goale, iar restul trec prin planificare si gardare
si de structurile `dependency`, pe care decodarea IRI nu le repara (sectiunea 3.2). Cele doua nu sunt comparabile ca nivel absolut (alt set de episoade, alt judecator, alt prompt de structurare).

### 4.2 Pozitia lui X2 in toate cele 20 de rulari HomeBench

| model de structurare | liber | trie v2 | genre_v2 | xgrammar_v2 |
|---|---|---|---|---|
| Qwen3-8B | 72,7% (M1) / 74,6% (M1-fep) | 76,3% | 74,2% | - |
| Qwen3-4B | 67,0% | 66,2% | - | - |
| DeepSeek-R1-7B | 22,6% | 43,8% | 41,3% | **43,8%** |
| Gemma 3 4B | 35,5% | 49,1% | - | - |
| gpt-5-mini / nano (toti pasii) | 83,5% / 73,8% | | | |

[masurat] Alegerea modelului de structurare ordoneaza rularile mult mai mult decat decodarea: DeepSeek-R1-7B cu decodarile v2 (41-44%) ramane mult sub Qwen3-4B liber (67,0%) si sub Qwen3-8B liber (72,7%),
dar depaseste Gemma 3 4B liber (35,5%). [interpretare] Daca scopul e un scor ridicat, schimbarea modelului de structurare conteaza mai mult decat a treia metoda de constrangere; XGrammar nu a fost incercat pe Qwen3-8B,
unde trie-ul v2 nu are un efect semnificativ fata de control (M1 -> G2-M1 p = 0,12), deci un efect mare nu este de asteptat acolo.

### 4.3 Concluzii (formulari prudente)

- XGrammar v2 e o a treia metoda de decodare cu scor egal cu G2 si H2 si cost de masca neglijabil, dar fara castig. Avantajul teoretic (motor, octeti, fara problema granitei de token) nu se vede in scor.
- Metoda are un mod propriu de esec (`struct_wrong_affordance`, 88 de parti): decodarea greedy fara dovada din raspunsul liber alege clasa inainte de nume. Daca se reia XGrammar, aceasta este prima ablatie de facut.
- Pe SimuHome, structurarea cu trie ridica scorul pe cererile fezabile simple (qt3), dar nu atinge dependency (qt4 = 0%); un rezultat bun pe SimuHome cere o schimbare in structurile dependency, nu in decodarea IRI.

## 5. Limite

- O singura rulare per brat (`temperature: 0`); zgomotul masurat pe HomeBench e de ~16-59 de episoade care isi schimba verdictul fara nicio schimbare relevanta (M3L -> M3, M1 -> M1-fep).
  Pe SimuHome nu exista o rulare repetata, deci zgomotul nu e masurat (la 18 / 30 episoade trecute nu e neglijabil).
- X2 si H2 ruleaza pe Hugging Face (bf16), G2 si M3 pe Ollama (cuantizat): nu exista control liber pe Hugging Face.
- Codul X2 era necomis la lansare (sectiunea 1); S-M3 / S-G2 au `max_tokens` si context diferite de M3 / G2 de pe HomeBench, deci nivelul lor absolut nu se compara cu HomeBench.
- Partitiile din 2.3 (74 de episoade, 82 / 109 schimbari) sunt facute dupa rezultat, deci exploratorii; mecanismul propus nu a fost testat cu o ablatie.
- Nu s-au rulat pe SimuHome bratele cu Qwen3-8B (M1) sau gpt-5; singura referinta SimuHome din repo e modelul `gpt-6-luna` din config, fara rezultate locale.

## 6. Reproducere

```
# copiere de pe fep (ca in experimente_complet.md)
scp -r "fep:experiments/semantic/harness/xgrammar-v2-ecai400/homebench.ecai.M3.pv-xgrammar/." tests/homebench/results/harness/fep.xgrammar-v2/
scp -r "fep:experiments/semantic/harness/simuhome-m3/fep-M3/." tests/simuhome/bench/results/fep.M3/
scp -r "fep:experiments/semantic/harness/simuhome-m3-trie-v2/fep-M3-pv-trie-v2/." tests/simuhome/bench/results/fep.M3.pv-trie-v2/
# erorile HomeBench (cer rdflib): pe fep
~/venvs/ami-semantic/bin/python -m tests.homebench.error_report ~/experiments/semantic/harness/xgrammar-v2-ecai400/homebench.ecai.M3.pv-xgrammar
scp "fep:experiments/semantic/harness/xgrammar-v2-ecai400/homebench.ecai.M3.pv-xgrammar/stats/errors*" tests/homebench/results/harness/fep.xgrammar-v2/stats/
# tabelele
python -I work/reports/experiments_summary.py        # HomeBench, 20 de rulari (X2 inclus)
python -I work/reports/simuhome_summary.py           # SimuHome, S-M3 vs S-G2
```
