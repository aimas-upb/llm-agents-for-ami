# XGrammar ca a treia metoda de structurare conditionata: analiza paper-ului, comparatia cu trie si GENRE, prototip si test pe episoade HomeBench

Data: 2026-11-24. Autor: Coder. Surse: paperul XGrammar (arXiv 2411.15100 v3, MLSys 2025, citit integral, pdf descarcat), repo-ul
`mlc-ai/xgrammar` (clonat; pachetul PyPI 0.2.9, adica XGrammar-2: docs + blogul din mai 2026), codul din repo
(`iri_trie.py`, `genre_decoding.py`, `genre_server.py`, `goal_structuring_variants.py`), si masuratorile facute pentru acest raport
(`work/reports/xgrammar_bench.py`, rularile pe episoade de mai jos). Conventii ca in `structurare_explicat.md`: "slot" = un camp
al JSON-ului de structurare; "IRI" = numele cu prefix (`homeont:Foyer`); "episod" = o cerere din ECAI-400.

---

## 0. Pe scurt

1. **Ce este XGrammar.** Nu e o metoda noua de *ce* sa constrangi, ci un **motor** pentru pasul "la fiecare token, care tokeni din
   vocabular mai pastreaza textul in limbajul permis". Ia o gramatica independenta de context (CFG), o compileaza intr-un automat
   cu stiva si, pentru fiecare stare a automatului, tine un **cache al mastii de tokeni** (acceptati / respinsi indiferent de stiva
   vs. dependenti de context, verificati la rulare). Rezultatul: masca unui pas costa un lookup, nu o parcurgere a vocabularului.
2. **Face ceva diferit fata de trie si GENRE?** Mecanismul de baza e acelasi (o masca pe logits care tine prefixul intr-un limbaj).
   Diferentele sunt: (a) **limbajul** e o gramatica pentru *tot* raspunsul (forma JSON, ordinea cheilor, enum-urile, `null`,
   numele conditionate), nu un trie doar pentru valorile IRI plus un automat JSON scris de mana; (b) **motorul**: masca vine
   dintr-un automat precompilat, nu dintr-un mers in Python pe tokenizer; (c) tokenii sunt tratati la nivel de **octet**, deci
   problema "tokenul `",` inchide valoarea si pune virgula" (descrisa in `iri_trie.py`) nu mai apare: motorul trateaza granitele de token. Ce **nu** aduce: nimic semantic. Nu alege
   mai bine intre doua nume valide si nu stie ca un dispozitiv lipseste (vezi 5.3).
3. **Cum se foloseste la structurare.** Gramatica se construieste din casa (aceleasi randuri `iri_paths` pe care le folosesc trie
   si GENRE): lantul camera -> clasa dispozitivului -> numele dispozitivului -> clasa actiunii -> numele actiunii -> parametru
   este scris ca o gramatica in care fiecare valoare alege continuarea doar printre randurile care o contin. Gandirea ramane libera,
   raspunsul e decodat greedy sub gramatica. Rulează numai cu acces la logits (Hugging Face / vLLM / SGLang), nu pe Ollama.
4. **Prototip:** optiunea `decoding: xgrammar` (`utils/xgrammar_decoding.py` + modul in `genre_server.py` + varianta
   `homebench.ecai.M1-dsr15B.pv-xgrammar.yaml`, bratul "X"). Testat cu DeepSeek-R1-Distill-Qwen-1.5B pe GPU-ul local.
5. **Costul** (masurat, sectiunea 5.1): compilarea gramaticii unei case cu 377 de actiuni dureaza 0,2 s; un pas de decodare prin
   masca XGrammar 0,25-0,30 ms, contra 5-9 ms pentru mersul in Python al lui GENRE pe aceleasi tokeni. **O descoperire practica:** un
   mod de a scrie regula `string` (repetitie `strchar*`) facea fiecare pas din interiorul unui sir liber sa coste 50-250 ms (mers
   prin tot vocabularul); forma recursiva la dreapta, cea din gramatica JSON a XGrammar, costa 0,05 ms.

6. **Pe 10 episoade ECAI-400** (DeepSeek-1.5B, control liber pe acelasi server vs xgrammar): scor 2/10 la ambele; apeluri nepars. 3 din 18 la control, 1 din 17 la X
   (structura dependency, lasata pe JSON generic); gramatica a schimbat 57 de slot-uri in 14 din 17 apeluri, in mare parte notatie (`Store Room` -> `homeont:StoreRoom`),
   dar si inlocuiri gresite (perdea -> dezumidificator). **Concluzie: merge si e ieftina, dar nu repara problema semantica; fara abstinenta are modul de esec al lui G/H**
   (sectiunile 5.2-5.3). Nu e un rezultat de scor: n = 10, un rulaj.

---

## 1. Ce face metoda (paperul)

**Problema.** Decodarea constransa pune `-inf` pe logits-ul fiecarui token care ar rupe structura. Pentru o CFG, a decide cine
rupe structura inseamna a rula automatul cu stiva pe *fiecare* token din vocabular (128k la Llama-3.1) *la fiecare pas*, iar
stiva nu poate fi precalculata (e nemarginita) si un token are mai multe caractere, care pot trece peste granita unei reguli.

**Ideea.** Tokenii se impart, pentru o stare a automatului (nodul din varful stivei), in trei:
- *independenti de context, acceptati* si *independenti de context, respinsi*: validitatea se stie doar din nodul curent, deci se
  **precalculeaza** in "adaptive token mask cache" (se stocheaza doar multimea mai mica: la noduri "accept-heavy" lista respinsilor,
  la "reject-heavy" lista acceptatilor);
- *dependenti de context*: tokenul ajunge la sfarsitul regulii curente si ce ramane de potrivit depinde de stiva intreaga; sunt
  verificati la rulare. Sunt putini: **1134 din 128k (<1%)** pe gramatica JSON si Llama-3.1.

**Optimizarile** (tabelul 3 din paper, latenta pe pas pe CFG JSON): automat de baza 65,8 ms -> fuzionarea nodurilor 38,3 ms ->
**cache-ul mastii 0,154 ms (248x)** -> inline-area regulilor mici 0,035 ms -> **extinderea contextului** 0,018 ms. Extinderea
contextului precalculeaza, pentru fiecare regula, sufixele care pot urma dupa ea ("expanded suffix") si respinge din start
tokenii dependenti de context care nu se potrivesc (1134 -> 120 pe JSON, -90%). **Stiva persistenta** (un arbore de stive cu
varfuri comune) face ramificarea si rollback-ul ieftine; **suprapunerea CPU/GPU** ascunde calculul mastii in timpul inferentei.

**Rezultate raportate.** Masca per token sub 40 us (JSON schema / JSON CFG) si sub 200 us (XML, DSL Python); pana la 3x fata de
cel mai bun baseline pe JSON schema si peste 100x pe CFG; end-to-end pana la 80x in MLC-LLM/SGLang. Calitatea: 100% corectitudine
sintactica (apelare de functii 62% -> 100%, generare XML 80% -> 100%).

**XGrammar-2** (pachetul 0.2.9, blog mai 2026): "structural tag" (un DSL JSON pentru canal de gandire + apeluri de unelte, cu stiluri
gata pentru DeepSeek, Qwen3, GPT-OSS), tag-uri declansate (text liber pana apare un sir-declansator), cache intre gramatici (sub-structuri
refolosite), primitiva de repetitie (preprocesare constanta), API-uri de batch si decodare speculativa. Sursa: pagina din repo si blogul.

**Ce nu face (si paperul spune asta):** garanteaza *forma*, nu *continutul*. Tabelul 4 masoara corectitudinea sintactica, nu corectitudinea
raspunsului. Aici conteaza: structurarea esueaza mult pe continut (alegerea dispozitivului/actiunii), nu doar pe forma.

---

## 2. Comparatia cu metodele din repo

| | trie (G, `iri_trie.py`) | GENRE (H, `genre_decoding.py` + server) | XGrammar (X, prototip) |
|---|---|---|---|
| ce constrange | doar interiorul unei valori IRI (`SLOT_VOCABULARY`) | interiorul valorii IRI + un automat JSON scris de mana (`JsonPrefix`) + reguli v2 (`no_null`, `keys`, `may_end`) | **tot raspunsul**: forma JSON, ordinea cheilor, enum-urile, `null`, numele conditionate; o singura gramatica |
| conditionarea numelor | trie conditionat de ce a scris deja obiectul (`slot_values`) la fiecare pas; "evidenta" din slotul de dupa (`narrow_by_evidence`) | la fel, in `HomeRules.next_tokens` | **in gramatica**: o regula pentru fiecare multime de randuri inca posibile; o combinatie imposibila nu are continuare (nu exista "dead end" cu revenire la vocabularul plat) |
| unde ruleaza | Ollama (nu are logits): raspuns liber, apoi corectie dupa fapt, 1 apel/pas, top-20 | in-process (HF, GPU), masca pe tot vocabularul, beam search | in-process (HF), masca pe tot vocabularul, **greedy**; si pe vLLM/SGLang (backend XGrammar) |
| tokenizare | caractere; "problema tokenului de inchidere" (`",`) rezolvata cu un apel in plus | trie de caractere peste tokenii vocabularului (`TokenTrie`) | **octeti** in automat; granitele de token sunt tratate de motor |
| masca unui pas | un apel LLM (top-20) | mers in Python: decodeaza textul, regex, `JsonPrefix.of(text)` de la zero, `json_allowed` pe candidati | lookup in cache + verificarea catorva tokeni dependenti de context |
| modurile de esec cunoscute | `null` ca iesire, abstinenta (G2) | chei cu cratima (15 episoade), comentariu dupa `null`, `null` ca iesire ieftina pentru beam (H2) | cheile, `null` si sfarsitul sunt in gramatica: cheia cu cratima si comentariul dupa `null` nu sunt prefixe (testat); `null` ramane o alegere a modelului |
| abstinenta (dispozitiv absent) | `abstention.py` rescrie scopul | `abstention.overlay` din raspunsul liber | **nu e acoperita in prototip**; gramatica *poate* sa o exprime (sectiunea 5.3) |

**Concluzie la "face ceva diferit?"** Da si nu. Nu e o idee noua de constrangere: un trie *este* o gramatica regulata (limbaj finit), deci
GENRE e un caz particular. Ce e nou aici e **inginerie si acoperire**: (1) trei petice ale lui GENRE (automatul JSON, regula `keys`, regula
`may_end`/`no_null`), fiecare nascuta dintr-un esec observat pe fep, devin proprietati ale unui singur limbaj; (2) costul pe pas scade de
un ordin de marime sau doua; (3) tokenizarea la nivel de octet. Ce **nu** schimba: problema semantica a lui G/H. Cand modelul vrea un nume
care nu exista (sau un dispozitiv absent), masca il impinge catre cel mai probabil nume *valid*, adica de obicei cel mai apropiat; si
prima litera/token alege ramura (`homeont:` vs `saref:`), apoi restul e fortat (vezi exemplul 5.2). Gramatica nu repara asta.

---

## 3. Cum se foloseste la pasul de structurare

**Gramatica** (`utils/xgrammar_decoding.py`, fara dependenta de motor, testata separat):
1. *Forma:* cheile raspunsului simplu in ordinea din prompt (`SIMPLE_OUTPUT_GOAL`, aceeasi cu schema bratului B), spatii marginite
   (`[ \n]{0,3}`: un spatiu nemarginit lasa un model mic sa repete newline-uri pana la limita), enum-uri pentru campurile cu valori inchise.
2. *Numele conditionate:* randurile `iri_paths` (cate unul per actiune a unui dispozitiv) sunt arborele cailor valide. Dupa ce un slot e
   scris, gramatica continua in regula care contine doar randurile ce au acea valoare; `null` nu ingusteaza nimic (un scop incomplet
   lasa dispozitivul deschis si numeste totusi o actiune comuna). Regulile se partajeaza dupa multimea de randuri ramase (marimea
   creste cu numarul de stari distincte, nu cu numarul de cai).
3. *Alte structuri:* `{"goals": ...}` (dependenta) si `"goal_specificity": "ambiguous"` sunt acceptate ca JSON valid, fara nume
   constranse (ca in `decoding: free`). Cele doua inceputuri sunt disjuncte de cel al scopului simplu, deci modelul alege structura si
   gramatica numele. Optiunea nu are nevoie sa stie structura (semnatura axei `decoding` ramane neschimbata).

**Gandirea.** Modelul gandeste liber pana la `</think>` (ca in `genre_server.py`), apoi raspunsul e decodat greedy sub gramatica
printr-un procesor de logits HF. Alternativa nativa XGrammar-2: o singura gramatica / "structural tag" cu un bloc de gandire cu buget
(`reasoning[max_tokens=N] ::= ...`, `lazy`), care ar inlocui regula `close_thinking` a lui H2; nu e incercata in prototip.

**Unde ruleaza.** Are nevoie de logits: HF in-process (`genre_server.py`, cum e prototipul), sau vLLM / SGLang (au XGrammar ca backend si
accepta gramatica EBNF in cerere; nu am verificat aici cum se combina cu blocul de gandire, pe vLLM/SGLang trebuie citita documentatia fiecaruia). **Nu** pe Ollama (nu primeste o gramatica
pe un mesaj de asistent continuat, vezi `iri_trie.py`). Deci, ca H, pe fep sau pe GPU-ul local.

**Ce castiga fata de GENRE in acest pas:** cost mai mic pe pas (5.1), un singur loc in care se afla forma si numele, fara beam (greedy
e natural; H folosea beam si scorul pe secventa a dus la iesirea `null`, vezi `genre_decoding.py`), si posibilitatea unor bonusuri pe care
trie-ul nu le avea: *jump-forward* (cheile si punctuatia sunt fortate, `find_jump_forward_string` le da fara apel de model; HF `generate`
nu le foloseste, vLLM/SGLang da).

---

## 4. Prototipul

| fisier | rol |
|---|---|
| `ami_agents/agents/user_assistant/utils/xgrammar_decoding.py` | `goal_grammar(data)` -> text EBNF; fara torch, fara motor |
| `tests/simuhome/bench/genre_server.py` | cerere cu `xgrammar`: gandire libera, raspuns liber (comparatie), raspuns sub gramatica (`XGrammarMask`), gramatica compilata o data per casa; `--device` |
| `ami_agents/agents/user_assistant/utils/goal_structuring_variants.py` | optiunea `decoding: xgrammar` (clientul: trimite `data`, citeste inregistrarea serverului) |
| `tests/homebench/variants/homebench.ecai.M1-dsr15B.pv-xgrammar.yaml` | bratul X: M1-dsr15B cu structurarea servita de `genre_server.py` |
| `tests/unit/test_xgrammar_decoding.py` | 8 teste (constructorul, si ce accepta gramatica, cu matcherul XGrammar) |
| `work/reports/xgrammar_bench.py` | cele doua masuratori de cost din 5.1 |

Dependinta noua: `pip install xgrammar` (doar pentru server si pentru testele de motor; nu e in `requirements.txt`). Pe Windows nu exista
Triton, deci nucleul de masca `auto` nu merge: `XGrammarMask` alege `torch_native` cand Triton lipseste (`_mask_backend`).

Rulare (pe GPU-ul local, modelul din `deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B`):

```
python -m tests.simuhome.bench.genre_server --model-dir <dir> --answer-max 1024 --max-tokens 3072
conda run -n ami-agents python -m tests.simuhome.bench.run --suite homebench --episode hb1_feasible_seed_1085 \
    --variant tests/homebench/variants/homebench.ecai.M1-dsr15B.pv-xgrammar.yaml
```

---

## 5. Ce s-a masurat

### 5.1 Costul gramaticii si al mastii (`xgrammar_bench.py`, CPU, fara model)

Case sintetice de 2x2 pana la 13x10 (camere x dispozitive, 10-377 de randuri-actiune), tokenizerul DeepSeek (152k de tokeni), acelasi raspuns
valid reluat token cu token prin cele doua masti, cu scoruri aleatoare (se masoara doar masca):

| casa | randuri | reguli scrise | compilare XGrammar | masca XGrammar / pas | mersul GENRE / pas |
|---|---|---|---|---|---|
| 2x2 | 10 | 82 | 0,02 s | 0,25 ms | 5,2 ms |
| 5x5 | 70 | 385 | 0,05 s | 0,26 ms | 5,9 ms |
| 10x5 | 140 | 688 | 0,07 s | 0,26 ms | 5,9 ms |
| 13x4 | 143 | 741 | 0,08 s | 0,26 ms | 5,2 ms |
| 13x10 | 377 | 1809 | 0,21 s | 0,30 ms | 9,3 ms |

Marimea gramaticii creste liniar cu numarul de randuri, compilarea ramane sub 0,25 s si costul pe pas e (aproape) independent de casa. Pe
episoadele reale (5.2) compilarea totala a fost 0,2 s pentru 17 apeluri (gramatica se compileaza o data per casa).

**Doua rezerve.** (1) Masca XGrammar de 0,25 ms e cu nucleul `torch_native` pe CPU; in rularea reala, pe GPU, `torch_native` costa ~1,9 ms/pas (masca de
pe GPU, nu motorul), deci 1,57 ms/pas in medie. Nucleul `auto` (Triton/CUDA) nu a putut fi folosit pe Windows (Triton lipseste, CUDA cere `ninja`); pe fep,
unde e Linux, ar trebui sa coboare. Nu am masurat. (2) "Mersul GENRE" e masurat pe un raspuns de ~165 tokeni, deci costul lui creste cu lungimea raspunsului
(decodeaza textul de la zero la fiecare pas); pe raspunsuri lungi diferenta creste.

**Descoperire practica: forma regulii `string`.** Prima versiune a gramaticii scria sirul liber ca `"\"" strchar* "\""` (repetitie a unei reguli). Pasii din
interiorul unui sir costau 50-250 ms (un mers prin tot vocabularul: cache-ul mastii nu acopera aceasta forma), 17 din 165 de pasi, adica 4,2 s pe un raspuns. Forma recursiva
la dreapta, pe care o foloseste gramatica JSON din XGrammar (`string ::= "\"" strbody`, `strbody ::= "\"" | [^"\\...] strbody | "\\" strescape strbody`),
costa 0,05 ms. Acelasi limbaj, de 1000x mai ieftin. Gramatica JSON proprie a XGrammar are 0,05 ms maxim pe pas. Lectia: viteza paperului vine din
*cum e scrisa* gramatica, nu din orice gramatica; masura `xgrammar_bench.py strings` o reproduce.

### 5.2 Test pe episoade HomeBench (10 episoade ECAI-400, DeepSeek-R1-Distill-Qwen-1.5B, GPU local RTX 4070 SUPER)

Doua brate pe aceleasi 10 episoade (`--limit 2` din fiecare grup hb1 feasible/infeasible, hb2 feasible/mixed, hb3 feasible; `--benchmark tests/homebench/ecai400`), ambele cu
structurarea servita de `genre_server.py` din aceleasi ponderi HF: **control** (`homebench.ecai.M1-dsr15B.hf-free.yaml`, decodare libera) si **X**
(`...pv-xgrammar.yaml`). Restul pasilor (segmentare, planificare) pe Ollama, ca in M1-dsr15B. Scorul e cel determinist al harness-ului (`evaluate --no-judge`).
Comanda de rulare e in `xgrammar_analiza.md`, sectiunea 4; sumarul vine din `work/reports/xgrammar_episodes.py`.

| | control (liber, HF) | X (xgrammar) |
|---|---|---|
| apeluri de structurare / esuate (JSON nepars.) | 18 / **3** | 17 / **1** |
| episoade cu scor 1 (din 10) | 2 | 2 (aceleasi doua: hb1_feasible_seed_244, hb1_infeasible_seed_38) |
| episoade cu partea fezabila executata corect | 1 | 2 (+ unul cu o valoare gresita, dar actiunea a rulat) |
| timp server (suma): gandire / raspuns liber / raspuns xgrammar | – | 123 s / 70 s / 78 s (din care masca 6,0 s) |

**Ce se vede, cinstit:**
- **Nu se poate trage o concluzie de scor**: 10 episoade, un singur rulaj, un model de 1,5B; ambele brate au 2/10. Diferenta de o parte executata nu e semnificativa.
- **Forma:** 3 apeluri nepars. la control (doua incep ca un scop simplu si nu se pot parsa mai departe, cauza neexaminata: inregistrarea pastreaza doar primele 200 de caractere;
  unul e un bloc ```json cu o lista `goals`) vs 1 la X. Cel de la X este structura *dependency* (`{"goals": ...}`), lasata pe gramatica JSON generica: modelul a scris obiecte goale
  si chei repetate (`G1`, `G2`, `P1`, `G1`, ...), o bucla valida ca JSON dar neterminata. Deci **ramura generica nu e o rezolvare**, doar o evitare a unei constrangeri gresite; acolo
  gramatica ar trebui scrisa cum e cea simpla. Pe cele 16 apeluri de structura simpla, raspunsul sub gramatica s-a parsat de fiecare data.
- **Gramatica a schimbat 57 de slot-uri in 14 din 17 apeluri** fata de raspunsul liber *din aceeasi gandire* (sloturile: camera 13, clasa dispozitivului 13,
  parametrul 9, clasa actiunii 8, numele actiunii 8, numele dispozitivului 6). Majoritatea sunt **notatie** (`Store Room` -> `homeont:StoreRoom`, `Master Bedroom` ->
  `homeont:MasterBedroom`, `Light` -> `homeont:DimmableLight`): exact ce corecteaza si trie/GENRE (M3: 855 din 963 de goal-uri scriau clasa fara prefix).
- **Si inlocuiri semantice gresite, cum prezice analiza (sectiunea 2):** `WindowCoveringPosition` / `master_bedroom_curtain` -> `homeont:Dehumidifier` /
  `master_bedroom_dehumidifiers` (cererea era despre o perdea), `brightness` -> `color`, `swing` -> `onOff`, `aromatherapy` -> `onOff`, `volume` -> `playback`. Cand modelul scrie
  un nume care nu e al casei, masca il impinge spre un nume *valid*, adesea fara legatura. Acelasi mod de esec ca la G/H inaintea abstinentei (G2, H2).
- **Timp:** raspunsul sub gramatica a costat 78 s contra 70 s liber (+12%), cu masca 6,0 s din ele (nucleul `torch_native`, 1,57 ms/pas); gandirea (123 s) domina.

**Ce nu s-a rulat:** bratul trie v2 pe Ollama pe aceste episoade (rularea de control pe Ollama s-a blocat repetat pe un episod; nu e legat de XGrammar), GENRE pe aceleasi
episoade (serverul il suporta; nu l-am rulat), si nimic pe cele 400. Comparatia de cost cu GENRE e doar cea sintetica din 5.1.

### 5.3 Abstinenta: ce lipseste si cum s-ar face

Cele doua rezultate importante ale lucrarii pe fep sunt ca *inlocuirea unui dispozitiv absent cu cel mai apropiat* costa mult pe episoadele infezabile si ca abstinenta (G2/H2) o
repara. Prototipul nu o are, si 5.2 arata acelasi mod de esec. Doua cai, in ordinea efortului:
1. *Refolosirea `abstention.overlay`*: serverul are deja raspunsul liber al aceleiasi gandiri (`free_answer`); `overlay(free_text, answer_text, rows, vocab)` e functie pura, nu depinde de
   torch si e exact ce face `genre_v2`. Un `xgrammar_v2` ar fi cateva linii in `_xgrammar` + o optiune.
2. *In gramatica*: o a doua alternativa a scopului simplu in care toate sloturile IRI sunt `null` si `unmatched_device` e un sir. Modelul alege ramura din logits; gramatica o *permite*,
   nu o *impune*, deci nu garanteaza abstinenta (acelasi motiv pentru care `null` ca iesire nu a fost suficient pentru beam search).

---

## 6. Limite si pasii urmatori

- **Nu e un rezultat de scor.** 10 episoade nu spun daca X e mai bun sau mai prost decat G2/H2; spun ca merge cap-coada, ca forma iese corecta si ca modul de esec semantic e cel
  asteptat. Un rulaj pe cele 400 (sau macar pe un subset cu abstinenta) trebuie facut pe fep.
- **Pe fep:** instalat `xgrammar` in mediul serverului, variantele existente de sbatch (`GENRE_MODEL_DIR` etc.) merg cu `homebench.ecai.M1-dsr15B.pv-xgrammar.yaml` (sau o varianta
  `M3`/`M1` pe DeepSeek-7B / Qwen3-8B: `Qwen3` are alt sablon, vezi antetul `M1.pv-genre-v2.yaml`). Nucleul de masca `auto` ar trebui sa fie mai rapid decat `torch_native`. Cost: aceleasi
  ordine de marime ca H2 (gandirea domina), in jur de 25 s/apel pe 7B.
- **Dependency si ambiguous**: gramatica lor, cu aceeasi conditionare (predicatele cer randurile de proprietati). Fara asta, ~1% din goal-uri raman la JSON generic.
- **Abstinenta** (5.3), **gandirea in aceeasi gramatica** (bugetul `max_tokens`, `lazy` din XGrammar-2, in locul `close_thinking`), **jump-forward** (HF `generate` nu il foloseste; vLLM/SGLang da).
- **vLLM/SGLang** in loc de serverul HF: aceeasi gramatica EBNF, backend XGrammar, throughput real; ar scoate si dependenta de `genre_server.py`.

---

## 7. Ce s-a verificat si ce nu

Verificat in aceasta sesiune: paperul citit integral; repo-ul XGrammar clonat si API-ul folosit (EBNF, `GrammarMatcher`, `apply_token_bitmask_inplace`); gramatica compilata si interogata cu
matcherul (8 teste unitare, trec in mediul cu `xgrammar`; fara motor, testele de motor sunt sarite, cele ale constructorului trec); serverul pornit pe GPU si un episod rulat cap-coada; masuratorile din 5.1;
cele doua brate din 5.2. Suita `tests/unit` din mediul `ami-agents`: 1834 trec, 3 esueaza din motive care nu tin de aceasta schimbare (doua in `test_homebench_data.py`: numarari de conversie a datelor;
unul in `test_namespaces.py`: citire cp1252 pe Windows, trece cu `PYTHONUTF8=1`).
Nu s-a verificat: nucleul de masca Triton/CUDA, rularea pe Linux/fep, vLLM/SGLang, comportamentul pe 400 de episoade, GENRE pe aceleasi episoade, calitatea cu modele mai mari (7B/8B).
Notita de mediu: GPU-ul local are 12 GB; Ollama (`qwen3-8b-16k` + `ds-r1-1.5b-16k`) plus serverul HF nu incap impreuna fara swap, de aceea cele doua brate au rulat cu
structurarea pe serverul HF si fara modelul de structurare Ollama.
