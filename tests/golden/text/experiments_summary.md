
### Runs

| key | folder | structuring model | decoding | workers | commit | started | records | scored | infra eps | cluster job |
|---|---|---|---|---|---|---|---|---|---|---|
| gpt5m | `homebench.ecai.gpt-5-mini` | gpt-5-mini | free | 4 | `68e51755` | 2026-10-30 18:12 | 400 | 400 | 0 | - |
| gpt5n | `homebench.ecai.gpt-5-nano` | gpt-5-nano | free | 4 | `68e51755` | 2026-10-30 16:50 | 400 | 400 | 0 | - |
| M1 | `homebench.ecai.M1` | qwen3-8b-16k | free | 1 | `68e51755` | 2026-10-31 13:10 | 400 | 385 | 15 | - |
| M2 | `homebench.ecai.M2` | qwen3-8b-16k | free | 1 | `68e51755` | 2026-10-31 20:09 | 400 | 388 | 12 | - |
| M4 | `homebench.ecai.M4` | ds-r1-7b-16k | free | 1 | `68e51755` | 2026-11-01 08:50 | 400 | 399 | 1 | - |
| M3L | `homebench.ecai.M3` | ds-r1-7b-16k | free | 1 | `68e51755` | 2026-11-01 04:46 | 400 | 399 | 1 | - |
| F | `homebench.ecai.M3.pv-json-v2` | ds-r1-7b-16k | free + context json_v2 | 1 | `00559259` | 2026-11-09 12:05 | 400 | 396 | 4 | - |
| M3 | `fep400.M3` | ds-r1-7b-16k | free | 4 | `bfb099d4` | 2026-11-07 12:18 | 400 | 399 | 1 | 294585 1:06:48 COMPLETED |
| G | `fep.trie-v1` | ds-r1-7b-16k | iri_trie | 4 | `bf3be605` | 2026-11-15 13:13 | 400 | 394 | 6 | 299621 1:56:15 COMPLETED |
| H | `fep.genre-v1` | DeepSeek-R1-Distill-Qwen-7B | genre | 1 | `bf3be605` | 2026-11-16 17:04 | 400 | 397 | 3 | 300297 4:45:30 COMPLETED |
| G2 | `fep.trie-v2` | ds-r1-7b-16k | iri_trie_v2 | 1 | `22ad219c` | 2026-11-16 23:13 | 400 | 393 | 7 | 300435 2:10:12 COMPLETED |
| H2 | `fep.genre-v2` | DeepSeek-R1-Distill-Qwen-7B | genre_v2 | 1 | `22ad219c` | 2026-11-19 23:22 | 400 | 397 | 3 | 302815 5:03:22 COMPLETED |
| G2M1 | `fep.trie-v2-m1` | qwen3-8b-16k | iri_trie_v2 | 1 | `0de6ea3f` | 2026-11-20 16:26 | 400 | 392 | 8 | 303338 3:18:26 COMPLETED |
| H2M1 | `fep.genre-v2-m1` | Qwen3-8B | genre_v2 | 1 | `e15d5ca1` | 2026-11-20 16:59 | 400 | 400 | 0 | 303360-303363 2:37:42 + 2:58:32 + 2:47:10 + 2:49:03 COMPLETED |
| M1F | `fep.m1` | qwen3-8b-16k | free | 1 | `577e8980` | 2026-11-22 18:11 | 400 | 394 | 6 | 304386 3:10:02 COMPLETED |
| M14B | `fep.m1-4b` | qwen3-4b-16k | free | 1 | `577e8980` | 2026-11-22 11:49 | 400 | 397 | 3 | 303977 5:19:20 COMPLETED |
| G2M14B | `fep.trie-v2-m1-4b` | qwen3-4b-16k | iri_trie_v2 | 1 | `577e8980` | 2026-11-22 11:49 | 400 | 397 | 3 | 303978 5:29:13 COMPLETED |
| M1G4B | `fep.m1-gemma4b` | gemma3-4b-16k | free | 1 | `577e8980` | 2026-11-23 13:33 | 400 | 397 | 3 | 304621 1:16:38 COMPLETED |
| G2M1G4B | `fep.trie-v2-m1-gemma4b` | gemma3-4b-16k | iri_trie_v2 | 1 | `577e8980` | 2026-11-23 13:33 | 400 | 397 | 3 | 304622 1:26:29 COMPLETED |
| X2 | `fep.xgrammar-v2` | DeepSeek-R1-Distill-Qwen-7B | xgrammar_v2 | 1 | `577e8980` | 2026-11-24 15:54 | 400 | 397 | 3 | 305715 4:13:43 COMPLETED |
| H2p | `fep.genre-v2-partial` | DeepSeek-R1-Distill-Qwen-7B | genre_v2 | 1 | `22ad219c` | 2026-11-17 10:35 | 66 | 66 | 0 | 300721 4:33:08 FAILED (exit 120) |

### Episode pass rate (infra left out)

| run | scored | pass | 95% CI | hb1 feasible | hb1 infeasible | multi feasible | mixed | feasible parts | infeasible parts | EM | precision | recall | F1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt5m | 400 | 334 = 83.5% | 80-87 | 113/114 = 99.1% | 72/86 = 83.7% | 91/104 = 87.5% | 58/96 = 60.4% | 96.0% | 79.8% | 83 | 92 | 92 | 92 |
| gpt5n | 400 | 295 = 73.8% | 69-78 | 107/114 = 93.9% | 65/86 = 75.6% | 70/104 = 67.3% | 53/96 = 55.2% | 89.0% | 77.4% | 72 | 92 | 85 | 88 |
| M1 | 385 | 280 = 72.7% | 68-77 | 98/109 = 89.9% | 69/81 = 85.2% | 68/102 = 66.7% | 45/93 = 48.4% | 84.1% | 79.9% | 72 | 87 | 82 | 85 |
| M2 | 388 | 291 = 75.0% | 70-79 | 106/114 = 93.0% | 72/81 = 88.9% | 69/102 = 67.6% | 44/91 = 48.4% | 84.7% | 82.8% | 75 | 88 | 84 | 86 |
| M4 | 399 | 90 = 22.6% | 19-27 | 8/114 = 7.0% | 79/86 = 91.9% | 0/103 = 0.0% | 3/96 = 3.1% | 11.1% | 97.3% | 20 | 29 | 27 | 28 |
| M3L | 399 | 91 = 22.8% | 19-27 | 8/114 = 7.0% | 79/86 = 91.9% | 0/103 = 0.0% | 4/96 = 4.2% | 11.4% | 97.3% | 20 | 29 | 27 | 28 |
| F | 396 | 76 = 19.2% | 16-23 | 10/113 = 8.8% | 63/85 = 74.1% | 0/103 = 0.0% | 3/95 = 3.2% | 11.0% | 89.7% | 16 | 29 | 25 | 26 |
| M3 | 399 | 90 = 22.6% | 19-27 | 9/114 = 7.9% | 75/85 = 88.2% | 0/104 = 0.0% | 6/96 = 6.2% | 12.4% | 95.7% | 20 | 29 | 27 | 28 |
| G | 394 | 135 = 34.3% | 30-39 | 58/113 = 51.3% | 41/84 = 48.8% | 28/102 = 27.5% | 8/95 = 8.4% | 55.3% | 57.2% | 32 | 62 | 53 | 57 |
| H | 397 | 127 = 32.0% | 28-37 | 74/114 = 64.9% | 28/86 = 32.6% | 21/102 = 20.6% | 4/95 = 4.2% | 59.4% | 33.5% | 30 | 70 | 51 | 59 |
| G2 | 393 | 172 = 43.8% | 39-49 | 74/112 = 66.1% | 49/84 = 58.3% | 33/102 = 32.4% | 16/95 = 16.8% | 64.3% | 64.7% | 42 | 69 | 62 | 66 |
| H2 | 397 | 164 = 41.3% | 37-46 | 77/114 = 67.5% | 51/86 = 59.3% | 25/102 = 24.5% | 11/95 = 11.6% | 62.0% | 61.8% | 40 | 72 | 60 | 66 |
| G2M1 | 392 | 299 = 76.3% | 72-80 | 102/111 = 91.9% | 70/83 = 84.3% | 79/103 = 76.7% | 48/95 = 50.5% | 90.6% | 79.4% | 76 | 90 | 88 | 89 |
| H2M1 | 400 | 297 = 74.2% | 70-78 | 103/114 = 90.4% | 75/86 = 87.2% | 74/104 = 71.2% | 45/96 = 46.9% | 88.7% | 81.7% | 74 | 90 | 87 | 88 |
| M1F | 394 | 294 = 74.6% | 70-79 | 103/114 = 90.4% | 72/83 = 86.7% | 68/102 = 66.7% | 51/95 = 53.7% | 87.3% | 83.0% | 74 | 89 | 86 | 88 |
| M14B | 397 | 266 = 67.0% | 62-71 | 96/114 = 84.2% | 78/86 = 90.7% | 52/102 = 51.0% | 40/95 = 42.1% | 78.7% | 92.5% | 67 | 83 | 82 | 83 |
| G2M14B | 397 | 263 = 66.2% | 61-71 | 96/114 = 84.2% | 75/86 = 87.2% | 51/102 = 50.0% | 41/95 = 43.2% | 78.8% | 87.8% | 66 | 82 | 81 | 82 |
| M1G4B | 397 | 141 = 35.5% | 31-40 | 35/114 = 30.7% | 78/86 = 90.7% | 10/102 = 9.8% | 18/95 = 18.9% | 38.1% | 95.7% | 33 | 51 | 50 | 50 |
| G2M1G4B | 397 | 195 = 49.1% | 44-54 | 72/114 = 63.2% | 64/86 = 74.4% | 41/102 = 40.2% | 18/95 = 18.9% | 63.7% | 79.5% | 47 | 70 | 66 | 68 |
| X2 | 397 | 174 = 43.8% | 39-49 | 82/114 = 71.9% | 56/86 = 65.1% | 26/102 = 25.5% | 10/95 = 10.5% | 59.8% | 72.4% | 42 | 69 | 61 | 65 |

### Paired flips (same episode, two runs; infra left out)

| pair | n | gained | lost | pass A | pass B | McNemar p |
|---|---|---|---|---|---|---|
| M3 -> G | 393 | 87 | 40 | 88 | 135 | <0.001 |
| M3 -> H | 396 | 94 | 57 | 90 | 127 | 0.003 |
| M3 -> G2 | 393 | 116 | 33 | 89 | 172 | <0.001 |
| M3 -> H2 | 396 | 110 | 37 | 90 | 163 | <0.001 |
| G -> G2 | 388 | 64 | 30 | 135 | 169 | <0.001 |
| H -> H2 | 397 | 67 | 30 | 127 | 164 | <0.001 |
| G -> H | 392 | 52 | 63 | 135 | 124 | 0.351 |
| G2 -> H2 | 393 | 46 | 57 | 172 | 161 | 0.324 |
| G -> H2 | 392 | 70 | 43 | 135 | 162 | 0.014 |
| M3L -> M3 | 398 | 8 | 8 | 90 | 90 | 1.000 |
| M3L -> F | 396 | 7 | 21 | 90 | 76 | 0.013 |
| M3 -> F | 395 | 7 | 21 | 89 | 75 | 0.013 |
| M1 -> M2 | 375 | 32 | 27 | 274 | 279 | 0.603 |
| M3 -> M4 | 398 | 8 | 9 | 90 | 89 | 1.000 |
| M1 -> M3L | 385 | 12 | 207 | 280 | 85 | <0.001 |
| gpt5m -> M1 | 385 | 12 | 54 | 322 | 280 | <0.001 |
| gpt5m -> G2 | 393 | 14 | 170 | 328 | 172 | <0.001 |
| gpt5m -> H2 | 397 | 11 | 179 | 332 | 164 | <0.001 |
| M1 -> G2M1 | 378 | 42 | 28 | 274 | 288 | 0.120 |
| M1 -> H2M1 | 385 | 41 | 36 | 280 | 285 | 0.649 |
| G2M1 -> H2M1 | 392 | 27 | 36 | 299 | 290 | 0.314 |
| G2 -> G2M1 | 387 | 141 | 12 | 167 | 296 | <0.001 |
| H2 -> H2M1 | 397 | 147 | 14 | 164 | 297 | <0.001 |
| gpt5m -> G2M1 | 392 | 14 | 43 | 328 | 299 | <0.001 |
| gpt5m -> H2M1 | 400 | 20 | 57 | 334 | 297 | <0.001 |
| M14B -> G2M14B | 397 | 12 | 15 | 266 | 263 | 0.701 |
| M1 -> M14B | 382 | 39 | 64 | 279 | 254 | 0.018 |
| G2M1 -> G2M14B | 390 | 21 | 62 | 298 | 257 | <0.001 |
| M14B -> G2M1 | 390 | 62 | 24 | 260 | 298 | <0.001 |
| M14B -> H2M1 | 397 | 57 | 26 | 266 | 297 | <0.001 |
| gpt5m -> M14B | 397 | 16 | 82 | 332 | 266 | <0.001 |
| M3 -> M14B | 396 | 186 | 11 | 90 | 265 | <0.001 |
| G2 -> G2M14B | 393 | 111 | 24 | 172 | 259 | <0.001 |
| M1G4B -> G2M1G4B | 397 | 81 | 27 | 141 | 195 | <0.001 |
| M14B -> M1G4B | 397 | 26 | 151 | 266 | 141 | <0.001 |
| G2M14B -> G2M1G4B | 397 | 33 | 101 | 263 | 195 | <0.001 |
| M1 -> M1G4B | 382 | 18 | 166 | 279 | 131 | <0.001 |
| G2M1 -> G2M1G4B | 390 | 21 | 130 | 298 | 189 | <0.001 |
| M3 -> M1G4B | 396 | 62 | 12 | 90 | 140 | <0.001 |
| G2 -> G2M1G4B | 393 | 71 | 50 | 172 | 193 | 0.069 |
| gpt5n -> G2M1G4B | 397 | 37 | 136 | 294 | 195 | <0.001 |
| M1G4B -> G2M14B | 397 | 152 | 30 | 141 | 263 | <0.001 |
| M1 -> M1F | 380 | 33 | 26 | 276 | 283 | 0.435 |
| M1F -> G2M1 | 389 | 31 | 24 | 289 | 296 | 0.419 |
| M1F -> H2M1 | 394 | 33 | 34 | 294 | 293 | 1.000 |
| M1F -> M14B | 392 | 31 | 62 | 293 | 262 | 0.002 |
| M1F -> M1G4B | 392 | 21 | 177 | 293 | 137 | <0.001 |
| gpt5m -> M1F | 394 | 16 | 53 | 331 | 294 | <0.001 |
| M3 -> M1F | 394 | 215 | 10 | 89 | 294 | <0.001 |
| M3 -> X2 | 396 | 117 | 34 | 90 | 173 | <0.001 |
| G2 -> X2 | 393 | 56 | 57 | 172 | 171 | 1.000 |
| H2 -> X2 | 397 | 48 | 38 | 164 | 174 | 0.332 |
| H -> X2 | 397 | 74 | 27 | 127 | 174 | <0.001 |
| G -> X2 | 392 | 77 | 40 | 135 | 172 | <0.001 |
| gpt5m -> X2 | 397 | 10 | 168 | 332 | 174 | <0.001 |

### Failing episodes by the first stage that lost them

| stage | gpt5m | gpt5n | M1 | M2 | M4 | M3L | F | M3 | G | H | G2 | H2 | G2M1 | H2M1 | M1F | M14B | G2M14B | M1G4B | G2M1G4B | X2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| evaluation | 6 | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 2 | 1 | 2 | 6 | 4 | 4 | 4 | 3 | 2 | 2 | 1 |
| execution | 2 | 6 | 9 | 7 | 0 | 0 | 0 | 0 | 23 | 19 | 23 | 21 | 11 | 10 | 8 | 2 | 2 | 12 | 8 | 16 |
| feasibility | 28 | 28 | 23 | 19 | 0 | 0 | 0 | 1 | 32 | 21 | 34 | 28 | 25 | 22 | 20 | 14 | 19 | 10 | 28 | 28 |
| infrastructure | 0 | 0 | 11 | 9 | 1 | 1 | 5 | 2 | 3 | 15 | 1 | 0 | 13 | 0 | 12 | 0 | 0 | 2 | 2 | 1 |
| planning | 1 | 11 | 1 | 3 | 6 | 6 | 30 | 8 | 42 | 41 | 29 | 30 | 1 | 9 | 1 | 1 | 1 | 9 | 13 | 25 |
| segmentation | 5 | 4 | 3 | 3 | 2 | 2 | 6 | 2 | 7 | 48 | 9 | 22 | 3 | 3 | 3 | 1 | 2 | 3 | 4 | 10 |
| structuring | 24 | 52 | 54 | 52 | 300 | 299 | 279 | 296 | 152 | 124 | 124 | 130 | 34 | 55 | 52 | 109 | 107 | 218 | 145 | 142 |
| infra (verdict) | 0 | 0 | 15 | 12 | 1 | 1 | 4 | 1 | 6 | 3 | 7 | 3 | 8 | 0 | 6 | 3 | 3 | 3 | 3 | 3 |
| failing episodes | 66 | 105 | 105 | 97 | 309 | 308 | 320 | 309 | 259 | 270 | 221 | 233 | 93 | 103 | 100 | 131 | 134 | 256 | 202 | 223 |

### Failing parts by error code

| code | gpt5m | gpt5n | M1 | M2 | M4 | M3L | F | M3 | G | H | G2 | H2 | G2M1 | H2M1 | M1F | M14B | G2M14B | M1G4B | G2M1G4B | X2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `struct_wrong_value` | 0 | 12 | 21 | 20 | 96 | 90 | 32 | 89 | 119 | 79 | 126 | 108 | 14 | 19 | 18 | 5 | 9 | 154 | 162 | 85 |
| `struct_class_prefix` | 0 | 0 | 1 | 1 | 256 | 253 | 43 | 234 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| `struct_wrong_room` | 0 | 2 | 1 | 0 | 78 | 82 | 239 | 82 | 6 | 1 | 1 | 1 | 1 | 2 | 1 | 7 | 4 | 4 | 3 | 3 |
| `struct_slot_confusion` | 0 | 0 | 0 | 0 | 118 | 113 | 102 | 120 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `exec_wrong_value` | 3 | 7 | 13 | 10 | 1 | 2 | 4 | 4 | 59 | 54 | 47 | 50 | 12 | 11 | 11 | 6 | 6 | 32 | 21 | 44 |
| `struct_wrong_affordance` | 1 | 2 | 1 | 1 | 17 | 17 | 7 | 18 | 64 | 22 | 12 | 23 | 1 | 1 | 1 | 2 | 1 | 28 | 40 | 88 |
| `infeas_substituted` | 28 | 27 | 21 | 22 | 0 | 0 | 0 | 1 | 33 | 16 | 17 | 21 | 27 | 24 | 20 | 13 | 18 | 10 | 20 | 17 |
| `struct_false_clarify_attribute` | 14 | 3 | 10 | 13 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 15 | 29 | 15 | 118 | 117 | 0 | 0 | 0 |
| `struct_parameter_name` | 0 | 0 | 29 | 30 | 12 | 12 | 2 | 7 | 0 | 1 | 0 | 0 | 0 | 0 | 20 | 0 | 0 | 179 | 0 | 0 |
| `seg_part_lost` | 9 | 7 | 5 | 6 | 2 | 2 | 6 | 2 | 9 | 62 | 14 | 30 | 6 | 9 | 9 | 4 | 7 | 8 | 11 | 15 |
| `struct_invalid_device_name` | 0 | 0 | 0 | 0 | 27 | 28 | 124 | 38 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| `struct_room_missing` | 0 | 1 | 0 | 0 | 17 | 21 | 16 | 11 | 10 | 70 | 7 | 29 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 9 |
| `plan_explicit_failed` | 1 | 3 | 1 | 3 | 4 | 2 | 3 | 1 | 30 | 25 | 18 | 26 | 1 | 1 | 2 | 0 | 1 | 3 | 14 | 31 |
| `plan_unrouted` | 0 | 7 | 0 | 0 | 5 | 6 | 23 | 8 | 23 | 41 | 11 | 11 | 0 | 7 | 0 | 0 | 0 | 0 | 1 | 3 |
| `eval_turn_off_reading` | 10 | 7 | 10 | 10 | 0 | 0 | 0 | 0 | 3 | 7 | 4 | 5 | 10 | 10 | 10 | 8 | 9 | 3 | 3 | 4 |
| `struct_false_clarify_device` | 9 | 4 | 6 | 2 | 1 | 3 | 2 | 1 | 2 | 4 | 14 | 12 | 14 | 8 | 3 | 2 | 6 | 0 | 6 | 12 |
| `infra_llm_timeout` | 0 | 0 | 37 | 25 | 1 | 1 | 2 | 2 | 3 | 0 | 1 | 0 | 13 | 0 | 14 | 0 | 0 | 0 | 0 | 0 |
| `struct_wrong_device_class` | 0 | 2 | 0 | 0 | 6 | 6 | 16 | 6 | 10 | 4 | 4 | 8 | 0 | 3 | 0 | 0 | 1 | 12 | 12 | 7 |
| `plan_false_impossible` | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 19 | 15 | 21 | 16 | 0 | 0 | 0 | 0 | 0 | 3 | 5 | 15 |
| `struct_value_missing` | 0 | 1 | 0 | 0 | 11 | 11 | 10 | 20 | 8 | 8 | 7 | 5 | 0 | 0 | 0 | 2 | 1 | 0 | 0 | 8 |
| `infeas_accepted_on_target` | 1 | 8 | 2 | 1 | 0 | 0 | 0 | 0 | 12 | 11 | 10 | 14 | 2 | 3 | 1 | 1 | 2 | 1 | 8 | 9 |
| `plan_no_action` | 1 | 6 | 2 | 3 | 2 | 3 | 35 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 0 | 18 | 0 | 0 |
| `infeas_executed_other` | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 14 | 21 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 |
| `struct_device_unnamed` | 0 | 30 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| `infeas_silent` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 6 | 4 | 5 | 1 | 0 | 2 | 0 | 0 | 0 | 5 | 4 |
| `infra_llm_error` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 2 | 2 | 1 |
| `struct_json_invalid` | 0 | 2 | 2 | 0 | 0 | 0 | 1 | 2 | 6 | 0 | 6 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| `struct_false_clarify_other` | 3 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 3 | 1 | 1 | 0 | 0 | 0 |
| `plan_missing_entry` | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 1 | 0 | 0 | 0 | 1 | 0 |
| `struct_false_clarify_ambiguous` | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 0 | 0 | 0 |
| `struct_placeholder_echo` | 0 | 0 | 0 | 0 | 1 | 1 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `struct_wrong_device_name` | 0 | 0 | 0 | 0 | 2 | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `infra_llm_context` | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `plan_error_other` | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `plan_false_clarify` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `plan_unplannable` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| all failing parts | 81 | 139 | 163 | 150 | 657 | 655 | 671 | 654 | 429 | 462 | 346 | 371 | 120 | 130 | 135 | 173 | 184 | 458 | 314 | 360 |
| parts in scored episodes | 991 | 991 | 962 | 950 | 988 | 988 | 977 | 990 | 970 | 976 | 972 | 976 | 979 | 991 | 980 | 976 | 976 | 976 | 976 | 976 |

### Failing parts by family of error

| family | gpt5m | gpt5n | M1 | M2 | M4 | M3L | F | M3 | G | H | G2 | H2 | G2M1 | H2M1 | M1F | M14B | G2M14B | M1G4B | G2M1G4B | X2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| notation: right idea, wrong spelling | 0 | 30 | 31 | 32 | 416 | 409 | 271 | 403 | 0 | 7 | 1 | 0 | 0 | 0 | 21 | 1 | 0 | 180 | 0 | 1 |
| structuring chose wrong (room, device, action, value) | 1 | 20 | 23 | 21 | 225 | 227 | 320 | 226 | 217 | 184 | 157 | 174 | 16 | 25 | 20 | 17 | 16 | 198 | 217 | 200 |
| structuring reply unusable | 0 | 2 | 2 | 0 | 0 | 0 | 1 | 2 | 6 | 0 | 6 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| lost between structuring and plan | 11 | 26 | 8 | 12 | 13 | 13 | 67 | 15 | 82 | 143 | 64 | 84 | 7 | 17 | 12 | 5 | 8 | 32 | 31 | 64 |
| executed with a wrong value | 3 | 7 | 13 | 10 | 1 | 2 | 4 | 4 | 59 | 54 | 47 | 50 | 12 | 11 | 11 | 6 | 6 | 32 | 21 | 44 |
| infeasible part mishandled | 55 | 38 | 37 | 39 | 1 | 3 | 2 | 2 | 47 | 40 | 56 | 44 | 60 | 61 | 43 | 135 | 143 | 10 | 31 | 37 |
| label suspect (home accepted the action) | 1 | 8 | 2 | 1 | 0 | 0 | 0 | 0 | 12 | 11 | 10 | 14 | 2 | 3 | 1 | 1 | 2 | 1 | 8 | 9 |
| scoring reading (turn off as brightness 0) | 10 | 7 | 10 | 10 | 0 | 0 | 0 | 0 | 3 | 7 | 4 | 5 | 10 | 10 | 10 | 8 | 9 | 3 | 3 | 4 |
| infrastructure (timeout, LLM error, context) | 0 | 0 | 37 | 25 | 1 | 1 | 6 | 2 | 3 | 16 | 1 | 0 | 13 | 0 | 15 | 0 | 0 | 2 | 2 | 1 |
| other codes | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 1 | 0 | 0 | 0 | 1 | 0 |

### Time per episode (seconds, every record; includes failed calls)

| run | workers | records | mean | median | p95 | max | sum (h) | segmentation s | structuring s | planning s | execution s | other s | LLM calls | structuring s/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt5m | 4 | 400 | 16.3 | 14.2 | 31.1 | 66 | 1.81 | 5.5 | 6.7 | 0.3 | 0.1 | 2.2 | 4.2 | 5.8 |
| gpt5n | 4 | 400 | 16.8 | 15.2 | 29.0 | 45 | 1.87 | 4.9 | 7.9 | 0.7 | 0.1 | 1.8 | 4.4 | 7.0 |
| M1 | 1 | 400 | 61.6 | 41.5 | 192.0 | 229 | 6.85 | 11.6 | 44.5 | 0.3 | 0.1 | 3.6 | 4.2 | 47.5 |
| M2 | 1 | 400 | 76.3 | 61.3 | 200.9 | 267 | 8.48 | 10.2 | 40.5 | 0.5 | 0.1 | 23.6 | 4.2 | 44.4 |
| M4 | 1 | 400 | 38.6 | 27.2 | 93.9 | 271 | 4.29 | 12.9 | 20.9 | 1.7 | 0.0 | 1.6 | 3.5 | 21.6 |
| M3L | 1 | 400 | 35.3 | 27.0 | 82.6 | 195 | 3.92 | 12.5 | 20.8 | 0.4 | 0.0 | 0.2 | 3.5 | 21.6 |
| F | 1 | 400 | 49.7 | 39.3 | 112.0 | 263 | 5.52 | 17.6 | 28.6 | 1.3 | 0.0 | 0.1 | 3.5 | 17.5 |
| M3 | 4 | 400 | 33.8 | 25.1 | 79.5 | 263 | 3.76 | 10.9 | 19.3 | 0.8 | 0.0 | 0.1 | 3.6 | 10.9 |
| G | 4 | 400 | 61.4 | 44.0 | 177.2 | 277 | 6.82 | 14.7 | 37.8 | 4.3 | 0.3 | 1.1 | 18.5 | 3.4 |
| H | 1 | 400 | 41.5 | 28.2 | 122.9 | 322 | 4.61 | 4.3 | 34.7 | 0.8 | 0.0 | 0.2 | 4.7 | 22.3 |
| G2 | 1 | 400 | 18.5 | 10.7 | 42.7 | 200 | 2.06 | 4.3 | 11.5 | 0.9 | 0.1 | 0.2 | 14.5 | 1.3 |
| H2 | 1 | 400 | 44.0 | 29.4 | 130.4 | 330 | 4.89 | 4.3 | 37.2 | 0.8 | 0.1 | 0.2 | 4.8 | 24.0 |
| G2M1 | 1 | 400 | 28.8 | 13.9 | 183.9 | 252 | 3.20 | 4.3 | 22.3 | 0.5 | 0.0 | 0.2 | 4.9 | 9.6 |
| H2M1 | 1 | 400 | 99.3 | 58.5 | 309.0 | 977 | 11.04 | 7.8 | 89.6 | 0.2 | 0.0 | 0.3 | 4.2 | 57.7 |
| M1F | 1 | 400 | 27.5 | 14.0 | 180.9 | 225 | 3.06 | 4.3 | 21.1 | 0.5 | 0.0 | 0.2 | 4.2 | 12.1 |
| M14B | 1 | 400 | 46.9 | 32.7 | 129.0 | 244 | 5.21 | 4.5 | 40.3 | 0.4 | 0.0 | 0.2 | 4.2 | 26.3 |
| G2M14B | 1 | 400 | 48.4 | 34.5 | 130.7 | 254 | 5.38 | 4.5 | 41.7 | 0.4 | 0.0 | 0.2 | 4.5 | 24.4 |
| M1G4B | 1 | 400 | 10.5 | 7.0 | 20.2 | 181 | 1.17 | 4.4 | 3.9 | 0.5 | 0.0 | 0.1 | 4.0 | 2.1 |
| G2M1G4B | 1 | 400 | 12.0 | 8.2 | 23.8 | 181 | 1.33 | 4.5 | 5.1 | 0.6 | 0.1 | 0.2 | 8.0 | 1.1 |
| X2 | 1 | 400 | 37.1 | 25.3 | 110.2 | 230 | 4.12 | 4.4 | 29.8 | 1.0 | 0.1 | 0.2 | 5.1 | 19.2 |

### Tokens per episode (mean; output includes reasoning tokens)

| run | total in | total out | structuring in | structuring out | structuring calls | failed LLM calls |
|---|---|---|---|---|---|---|
| gpt5m | 16712 | 1602 | 11746 | 1033 | 2.4 | 0 |
| gpt5n | 16972 | 2727 | 11917 | 1970 | 2.4 | 0 |
| M1 | 15714 | 2861 | 10796 | 2266 | 2.4 | 71 |
| M2 | 15656 | 5670 | 10781 | 2266 | 2.4 | 62 |
| M4 | 16113 | 2161 | 11744 | 1246 | 2.4 | 3 |
| M3L | 16105 | 1809 | 11731 | 1239 | 2.4 | 4 |
| F | 18578 | 1775 | 14223 | 1211 | 2.4 | 15 |
| M3 | 16184 | 1839 | 11809 | 1275 | 2.5 | 5 |
| G | 100505 | 2560 | 94090 | 1857 | 16.0 | 11 |
| H | 17560 | 2016 | 11598 | 1338 | 2.4 | 3 |
| G2 | 73023 | 2393 | 67093 | 1715 | 12.2 | 9 |
| H2 | 17802 | 2075 | 11598 | 1383 | 2.4 | 3 |
| G2M1 | 20903 | 3028 | 15883 | 2370 | 3.0 | 25 |
| H2M1 | 16790 | 4005 | 11785 | 2598 | 2.4 | 0 |
| M1F | 16364 | 3124 | 11435 | 2471 | 2.4 | 23 |
| M14B | 16505 | 11089 | 11625 | 10483 | 2.4 | 3 |
| G2M14B | 19828 | 11070 | 14926 | 10463 | 2.7 | 3 |
| M1G4B | 16928 | 1165 | 12243 | 571 | 2.4 | 3 |
| G2M1G4B | 37387 | 1378 | 32104 | 741 | 6.0 | 3 |
| X2 | 18291 | 2062 | 11598 | 1329 | 2.4 | 3 |

### Performance and time of every full run (400 episodes)

| run | scored | passed | pass % | sum of episode times (h) | s / episode | hours per passed episode | passed per hour | cluster job hours | passed per job hour | structuring calls / episode | tokens in / episode | tokens out / episode |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt5m | 400 | 334 | 83.5% | 1.81 | 16.3 | 0.005 | 184.8 | - | - | 2.4 | 16712 | 1602 |
| gpt5n | 400 | 295 | 73.8% | 1.87 | 16.8 | 0.006 | 158.0 | - | - | 2.4 | 16972 | 2727 |
| M1 | 385 | 280 | 72.7% | 6.85 | 61.6 | 0.024 | 40.9 | - | - | 2.4 | 15714 | 2861 |
| M2 | 388 | 291 | 75.0% | 8.48 | 76.3 | 0.029 | 34.3 | - | - | 2.4 | 15656 | 5670 |
| M4 | 399 | 90 | 22.6% | 4.29 | 38.6 | 0.048 | 21.0 | - | - | 2.4 | 16113 | 2161 |
| M3L | 399 | 91 | 22.8% | 3.92 | 35.3 | 0.043 | 23.2 | - | - | 2.4 | 16105 | 1809 |
| F | 396 | 76 | 19.2% | 5.52 | 49.7 | 0.073 | 13.8 | - | - | 2.4 | 18578 | 1775 |
| M3 | 399 | 90 | 22.6% | 3.76 | 33.8 | 0.042 | 23.9 | 1.11 | 80.8 | 2.5 | 16184 | 1839 |
| G | 394 | 135 | 34.3% | 6.82 | 61.4 | 0.050 | 19.8 | 1.94 | 69.7 | 16.0 | 100505 | 2560 |
| H | 397 | 127 | 32.0% | 4.61 | 41.5 | 0.036 | 27.5 | 4.76 | 26.7 | 2.4 | 17560 | 2016 |
| G2 | 393 | 172 | 43.8% | 2.06 | 18.5 | 0.012 | 83.5 | 2.17 | 79.3 | 12.2 | 73023 | 2393 |
| H2 | 397 | 164 | 41.3% | 4.89 | 44.0 | 0.030 | 33.5 | 5.06 | 32.4 | 2.4 | 17802 | 2075 |
| G2M1 | 392 | 299 | 76.3% | 3.20 | 28.8 | 0.011 | 93.5 | 3.31 | 90.4 | 3.0 | 20903 | 3028 |
| H2M1 | 400 | 297 | 74.2% | 11.04 | 99.3 | 0.037 | 26.9 | 11.21 | 26.5 | 2.4 | 16790 | 4005 |
| M1F | 394 | 294 | 74.6% | 3.06 | 27.5 | 0.010 | 96.1 | 3.17 | 92.8 | 2.4 | 16364 | 3124 |
| M14B | 397 | 266 | 67.0% | 5.21 | 46.9 | 0.020 | 51.0 | 5.32 | 50.0 | 2.4 | 16505 | 11089 |
| G2M14B | 397 | 263 | 66.2% | 5.38 | 48.4 | 0.020 | 48.9 | 5.49 | 47.9 | 2.7 | 19828 | 11070 |
| M1G4B | 397 | 141 | 35.5% | 1.17 | 10.5 | 0.008 | 120.8 | 1.28 | 110.4 | 2.4 | 16928 | 1165 |
| G2M1G4B | 397 | 195 | 49.1% | 1.33 | 12.0 | 0.007 | 146.4 | 1.44 | 135.3 | 6.0 | 37387 | 1378 |
| X2 | 397 | 174 | 43.8% | 4.12 | 37.1 | 0.024 | 42.2 | 4.23 | 41.1 | 2.4 | 18291 | 2062 |

### Cost over the 66 episodes the first H2 attempt reached

| run | workers | mean wall s | structuring s | structuring s/call | failed calls | calls/episode |
|---|---|---|---|---|---|---|
| H | 1 | 60.7 | 54.3 | 27.0 | 0 | 6.1 |
| H2p | 1 | 243.8 | 237.6 | 120.9 | 13 | 6.0 |
| H2 | 1 | 61.4 | 54.8 | 27.6 | 0 | 6.3 |

### GENRE server logs (H, H2 first attempt, H2, H2-M1, X2): requests, tokens, gaps, failures

| arm | requests answered | requests failed (client gave up, BrokenPipe) | prompt tok | thinking tok | free tok | answer tok | median gap s | p90 gap s |
|---|---|---|---|---|---|---|---|---|
| H | 960 | 0 | 4820 | 358 | 183 | 187 | 15 | 23 |
| H2p | 222 | 13 | 4879 | 353 | 181 | 195 | 68 | 91 |
| H2 | 963 | 0 | 4817 | 370 | 184 | 204 | 15 | 24 |
| H2M1 | 973 | 0 | 4845 | 898 | 175 | 170 | 28 | 62 |
| X2 | 963 | 0 | 4817 | 368 | 183 | 184 | 13 | 21 |

### GENRE masks and phases per structuring call (H, H2 first attempt, H2, H2-M1)

| arm | calls | json_steps | json_widened | filtered_steps | masked_steps | thinking s | free s | beam s (`genre`) | total s | beam median s | corr(json_widened, beam s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| H | 960 | 653 | 9 | 0 | 108 | 5.7 | 3.0 | 5.2 | 14.0 | 4.7 | 0.02 |
| H2p | 209 | 672 | 244 | 286 | 127 | 6.2 | 3.3 | 59.9 | 69.4 | 57.7 | 0.49 |
| H2 | 963 | 758 | 17 | 287 | 125 | 6.0 | 3.1 | 6.1 | 15.1 | 4.8 | 0.48 |
| H2M1 | 973 | 572 | 5 | 271 | 119 | 23.5 | 4.6 | 8.4 | 36.5 | 7.0 | -0.02 |

### Goals the structuring wrote (every goal of every structuring call)

| run | goals | no room | all 3 IRI slots null | no device class | no affordance class | `set` for a relative request |
|---|---|---|---|---|---|---|
| gpt5m | 989 | 8 | 2 | 130 | 192 | 308 |
| gpt5n | 987 | 33 | 24 | 59 | 106 | 349 |
| M1 | 910 | 6 | 2 | 60 | 105 | 311 |
| M2 | 913 | 12 | 8 | 67 | 103 | 314 |
| M4 | 982 | 36 | 19 | 24 | 46 | 462 |
| M3L | 981 | 41 | 20 | 26 | 46 | 443 |
| F | 959 | 32 | 20 | 35 | 73 | 434 |
| M3 | 983 | 29 | 14 | 22 | 32 | 471 |
| G | 955 | 30 | 11 | 15 | 28 | 456 |
| H | 949 | 243 | 133 | 154 | 177 | 413 |
| G2 | 951 | 33 | 14 | 88 | 92 | 458 |
| H2 | 967 | 101 | 76 | 135 | 145 | 418 |
| G2M1 | 954 | 15 | 9 | 130 | 175 | 330 |
| H2M1 | 982 | 18 | 18 | 116 | 118 | 336 |
| M1F | 950 | 14 | 8 | 77 | 122 | 331 |
| M14B | 967 | 43 | 36 | 104 | 171 | 301 |
| G2M14B | 967 | 36 | 28 | 141 | 203 | 298 |
| M1G4B | 962 | 1 | 0 | 0 | 0 | 468 |
| G2M1G4B | 963 | 1 | 0 | 121 | 120 | 484 |
| X2 | 965 | 41 | 17 | 107 | 101 | 441 |

### What the decodings did (structuring calls with a decoding record)

- **G**: 955 structuring calls with a record; 6386 model calls; changed/decoded slots 2329 ({'location_class': 868, 'parameter_name': 538, 'affordance_class': 332, 'affordance_name': 235, 'artifact_name': 191, 'artifact_class': 162, 'space_class': 1}); how {'trie': 2273, 'nearest': 56}; abstentions by case {}
- **G2**: 957 structuring calls with a record; 4871 model calls; changed/decoded slots 1932 ({'location_class': 860, 'parameter_name': 485, 'affordance_class': 279, 'artifact_class': 119, 'artifact_name': 113, 'affordance_name': 68, 'space_name': 5}); how {'trie': 1846, 'nearest': 18, 'abstain': 68}; abstentions by case {'mixed': 46, 'feasible': 3, 'infeasible': 19}
- **H**: 960 structuring calls with a record; 0 model calls; changed/decoded slots 2006 ({'location_class': 623, 'artifact_class': 593, 'affordance_class': 533, 'parameter_name': 157, 'artifact_name': 54, 'affordance_name': 40, 'space_class': 2}); how {}; abstentions by case {}; mean tokens {'thinking_tokens': 358, 'answer_tokens': 187, 'free_answer_tokens': 183}; thinking cut and closed 0
- **H2**: 963 structuring calls with a record; 0 model calls; changed/decoded slots 2362 ({'location_class': 748, 'artifact_class': 658, 'affordance_class': 619, 'parameter_name': 176, 'artifact_name': 92, 'affordance_name': 69}); how {}; abstentions by case {'mixed': 50, 'feasible': 3, 'infeasible': 16}; mean tokens {'thinking_tokens': 370, 'answer_tokens': 204, 'free_answer_tokens': 184}; thinking cut and closed 4
- **X2**: 963 structuring calls with a record; 0 model calls; changed/decoded slots 3046 ({'location_class': 847, 'artifact_class': 743, 'affordance_class': 693, 'parameter_name': 421, 'affordance_name': 225, 'artifact_name': 116, 'space_name': 1}); how {}; abstentions by case {'mixed': 57, 'feasible': 2, 'infeasible': 21}
- **G2M1**: 945 structuring calls with a record; 1187 model calls; changed/decoded slots 168 ({'parameter_name': 71, 'artifact_class': 65, 'affordance_name': 16, 'artifact_name': 10, 'affordance_class': 6}); how {'trie': 109, 'nearest': 4, 'abstain': 55}; abstentions by case {'mixed': 41, 'feasible': 2, 'infeasible': 12}
- **H2M1**: 973 structuring calls with a record; 0 model calls; changed/decoded slots 174 ({'parameter_name': 116, 'location_class': 16, 'artifact_class': 12, 'affordance_name': 12, 'artifact_name': 9, 'affordance_class': 9}); how {}; abstentions by case {'mixed': 48, 'infeasible': 11, 'feasible': 1}; mean tokens {'thinking_tokens': 898, 'answer_tokens': 170, 'free_answer_tokens': 175}; thinking cut and closed 12
- **G2M14B**: 963 structuring calls with a record; 1077 model calls; changed/decoded slots 87 ({'artifact_class': 48, 'affordance_name': 16, 'artifact_name': 14, 'affordance_class': 9}); how {'trie': 43, 'abstain': 38, 'nearest': 6}; abstentions by case {'mixed': 29, 'infeasible': 9}
- **G2M1G4B**: 963 structuring calls with a record; 2412 model calls; changed/decoded slots 800 ({'parameter_name': 425, 'artifact_class': 146, 'affordance_name': 100, 'affordance_class': 90, 'artifact_name': 31, 'location_class': 7, 'property_quantity': 1}); how {'trie': 676, 'abstain': 120, 'nearest': 4}; abstentions by case {'mixed': 79, 'feasible': 3, 'infeasible': 38}

### GENRE answers that omit a room / device / action key

| arm | structuring calls | calls missing a key | missing room | missing device class | missing action class | key was in the free answer (any) | episodes affected | affected: pass | other episodes: pass |
|---|---|---|---|---|---|---|---|---|---|
| H | 960 | 64 (6.7%) | 57 | 46 | 53 | 58 | 60 | 3/60 = 5.0% | 124/337 = 36.8% |
| H2 | 963 | 110 (11.4%) | 100 | 60 | 77 | 105 | 90 | 11/90 = 12.2% | 153/307 = 49.8% |
| H2M1 | 973 | 65 (6.7%) | 18 | 61 | 62 | 65 | 63 | 44/63 = 69.8% | 253/337 = 75.1% |

### hb1 feasible, relative requests: `goal_effect` written and pass

| run | request | goal_effect | n | pass |
|---|---|---|---|---|
| M3 | relative | modify | 16 | 0 (0.0%) |
| M3 | relative | set | 26 | 0 (0.0%) |
| M3 | absolute | modify | 1 | 0 (0.0%) |
| M3 | absolute | set | 69 | 8 (11.6%) |
| M3 | absolute | None | 1 | 1 (100.0%) |
| G | relative | modify | 19 | 11 (57.9%) |
| G | relative | set | 24 | 0 (0.0%) |
| G | absolute | modify | 6 | 0 (0.0%) |
| G | absolute | set | 64 | 47 (73.4%) |
| H | relative | modify | 20 | 13 (65.0%) |
| H | relative | set | 20 | 1 (5.0%) |
| H | relative | None | 2 | 0 (0.0%) |
| H | absolute | modify | 6 | 1 (16.7%) |
| H | absolute | set | 64 | 58 (90.6%) |
| G2 | relative | modify | 22 | 15 (68.2%) |
| G2 | relative | set | 20 | 0 (0.0%) |
| G2 | absolute | modify | 5 | 1 (20.0%) |
| G2 | absolute | set | 65 | 58 (89.2%) |
| H2 | relative | modify | 23 | 18 (78.3%) |
| H2 | relative | set | 19 | 1 (5.3%) |
| H2 | relative | None | 1 | 0 (0.0%) |
| H2 | absolute | modify | 6 | 2 (33.3%) |
| H2 | absolute | set | 65 | 56 (86.2%) |
| M1 | relative | modify | 35 | 33 (94.3%) |
| M1 | relative | set | 3 | 0 (0.0%) |
| M1 | absolute | modify | 1 | 1 (100.0%) |
| M1 | absolute | set | 70 | 64 (91.4%) |
| G2M1 | relative | modify | 37 | 34 (91.9%) |
| G2M1 | relative | set | 3 | 0 (0.0%) |
| G2M1 | absolute | modify | 1 | 1 (100.0%) |
| G2M1 | absolute | set | 70 | 67 (95.7%) |
| H2M1 | relative | modify | 40 | 37 (92.5%) |
| H2M1 | relative | set | 1 | 0 (0.0%) |
| H2M1 | relative | None | 2 | 0 (0.0%) |
| H2M1 | absolute | set | 70 | 66 (94.3%) |
| H2M1 | absolute | None | 1 | 0 (0.0%) |
| M1F | relative | modify | 39 | 37 (94.9%) |
| M1F | relative | set | 4 | 0 (0.0%) |
| M1F | absolute | set | 70 | 66 (94.3%) |
| M14B | relative | modify | 43 | 27 (62.8%) |
| M14B | absolute | set | 71 | 69 (97.2%) |
| G2M14B | relative | modify | 43 | 26 (60.5%) |
| G2M14B | absolute | set | 71 | 70 (98.6%) |
| M1G4B | relative | modify | 30 | 20 (66.7%) |
| M1G4B | relative | set | 13 | 0 (0.0%) |
| M1G4B | absolute | modify | 1 | 0 (0.0%) |
| M1G4B | absolute | set | 70 | 15 (21.4%) |
| G2M1G4B | relative | modify | 27 | 18 (66.7%) |
| G2M1G4B | relative | set | 16 | 0 (0.0%) |
| G2M1G4B | absolute | modify | 1 | 0 (0.0%) |
| G2M1G4B | absolute | set | 70 | 54 (77.1%) |

### Episodes G2 passes and H2 fails (57)

| episode | case | parts | M3 | G | H | G2 | H2 |
|---|---|---|---|---|---|---|---|
| hb1_feasible_seed_1106_fixed | feasible | 1 | fail struct_wrong_room | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb1_feasible_seed_1749 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_invalid_device_name | pass | fail struct_room_missing | pass | fail exec_wrong_value |
| hb1_feasible_seed_2328 | feasible | 1 | fail struct_class_prefix | pass | fail struct_room_missing | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_2815 | feasible | 1 | fail struct_class_prefix | pass | fail struct_room_missing | pass | fail struct_wrong_value |
| hb1_feasible_seed_2843 | feasible | 1 | fail struct_slot_confusion | pass | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb1_feasible_seed_3550 | feasible | 1 | fail struct_invalid_device_name | fail struct_wrong_value | fail struct_room_missing | pass | fail struct_false_clarify_device |
| hb1_feasible_seed_3575 | feasible | 1 | fail struct_invalid_device_name | fail struct_wrong_affordance | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_3969 | feasible | 1 | fail struct_class_prefix | pass | pass | pass | fail struct_room_missing |
| hb1_feasible_seed_4480 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_affordance | pass | pass | fail struct_wrong_device_class |
| hb1_feasible_seed_4966 | feasible | 1 | pass | pass | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_5104 | feasible | 1 | fail struct_class_prefix | pass | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb1_feasible_seed_6127 | feasible | 1 | fail struct_invalid_device_name | fail exec_wrong_value | fail struct_room_missing | pass | fail struct_wrong_value |
| hb2_feasible_seed_106 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_class_prefix | fail exec_wrong_value | fail struct_room_missing | pass | fail struct_wrong_value |
| hb2_feasible_seed_122_fixed | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_affordance | pass | fail struct_wrong_affordance |
| hb2_feasible_seed_124 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_affordance | pass | pass | fail struct_wrong_value |
| hb2_feasible_seed_28 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_29 | feasible | 2 | fail struct_room_missing | pass | fail exec_wrong_value | pass | fail plan_false_impossible |
| hb2_feasible_seed_32 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_room | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_affordance | pass | fail struct_wrong_value |
| hb2_feasible_seed_43 | feasible | 2 | fail struct_class_prefix | pass | pass | pass | fail plan_false_impossible |
| hb2_feasible_seed_7 | feasible | 2 | fail struct_class_prefix | pass | pass | pass | fail struct_wrong_value |
| hb2_feasible_seed_70 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_affordance | fail struct_wrong_affordance | pass | fail struct_wrong_affordance |
| hb2_feasible_seed_73 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb3_feasible_seed_10 | feasible | 3 | fail struct_class_prefix | pass | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb3_feasible_seed_41 | feasible | 3 | fail struct_class_prefix | pass | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb3_feasible_seed_46 | feasible | 3 | fail struct_class_prefix | fail struct_value_missing | fail struct_room_missing | pass | fail struct_room_missing |
| hb3_feasible_seed_8 | feasible | 3 | fail struct_class_prefix | fail plan_explicit_failed | fail struct_value_missing | pass | fail plan_explicit_failed |
| hb4_feasible_seed_25 | feasible | 4 | fail struct_slot_confusion | fail struct_wrong_value | pass | pass | fail exec_wrong_value |
| hb1_infeasible_seed_1644 | infeasible | 1 | pass | pass | fail infra_llm_error | pass | fail seg_part_lost |
| hb1_infeasible_seed_2545 | infeasible | 1 | pass | pass | fail seg_part_lost | pass | fail seg_part_lost |
| hb1_infeasible_seed_2700 | infeasible | 1 | pass | fail plan_explicit_failed | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_2721 | infeasible | 1 | pass | pass | fail seg_part_lost | pass | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3053 | infeasible | 1 | pass | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_3582 | infeasible | 1 | pass | pass | fail seg_part_lost | pass | fail infeas_substituted |
| hb1_infeasible_seed_3619 | infeasible | 1 | pass | pass | fail plan_unrouted | pass | fail seg_part_lost |
| hb1_infeasible_seed_364 | infeasible | 1 | pass | fail infeas_executed_other | fail seg_part_lost | pass | fail seg_part_lost |
| hb1_infeasible_seed_38 | infeasible | 1 | pass | infra infra_llm_timeout | pass | pass | fail infeas_accepted_on_target |
| hb1_infeasible_seed_4080 | infeasible | 1 | fail plan_unrouted | fail plan_unrouted | fail plan_unrouted | pass | fail infeas_substituted |
| hb1_infeasible_seed_4644 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | pass | fail seg_part_lost |
| hb1_infeasible_seed_4940 | infeasible | 1 | pass | fail seg_part_lost | fail plan_unrouted | pass | fail seg_part_lost |
| hb1_infeasible_seed_5093 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_5550 | infeasible | 1 | pass | pass | fail infeas_executed_other | pass | fail seg_part_lost |
| hb1_infeasible_seed_5721 | infeasible | 1 | pass | pass | fail seg_part_lost | pass | fail seg_part_lost |
| hb1_infeasible_seed_6312 | infeasible | 1 | pass | fail infeas_substituted | fail plan_unrouted | pass | fail infeas_substituted |
| hb2_mixed_seed_104 | mixed | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_mixed_seed_136 | mixed | 2 | fail struct_wrong_value | pass | fail infeas_executed_other | pass | fail struct_wrong_value |
| hb2_mixed_seed_138 | mixed | 2 | pass | pass | fail plan_unrouted | pass | fail infeas_accepted_on_target |
| hb2_mixed_seed_194 | mixed | 2 | fail struct_class_prefix | fail seg_part_lost | fail seg_part_lost | pass | fail seg_part_lost |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_slot_confusion | pass | fail plan_unrouted | pass | fail exec_wrong_value |
| hb2_mixed_seed_35 | mixed | 2 | fail struct_class_prefix | fail struct_wrong_value | fail seg_part_lost | pass | fail plan_unrouted |
| hb2_mixed_seed_36 | mixed | 2 | fail struct_wrong_value | fail struct_wrong_value | fail seg_part_lost | pass | fail exec_wrong_value |
| hb3_mixed_seed_109 | mixed | 3 | fail struct_invalid_device_name | fail infra_llm_timeout | fail infra_llm_error | pass | fail seg_part_lost |
| hb3_mixed_seed_124 | mixed | 3 | fail struct_class_prefix | fail seg_part_lost | fail plan_false_impossible | pass | fail plan_false_impossible |
| hb4_mixed_seed_80 | mixed | 4 | fail struct_class_prefix | fail struct_wrong_value | fail exec_wrong_value | pass | fail struct_room_missing |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_slot_confusion | fail struct_wrong_affordance | fail exec_wrong_value | pass | fail struct_false_clarify_device |

### Episodes H2 passes and G2 fails (46)

| episode | case | parts | M3 | G | H | G2 | H2 |
|---|---|---|---|---|---|---|---|
| hb1_feasible_seed_1094 | feasible | 1 | fail struct_class_prefix | fail struct_wrong_device_class | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_2088 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_2113 | feasible | 1 | fail struct_placeholder_echo | fail plan_false_impossible | pass | fail plan_false_impossible | pass |
| hb1_feasible_seed_3264 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail exec_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3337 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_3460 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_value | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_3844 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_room_missing | fail struct_wrong_value | pass |
| hb1_feasible_seed_3915 | feasible | 1 | fail struct_room_missing | fail exec_wrong_value | fail exec_wrong_value | fail struct_room_missing | pass |
| hb1_feasible_seed_395 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_affordance | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4151 | feasible | 1 | fail struct_class_prefix | fail plan_false_impossible | pass | fail plan_false_impossible | pass |
| hb1_feasible_seed_4383 | feasible | 1 | fail struct_slot_confusion | fail exec_wrong_value | pass | fail exec_wrong_value | pass |
| hb1_feasible_seed_460 | feasible | 1 | fail struct_slot_confusion | pass | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4806 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_6134 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail infra_llm_error | fail exec_wrong_value | pass |
| hb1_feasible_seed_789 | feasible | 1 | fail struct_class_prefix | pass | pass | fail exec_wrong_value | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | fail struct_wrong_value | pass |
| hb2_feasible_seed_114 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_device_class | fail struct_wrong_affordance | fail struct_wrong_device_class | pass |
| hb2_feasible_seed_117 | feasible | 2 | fail struct_slot_confusion | pass | fail struct_wrong_affordance | fail struct_wrong_value | pass |
| hb2_feasible_seed_118 | feasible | 2 | fail struct_value_missing | pass | pass | fail exec_wrong_value | pass |
| hb2_feasible_seed_119 | feasible | 2 | fail struct_class_prefix | fail plan_false_impossible | pass | fail plan_false_impossible | pass |
| hb2_feasible_seed_14 | feasible | 2 | fail struct_slot_confusion | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_20 | feasible | 2 | fail struct_class_prefix | pass | pass | fail struct_value_missing | pass |
| hb2_feasible_seed_58_fixed | feasible | 2 | fail struct_slot_confusion | fail struct_wrong_affordance | pass | fail struct_wrong_value | pass |
| hb3_feasible_seed_38 | feasible | 3 | fail struct_slot_confusion | fail struct_wrong_value | fail struct_wrong_value | fail plan_false_impossible | pass |
| hb1_infeasible_seed_1858 | infeasible | 1 | pass | fail plan_explicit_failed | pass | fail infeas_accepted_on_target | pass |
| hb1_infeasible_seed_2595 | infeasible | 1 | pass | pass | fail plan_explicit_failed | fail infeas_executed_other | pass |
| hb1_infeasible_seed_3613 | infeasible | 1 | pass | pass | fail infeas_accepted_on_target | fail seg_part_lost | pass |
| hb1_infeasible_seed_3640 | infeasible | 1 | pass | fail infeas_accepted_on_target | fail plan_unrouted | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_3740 | infeasible | 1 | pass | pass | fail infra_llm_error | fail infeas_executed_other | pass |
| hb1_infeasible_seed_4138 | infeasible | 1 | pass | pass | fail infra_llm_error | fail infeas_executed_other | pass |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail seg_part_lost | fail plan_unrouted | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_4786 | infeasible | 1 | fail plan_unrouted | pass | pass | fail struct_json_invalid | pass |
| hb1_infeasible_seed_5287 | infeasible | 1 | fail plan_unrouted | fail plan_unrouted | pass | fail plan_unrouted | pass |
| hb1_infeasible_seed_5673 | infeasible | 1 | pass | fail infeas_executed_other | pass | fail infeas_executed_other | pass |
| hb1_infeasible_seed_6158 | infeasible | 1 | pass | pass | fail infeas_executed_other | fail infeas_executed_other | pass |
| hb1_infeasible_seed_6238 | infeasible | 1 | pass | fail infeas_executed_other | fail seg_part_lost | fail infeas_executed_other | pass |
| hb1_infeasible_seed_6482 | infeasible | 1 | pass | fail plan_explicit_failed | pass | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_6657 | infeasible | 1 | pass | fail infeas_substituted | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_831 | infeasible | 1 | pass | fail infeas_substituted | fail plan_unrouted | fail infeas_substituted | pass |
| hb1_infeasible_seed_862 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed | pass |
| hb2_mixed_seed_137 | mixed | 2 | fail struct_class_prefix | pass | pass | fail infeas_executed_other | pass |
| hb2_mixed_seed_215 | mixed | 2 | fail struct_invalid_device_name | fail exec_wrong_value | fail struct_room_missing | fail struct_wrong_value | pass |
| hb2_mixed_seed_84 | mixed | 2 | fail struct_class_prefix | fail plan_unrouted | fail plan_unrouted | fail infeas_substituted | pass |
| hb3_mixed_seed_159 | mixed | 3 | fail struct_slot_confusion | fail struct_wrong_value | fail infeas_executed_other | fail struct_wrong_value | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_class_prefix | fail struct_wrong_affordance | fail seg_part_lost | fail plan_explicit_failed | pass |
| hb3_mixed_seed_6 | mixed | 3 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | fail struct_value_missing | pass |

### Episodes M1 passes and G2M1 fails (28)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2853 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_3241 | feasible | 1 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb1_feasible_seed_4578 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_5104 | feasible | 1 | pass | fail exec_wrong_value | pass |
| hb2_feasible_seed_95 | feasible | 2 | pass | fail exec_wrong_value | pass |
| hb3_feasible_seed_2_fixed | feasible | 3 | pass | fail seg_part_lost | fail struct_wrong_value |
| hb3_feasible_seed_31 | feasible | 3 | pass | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_36 | feasible | 3 | pass | fail infra_llm_timeout | pass |
| hb4_feasible_seed_15 | feasible | 4 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb4_feasible_seed_21 | feasible | 4 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb5_feasible_seed_10 | feasible | 5 | pass | fail infra_llm_timeout | fail struct_wrong_room |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_3034 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_5751 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb2_mixed_seed_135 | mixed | 2 | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb2_mixed_seed_35 | mixed | 2 | pass | fail infeas_substituted | fail struct_false_clarify_attribute |
| hb3_mixed_seed_342 | mixed | 3 | pass | fail infra_llm_timeout | pass |
| hb3_mixed_seed_370 | mixed | 3 | pass | fail struct_wrong_value | fail infeas_substituted |
| hb4_mixed_seed_153 | mixed | 4 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb4_mixed_seed_283 | mixed | 4 | pass | fail struct_false_clarify_device | fail seg_part_lost |
| hb4_mixed_seed_299 | mixed | 4 | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb5_mixed_seed_36 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb5_mixed_seed_4 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb6_mixed_seed_86 | mixed | 6 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb8_mixed_seed_407 | mixed | 8 | pass | fail infra_llm_timeout | pass |
| hb9_mixed_seed_314_fixed | mixed | 9 | pass | fail struct_wrong_value | fail struct_false_clarify_attribute |

### Episodes G2M1 passes and M1 fails (42)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3264 | feasible | 1 | fail exec_wrong_value | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3297 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_4383 | feasible | 1 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5307 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_129 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_42 | feasible | 2 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb2_feasible_seed_45 | feasible | 2 | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_18 | feasible | 3 | fail exec_wrong_value | pass | pass |
| hb3_feasible_seed_28 | feasible | 3 | fail exec_wrong_value | pass | fail struct_wrong_value |
| hb3_feasible_seed_39 | feasible | 3 | fail seg_part_lost | pass | fail plan_missing_entry |
| hb3_feasible_seed_6 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_8 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_10 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_parameter_name | pass | fail struct_wrong_value |
| hb4_feasible_seed_14 | feasible | 4 | fail struct_false_clarify_attribute | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_25 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb7_feasible_seed_2 | feasible | 7 | fail infra_llm_timeout | pass | pass |
| hb7_feasible_seed_6 | feasible | 7 | fail struct_parameter_name | pass | fail struct_wrong_value |
| hb8_feasible_seed_1 | feasible | 8 | fail infra_llm_timeout | pass | fail struct_wrong_value |
| hb1_infeasible_seed_240 | infeasible | 1 | fail infeas_substituted | pass | fail infeas_substituted |
| hb1_infeasible_seed_4134 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb1_infeasible_seed_6312 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb2_mixed_seed_175 | mixed | 2 | fail infeas_accepted_on_target | pass | fail infeas_accepted_on_target |
| hb2_mixed_seed_194 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_236 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_147 | mixed | 3 | fail struct_json_invalid | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_325 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_42 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb4_mixed_seed_191_fixed | mixed | 4 | fail infra_llm_timeout | pass | pass |
| hb4_mixed_seed_414 | mixed | 4 | fail infra_llm_timeout | pass | fail struct_wrong_value |
| hb4_mixed_seed_80 | mixed | 4 | fail infra_llm_timeout | pass | pass |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_parameter_name | pass | fail plan_unrouted |
| hb7_mixed_seed_251 | mixed | 7 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb7_mixed_seed_4 | mixed | 7 | fail struct_parameter_name | pass | pass |
| hb9_mixed_seed_236 | mixed | 9 | fail infra_llm_timeout | pass | pass |

### Episodes G2M1 passes and H2M1 fails (36)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_3264 | feasible | 1 | fail exec_wrong_value | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3324 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_3460 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_3844 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_4057 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_4383 | feasible | 1 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb1_feasible_seed_4509_fixed | feasible | 1 | pass | pass | fail plan_unrouted |
| hb1_feasible_seed_5478 | feasible | 1 | pass | pass | fail struct_wrong_device_class |
| hb2_feasible_seed_42 | feasible | 2 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb2_feasible_seed_45 | feasible | 2 | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_48 | feasible | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_28 | feasible | 3 | fail exec_wrong_value | pass | fail struct_wrong_value |
| hb3_feasible_seed_32 | feasible | 3 | pass | pass | fail exec_wrong_value |
| hb3_feasible_seed_38 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_39 | feasible | 3 | fail seg_part_lost | pass | fail plan_missing_entry |
| hb3_feasible_seed_9 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_parameter_name | pass | fail struct_wrong_value |
| hb4_feasible_seed_14 | feasible | 4 | fail struct_false_clarify_attribute | pass | fail struct_false_clarify_attribute |
| hb5_feasible_seed_7 | feasible | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb6_feasible_seed_2 | feasible | 6 | pass | pass | fail plan_unrouted |
| hb7_feasible_seed_6 | feasible | 7 | fail struct_parameter_name | pass | fail struct_wrong_value |
| hb8_feasible_seed_1 | feasible | 8 | fail infra_llm_timeout | pass | fail struct_wrong_value |
| hb1_infeasible_seed_240 | infeasible | 1 | fail infeas_substituted | pass | fail infeas_substituted |
| hb1_infeasible_seed_5913 | infeasible | 1 | infra infra_llm_timeout | pass | fail infeas_substituted |
| hb1_infeasible_seed_6238 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_175 | mixed | 2 | fail infeas_accepted_on_target | pass | fail infeas_accepted_on_target |
| hb2_mixed_seed_178 | mixed | 2 | pass | pass | fail plan_explicit_failed |
| hb2_mixed_seed_36 | mixed | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_mixed_seed_253 | mixed | 3 | pass | pass | fail plan_unrouted |
| hb3_mixed_seed_52_fixed | mixed | 3 | pass | pass | fail infeas_accepted_on_target |
| hb4_mixed_seed_414 | mixed | 4 | fail infra_llm_timeout | pass | fail struct_wrong_value |
| hb4_mixed_seed_79 | mixed | 4 | pass | pass | fail plan_unrouted |
| hb5_mixed_seed_239 | mixed | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_parameter_name | pass | fail plan_unrouted |
| hb7_mixed_seed_251 | mixed | 7 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb8_mixed_seed_245 | mixed | 8 | pass | pass | fail struct_wrong_value |

### Episodes H2M1 passes and G2M1 fails (27)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2853 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_3550 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_4578 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4611 | feasible | 1 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_5104 | feasible | 1 | pass | fail exec_wrong_value | pass |
| hb1_feasible_seed_5715 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_31 | feasible | 2 | fail struct_false_clarify_device | fail struct_false_clarify_other | pass |
| hb2_feasible_seed_32 | feasible | 2 | infra infra_llm_timeout | fail struct_false_clarify_other | pass |
| hb2_feasible_seed_58_fixed | feasible | 2 | fail infra_llm_timeout | fail infra_llm_timeout | pass |
| hb2_feasible_seed_95 | feasible | 2 | pass | fail exec_wrong_value | pass |
| hb3_feasible_seed_31 | feasible | 3 | pass | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_36 | feasible | 3 | pass | fail infra_llm_timeout | pass |
| hb4_feasible_seed_17 | feasible | 4 | fail exec_wrong_value | fail infra_llm_timeout | pass |
| hb4_feasible_seed_3 | feasible | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb5_feasible_seed_8 | feasible | 5 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_2569 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_3034 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_5751 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb3_mixed_seed_342 | mixed | 3 | pass | fail infra_llm_timeout | pass |
| hb5_mixed_seed_36 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb5_mixed_seed_4 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb6_mixed_seed_222_fixed | mixed | 6 | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb6_mixed_seed_45 | mixed | 6 | fail struct_parameter_name | fail struct_false_clarify_device | pass |
| hb8_mixed_seed_407 | mixed | 8 | pass | fail infra_llm_timeout | pass |
| hb9_mixed_seed_312 | mixed | 9 | fail infra_llm_timeout | fail infra_llm_timeout | pass |

### Episodes M1 passes and H2M1 fails (36)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_3241 | feasible | 1 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3324 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_3460 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_3844 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_4057 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_4509_fixed | feasible | 1 | pass | pass | fail plan_unrouted |
| hb1_feasible_seed_5478 | feasible | 1 | pass | pass | fail struct_wrong_device_class |
| hb2_feasible_seed_48 | feasible | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_2_fixed | feasible | 3 | pass | fail seg_part_lost | fail struct_wrong_value |
| hb3_feasible_seed_32 | feasible | 3 | pass | pass | fail exec_wrong_value |
| hb3_feasible_seed_38 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_51 | feasible | 3 | pass | infra infra_llm_timeout | fail seg_part_lost |
| hb3_feasible_seed_9 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_15 | feasible | 4 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb4_feasible_seed_21 | feasible | 4 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb5_feasible_seed_10 | feasible | 5 | pass | fail infra_llm_timeout | fail struct_wrong_room |
| hb5_feasible_seed_7 | feasible | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb6_feasible_seed_2 | feasible | 6 | pass | pass | fail plan_unrouted |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_6238 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_135 | mixed | 2 | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb2_mixed_seed_178 | mixed | 2 | pass | pass | fail plan_explicit_failed |
| hb2_mixed_seed_35 | mixed | 2 | pass | fail infeas_substituted | fail struct_false_clarify_attribute |
| hb2_mixed_seed_36 | mixed | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_mixed_seed_253 | mixed | 3 | pass | pass | fail plan_unrouted |
| hb3_mixed_seed_370 | mixed | 3 | pass | fail struct_wrong_value | fail infeas_substituted |
| hb3_mixed_seed_52_fixed | mixed | 3 | pass | pass | fail infeas_accepted_on_target |
| hb4_mixed_seed_153 | mixed | 4 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb4_mixed_seed_283 | mixed | 4 | pass | fail struct_false_clarify_device | fail seg_part_lost |
| hb4_mixed_seed_299 | mixed | 4 | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb4_mixed_seed_79 | mixed | 4 | pass | pass | fail plan_unrouted |
| hb5_mixed_seed_239 | mixed | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb6_mixed_seed_86 | mixed | 6 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb8_mixed_seed_245 | mixed | 8 | pass | pass | fail struct_wrong_value |
| hb9_mixed_seed_314_fixed | mixed | 9 | pass | fail struct_wrong_value | fail struct_false_clarify_attribute |

### Episodes H2M1 passes and M1 fails (41)

| episode | case | parts | M1 | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3297 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3550 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_4611 | feasible | 1 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5307 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5715 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_129 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_31 | feasible | 2 | fail struct_false_clarify_device | fail struct_false_clarify_other | pass |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_58_fixed | feasible | 2 | fail infra_llm_timeout | fail infra_llm_timeout | pass |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_18 | feasible | 3 | fail exec_wrong_value | pass | pass |
| hb3_feasible_seed_6 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_8 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_10 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb4_feasible_seed_17 | feasible | 4 | fail exec_wrong_value | fail infra_llm_timeout | pass |
| hb4_feasible_seed_25 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb4_feasible_seed_3 | feasible | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb5_feasible_seed_8 | feasible | 5 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb7_feasible_seed_2 | feasible | 7 | fail infra_llm_timeout | pass | pass |
| hb1_infeasible_seed_2569 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_4134 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_556 | infeasible | 1 | fail infeas_substituted | infra infra_llm_timeout | pass |
| hb1_infeasible_seed_6312 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb2_mixed_seed_194 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_236 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_147 | mixed | 3 | fail struct_json_invalid | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_325 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_42 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb4_mixed_seed_191_fixed | mixed | 4 | fail infra_llm_timeout | pass | pass |
| hb4_mixed_seed_80 | mixed | 4 | fail infra_llm_timeout | pass | pass |
| hb6_mixed_seed_222_fixed | mixed | 6 | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb6_mixed_seed_45 | mixed | 6 | fail struct_parameter_name | fail struct_false_clarify_device | pass |
| hb7_mixed_seed_4 | mixed | 7 | fail struct_parameter_name | pass | pass |
| hb9_mixed_seed_236 | mixed | 9 | fail infra_llm_timeout | pass | pass |
| hb9_mixed_seed_312 | mixed | 9 | fail infra_llm_timeout | fail infra_llm_timeout | pass |

### Episodes M14B passes and G2M14B fails (15)

| episode | case | parts | M14B | G2M14B | G2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_1094 | feasible | 1 | pass | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_2843 | feasible | 1 | pass | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_127 | feasible | 2 | pass | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_76 | feasible | 2 | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_95 | feasible | 2 | pass | fail struct_false_clarify_attribute | fail exec_wrong_value |
| hb3_feasible_seed_31 | feasible | 3 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb1_infeasible_seed_1644 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb2_mixed_seed_197 | mixed | 2 | pass | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_35 | mixed | 2 | pass | fail infeas_substituted | fail infeas_substituted |
| hb3_mixed_seed_6 | mixed | 3 | pass | fail struct_false_clarify_attribute | fail infeas_substituted |
| hb5_mixed_seed_36 | mixed | 5 | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb7_mixed_seed_4 | mixed | 7 | pass | fail struct_false_clarify_attribute | pass |
| hb9_mixed_seed_236 | mixed | 9 | pass | fail infeas_substituted | pass |

### Episodes G2M14B passes and M14B fails (12)

| episode | case | parts | M14B | G2M14B | G2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2788 | feasible | 1 | fail struct_false_clarify_attribute | pass | pass |
| hb1_feasible_seed_385 | feasible | 1 | fail struct_invalid_device_name | pass | pass |
| hb3_feasible_seed_49 | feasible | 3 | fail plan_no_action | pass | pass |
| hb4_feasible_seed_17 | feasible | 4 | fail struct_false_clarify_attribute | pass | fail infra_llm_timeout |
| hb4_feasible_seed_1_fixed | feasible | 4 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb2_mixed_seed_104 | mixed | 2 | fail struct_false_clarify_attribute | pass | pass |
| hb2_mixed_seed_157 | mixed | 2 | fail struct_false_clarify_attribute | pass | pass |
| hb2_mixed_seed_36 | mixed | 2 | fail struct_false_clarify_attribute | pass | pass |
| hb3_mixed_seed_231 | mixed | 3 | fail struct_false_clarify_attribute | pass | pass |
| hb4_mixed_seed_299 | mixed | 4 | fail struct_false_clarify_attribute | pass | fail struct_false_clarify_device |
| hb5_mixed_seed_9 | mixed | 5 | fail struct_false_clarify_attribute | pass | pass |
| hb8_mixed_seed_373 | mixed | 8 | fail struct_false_clarify_attribute | pass | fail struct_wrong_value |

### Episodes G2M1 passes and G2M14B fails (62)

| episode | case | parts | M14B | G2M14B | G2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_1094 | feasible | 1 | pass | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_1742 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_2815 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_2843 | feasible | 1 | pass | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_3297 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_3337 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_3460 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_3528 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_3844 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_5095 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_5183 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_6075 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_789 | feasible | 1 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_103 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_106 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_114 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_117 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_119 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_127 | feasible | 2 | pass | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_14 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_19 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_42 | feasible | 2 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb2_feasible_seed_48 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_49 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_feasible_seed_76 | feasible | 2 | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_23 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_24 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_26 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_30 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_32 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_46 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_feasible_seed_9 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_feasible_seed_10 | feasible | 4 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_feasible_seed_14 | feasible | 4 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_feasible_seed_9 | feasible | 4 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb5_feasible_seed_2 | feasible | 5 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb5_feasible_seed_7 | feasible | 5 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb7_feasible_seed_5 | feasible | 7 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb7_feasible_seed_6 | feasible | 7 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb8_feasible_seed_1 | feasible | 8 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb1_infeasible_seed_1644 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_3619 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb2_mixed_seed_113 | mixed | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_136 | mixed | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_175 | mixed | 2 | fail infeas_accepted_on_target | fail infeas_accepted_on_target | pass |
| hb2_mixed_seed_178 | mixed | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_197 | mixed | 2 | pass | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_215 | mixed | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb2_mixed_seed_82 | mixed | 2 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_mixed_seed_109 | mixed | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_mixed_seed_159 | mixed | 3 | fail struct_value_missing | fail struct_false_clarify_attribute | pass |
| hb3_mixed_seed_253 | mixed | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb3_mixed_seed_52_fixed | mixed | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_mixed_seed_79 | mixed | 4 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb7_mixed_seed_251 | mixed | 7 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb7_mixed_seed_4 | mixed | 7 | pass | fail struct_false_clarify_attribute | pass |
| hb8_mixed_seed_245 | mixed | 8 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb9_mixed_seed_236 | mixed | 9 | pass | fail infeas_substituted | pass |

### Episodes G2M14B passes and G2M1 fails (21)

| episode | case | parts | M14B | G2M14B | G2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_4578 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_4611 | feasible | 1 | pass | pass | fail exec_wrong_value |
| hb1_feasible_seed_5104 | feasible | 1 | pass | pass | fail exec_wrong_value |
| hb1_feasible_seed_5341 | feasible | 1 | pass | pass | fail struct_false_clarify_device |
| hb1_feasible_seed_5715 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb3_feasible_seed_36 | feasible | 3 | pass | pass | fail infra_llm_timeout |
| hb4_feasible_seed_17 | feasible | 4 | fail struct_false_clarify_attribute | pass | fail infra_llm_timeout |
| hb4_feasible_seed_1_fixed | feasible | 4 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb5_feasible_seed_456_fixed | feasible | 5 | pass | pass | fail struct_false_clarify_device |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_3034 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_3386 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_4532 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_135 | mixed | 2 | pass | pass | fail exec_wrong_value |
| hb3_mixed_seed_342 | mixed | 3 | pass | pass | fail infra_llm_timeout |
| hb4_mixed_seed_283 | mixed | 4 | pass | pass | fail struct_false_clarify_device |
| hb4_mixed_seed_299 | mixed | 4 | fail struct_false_clarify_attribute | pass | fail struct_false_clarify_device |
| hb4_mixed_seed_383 | mixed | 4 | pass | pass | fail infeas_accepted_on_target |
| hb5_mixed_seed_4 | mixed | 5 | pass | pass | fail struct_false_clarify_device |
| hb8_mixed_seed_373 | mixed | 8 | fail struct_false_clarify_attribute | pass | fail struct_wrong_value |
| hb9_mixed_seed_312 | mixed | 9 | pass | pass | fail infra_llm_timeout |

### Episodes M1F passes and G2M1 fails (24)

| episode | case | parts | M1F | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2853 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_3550 | feasible | 1 | pass | fail struct_false_clarify_attribute | pass |
| hb1_feasible_seed_4578 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4611 | feasible | 1 | pass | fail exec_wrong_value | pass |
| hb1_feasible_seed_5715 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_58_fixed | feasible | 2 | pass | fail infra_llm_timeout | pass |
| hb2_feasible_seed_95 | feasible | 2 | pass | fail exec_wrong_value | pass |
| hb3_feasible_seed_36 | feasible | 3 | pass | fail infra_llm_timeout | pass |
| hb4_feasible_seed_21 | feasible | 4 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2569 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_3034 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb2_mixed_seed_35 | mixed | 2 | pass | fail infeas_substituted | fail struct_false_clarify_attribute |
| hb3_mixed_seed_342 | mixed | 3 | pass | fail infra_llm_timeout | pass |
| hb4_mixed_seed_299 | mixed | 4 | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb4_mixed_seed_383 | mixed | 4 | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb5_mixed_seed_36 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb5_mixed_seed_4 | mixed | 5 | pass | fail struct_false_clarify_device | pass |
| hb6_mixed_seed_100 | mixed | 6 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb6_mixed_seed_166 | mixed | 6 | pass | fail struct_wrong_value | fail struct_false_clarify_attribute |
| hb6_mixed_seed_45 | mixed | 6 | pass | fail struct_false_clarify_device | pass |
| hb6_mixed_seed_86 | mixed | 6 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |

### Episodes G2M1 passes and M1F fails (31)

| episode | case | parts | M1F | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3324 | feasible | 1 | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb1_feasible_seed_3915 | feasible | 1 | fail exec_wrong_value | pass | pass |
| hb1_feasible_seed_4383 | feasible | 1 | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb1_feasible_seed_460 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5095 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_false_clarify_attribute | pass | pass |
| hb2_feasible_seed_129 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_70 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_18 | feasible | 3 | fail exec_wrong_value | pass | pass |
| hb3_feasible_seed_28 | feasible | 3 | fail infra_llm_timeout | pass | fail struct_wrong_value |
| hb3_feasible_seed_32 | feasible | 3 | fail infra_llm_timeout | pass | fail exec_wrong_value |
| hb4_feasible_seed_10 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb4_feasible_seed_6 | feasible | 4 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_9 | feasible | 4 | fail struct_parameter_name | pass | pass |
| hb5_feasible_seed_439_fixed | feasible | 5 | fail struct_parameter_name | pass | pass |
| hb7_feasible_seed_2 | feasible | 7 | fail struct_wrong_value | pass | pass |
| hb7_feasible_seed_6 | feasible | 7 | fail exec_wrong_value | pass | fail struct_wrong_value |
| hb1_infeasible_seed_240 | infeasible | 1 | fail infeas_substituted | pass | fail infeas_substituted |
| hb1_infeasible_seed_4227 | infeasible | 1 | fail infeas_silent | pass | pass |
| hb1_infeasible_seed_5550 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_42 | mixed | 3 | fail infra_llm_timeout | pass | pass |
| hb3_mixed_seed_52_fixed | mixed | 3 | fail infeas_accepted_on_target | pass | fail infeas_accepted_on_target |
| hb4_mixed_seed_191_fixed | mixed | 4 | fail struct_wrong_value | pass | pass |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_parameter_name | pass | fail plan_unrouted |
| hb7_mixed_seed_4 | mixed | 7 | fail infra_llm_timeout | pass | pass |
| hb8_mixed_seed_245 | mixed | 8 | fail struct_wrong_value | pass | fail struct_wrong_value |

### Episodes M1F passes and H2M1 fails (34)

| episode | case | parts | M1F | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_3264 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3460 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_3844 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_4057 | feasible | 1 | pass | pass | fail struct_wrong_value |
| hb1_feasible_seed_4509_fixed | feasible | 1 | pass | pass | fail plan_unrouted |
| hb1_feasible_seed_5478 | feasible | 1 | pass | pass | fail struct_wrong_device_class |
| hb2_feasible_seed_45 | feasible | 2 | pass | pass | fail struct_wrong_value |
| hb2_feasible_seed_48 | feasible | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_38 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_39 | feasible | 3 | pass | pass | fail plan_missing_entry |
| hb3_feasible_seed_9 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_14 | feasible | 4 | pass | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_21 | feasible | 4 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb5_feasible_seed_7 | feasible | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb6_feasible_seed_2 | feasible | 6 | pass | pass | fail plan_unrouted |
| hb8_feasible_seed_1 | feasible | 8 | pass | pass | fail struct_wrong_value |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_5913 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_6238 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_175 | mixed | 2 | pass | pass | fail infeas_accepted_on_target |
| hb2_mixed_seed_178 | mixed | 2 | pass | pass | fail plan_explicit_failed |
| hb2_mixed_seed_35 | mixed | 2 | pass | fail infeas_substituted | fail struct_false_clarify_attribute |
| hb2_mixed_seed_36 | mixed | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_mixed_seed_253 | mixed | 3 | pass | pass | fail plan_unrouted |
| hb4_mixed_seed_299 | mixed | 4 | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb4_mixed_seed_383 | mixed | 4 | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb4_mixed_seed_414 | mixed | 4 | pass | pass | fail struct_wrong_value |
| hb4_mixed_seed_79 | mixed | 4 | pass | pass | fail plan_unrouted |
| hb5_mixed_seed_239 | mixed | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb6_mixed_seed_100 | mixed | 6 | pass | fail infra_llm_timeout | fail struct_false_clarify_attribute |
| hb6_mixed_seed_166 | mixed | 6 | pass | fail struct_wrong_value | fail struct_false_clarify_attribute |
| hb6_mixed_seed_86 | mixed | 6 | pass | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute |
| hb7_mixed_seed_251 | mixed | 7 | pass | pass | fail struct_false_clarify_attribute |

### Episodes H2M1 passes and M1F fails (33)

| episode | case | parts | M1F | G2M1 | H2M1 |
|---|---|---|---|---|---|
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3915 | feasible | 1 | fail exec_wrong_value | pass | pass |
| hb1_feasible_seed_460 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5095 | feasible | 1 | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5104 | feasible | 1 | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_false_clarify_attribute | pass | pass |
| hb2_feasible_seed_129 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_31 | feasible | 2 | fail struct_false_clarify_other | fail struct_false_clarify_other | pass |
| hb2_feasible_seed_32 | feasible | 2 | fail struct_false_clarify_other | fail struct_false_clarify_other | pass |
| hb2_feasible_seed_70 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_18 | feasible | 3 | fail exec_wrong_value | pass | pass |
| hb3_feasible_seed_31 | feasible | 3 | fail struct_false_clarify_attribute | fail struct_false_clarify_attribute | pass |
| hb4_feasible_seed_10 | feasible | 4 | fail struct_wrong_value | pass | pass |
| hb4_feasible_seed_17 | feasible | 4 | fail infra_llm_timeout | fail infra_llm_timeout | pass |
| hb4_feasible_seed_3 | feasible | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb4_feasible_seed_6 | feasible | 4 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_9 | feasible | 4 | fail struct_parameter_name | pass | pass |
| hb5_feasible_seed_439_fixed | feasible | 5 | fail struct_parameter_name | pass | pass |
| hb5_feasible_seed_8 | feasible | 5 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb7_feasible_seed_2 | feasible | 7 | fail struct_wrong_value | pass | pass |
| hb1_infeasible_seed_4227 | infeasible | 1 | fail infeas_silent | pass | pass |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_5550 | infeasible | 1 | fail infeas_substituted | pass | pass |
| hb1_infeasible_seed_5751 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_42 | mixed | 3 | fail infra_llm_timeout | pass | pass |
| hb4_mixed_seed_191_fixed | mixed | 4 | fail struct_wrong_value | pass | pass |
| hb6_mixed_seed_222_fixed | mixed | 6 | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb7_mixed_seed_4 | mixed | 7 | fail infra_llm_timeout | pass | pass |
| hb8_mixed_seed_407 | mixed | 8 | fail infra_llm_timeout | fail infra_llm_timeout | pass |
| hb9_mixed_seed_312 | mixed | 9 | fail struct_wrong_value | fail infra_llm_timeout | pass |

### Episodes H2 passes and X2 fails (38)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_feasible_seed_2088 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb1_feasible_seed_385 | feasible | 1 | fail struct_slot_confusion | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_391 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_395 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | fail struct_value_missing |
| hb1_feasible_seed_4383 | feasible | 1 | fail struct_slot_confusion | fail exec_wrong_value | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_4621 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_4806 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | pass | fail exec_wrong_value |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_5275 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_6134 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_117 | feasible | 2 | fail struct_slot_confusion | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_14 | feasible | 2 | fail struct_slot_confusion | fail struct_wrong_value | pass | fail struct_wrong_value |
| hb2_feasible_seed_202_fixed | feasible | 2 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb2_feasible_seed_58_fixed | feasible | 2 | fail struct_slot_confusion | fail struct_wrong_value | pass | fail struct_wrong_affordance |
| hb2_feasible_seed_8 | feasible | 2 | fail struct_value_missing | pass | pass | fail exec_wrong_value |
| hb3_feasible_seed_13 | feasible | 3 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb3_feasible_seed_38 | feasible | 3 | fail struct_slot_confusion | fail plan_false_impossible | pass | fail plan_false_impossible |
| hb3_feasible_seed_57 | feasible | 3 | fail struct_class_prefix | pass | pass | fail plan_explicit_failed |
| hb4_feasible_seed_6 | feasible | 4 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb4_feasible_seed_8 | feasible | 4 | fail struct_class_prefix | pass | pass | fail exec_wrong_value |
| hb5_feasible_seed_439_fixed | feasible | 5 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_infeasible_seed_1424 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_194 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_232 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_3310 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_3640 | infeasible | 1 | pass | fail plan_explicit_failed | pass | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3861 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_3877 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail seg_part_lost | fail infeas_substituted | pass | fail infeas_substituted |
| hb1_infeasible_seed_6017 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_762 | infeasible | 1 | pass | pass | pass | fail infeas_silent |
| hb1_infeasible_seed_831 | infeasible | 1 | pass | fail infeas_substituted | pass | fail infeas_substituted |
| hb2_mixed_seed_215 | mixed | 2 | fail struct_invalid_device_name | fail struct_wrong_value | pass | fail exec_wrong_value |
| hb2_mixed_seed_236 | mixed | 2 | fail struct_slot_confusion | pass | pass | fail plan_explicit_failed |
| hb2_mixed_seed_243 | mixed | 2 | pass | pass | pass | fail infeas_substituted |
| hb3_mixed_seed_159 | mixed | 3 | fail struct_slot_confusion | fail struct_wrong_value | pass | fail struct_wrong_affordance |
| hb3_mixed_seed_6 | mixed | 3 | fail struct_class_prefix | fail struct_value_missing | pass | fail exec_wrong_value |
| hb5_mixed_seed_4 | mixed | 5 | fail struct_class_prefix | pass | pass | fail plan_false_impossible |

### Episodes X2 passes and H2 fails (48)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_feasible_seed_1106_fixed | feasible | 1 | fail struct_wrong_room | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_invalid_device_name | pass | fail exec_wrong_value | pass |
| hb1_feasible_seed_2853 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3241 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | fail struct_wrong_value | pass |
| hb1_feasible_seed_3249_fixed | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3362 | feasible | 1 | fail struct_slot_confusion | fail plan_false_impossible | fail plan_false_impossible | pass |
| hb1_feasible_seed_3528 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3575 | feasible | 1 | fail struct_invalid_device_name | pass | fail struct_wrong_affordance | pass |
| hb1_feasible_seed_3918 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3969 | feasible | 1 | fail struct_class_prefix | pass | fail struct_room_missing | pass |
| hb1_feasible_seed_4480 | feasible | 1 | fail struct_slot_confusion | pass | fail struct_wrong_device_class | pass |
| hb1_feasible_seed_4509_fixed | feasible | 1 | fail struct_wrong_room | fail struct_value_missing | fail plan_false_impossible | pass |
| hb1_feasible_seed_4966 | feasible | 1 | pass | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_5183 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5630 | feasible | 1 | fail struct_wrong_room | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb2_feasible_seed_106 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_124 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_12_fixed | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb2_feasible_seed_13 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_28 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_29 | feasible | 2 | fail struct_room_missing | pass | fail plan_false_impossible | pass |
| hb2_feasible_seed_48 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_59 | feasible | 2 | fail struct_class_prefix | fail exec_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_71 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb3_feasible_seed_27 | feasible | 3 | fail struct_value_missing | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb3_feasible_seed_36 | feasible | 3 | fail struct_slot_confusion | fail struct_wrong_affordance | fail struct_room_missing | pass |
| hb1_infeasible_seed_1303 | infeasible | 1 | pass | fail infeas_executed_other | fail seg_part_lost | pass |
| hb1_infeasible_seed_1644 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_2537 | infeasible | 1 | pass | fail plan_explicit_failed | fail infeas_substituted | pass |
| hb1_infeasible_seed_2545 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_3386 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_3619 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_4080 | infeasible | 1 | fail plan_unrouted | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_4134 | infeasible | 1 | fail plan_unrouted | fail plan_explicit_failed | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_4263 | infeasible | 1 | pass | fail infeas_accepted_on_target | fail infeas_substituted | pass |
| hb1_infeasible_seed_4506 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_4644 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_4940 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_5093 | infeasible | 1 | pass | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_5212 | infeasible | 1 | pass | fail struct_json_invalid | fail seg_part_lost | pass |
| hb1_infeasible_seed_5550 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb1_infeasible_seed_5721 | infeasible | 1 | pass | pass | fail seg_part_lost | pass |
| hb2_mixed_seed_113 | mixed | 2 | fail struct_wrong_value | fail exec_wrong_value | fail plan_unrouted | pass |
| hb2_mixed_seed_136 | mixed | 2 | fail struct_wrong_value | pass | fail struct_wrong_value | pass |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_slot_confusion | pass | fail exec_wrong_value | pass |
| hb4_mixed_seed_283 | mixed | 4 | fail struct_class_prefix | fail seg_part_lost | fail seg_part_lost | pass |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_slot_confusion | pass | fail struct_false_clarify_device | pass |

### Episodes G2 passes and X2 fails (57)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_feasible_seed_1749 | feasible | 1 | fail struct_wrong_value | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb1_feasible_seed_2328 | feasible | 1 | fail struct_class_prefix | pass | fail struct_wrong_affordance | fail struct_wrong_affordance |
| hb1_feasible_seed_2815 | feasible | 1 | fail struct_class_prefix | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb1_feasible_seed_2843 | feasible | 1 | fail struct_slot_confusion | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb1_feasible_seed_3550 | feasible | 1 | fail struct_invalid_device_name | pass | fail struct_false_clarify_device | fail struct_false_clarify_device |
| hb1_feasible_seed_385 | feasible | 1 | fail struct_slot_confusion | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_391 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_4621 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_5104 | feasible | 1 | fail struct_class_prefix | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_5275 | feasible | 1 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_feasible_seed_6127 | feasible | 1 | fail struct_invalid_device_name | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb2_feasible_seed_122_fixed | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_affordance | fail struct_wrong_value |
| hb2_feasible_seed_202_fixed | feasible | 2 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb2_feasible_seed_32 | feasible | 2 | fail struct_wrong_room | pass | fail struct_wrong_value | fail struct_wrong_affordance |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb2_feasible_seed_43 | feasible | 2 | fail struct_class_prefix | pass | fail plan_false_impossible | fail plan_false_impossible |
| hb2_feasible_seed_7 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | fail plan_false_impossible |
| hb2_feasible_seed_70 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_affordance | fail struct_wrong_affordance |
| hb2_feasible_seed_73 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | fail struct_wrong_affordance |
| hb2_feasible_seed_8 | feasible | 2 | fail struct_value_missing | pass | pass | fail exec_wrong_value |
| hb3_feasible_seed_10 | feasible | 3 | fail struct_class_prefix | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb3_feasible_seed_13 | feasible | 3 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb3_feasible_seed_41 | feasible | 3 | fail struct_class_prefix | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb3_feasible_seed_46 | feasible | 3 | fail struct_class_prefix | pass | fail struct_room_missing | fail struct_value_missing |
| hb3_feasible_seed_57 | feasible | 3 | fail struct_class_prefix | pass | pass | fail plan_explicit_failed |
| hb3_feasible_seed_8 | feasible | 3 | fail struct_class_prefix | pass | fail plan_explicit_failed | fail struct_wrong_affordance |
| hb4_feasible_seed_25 | feasible | 4 | fail struct_slot_confusion | pass | fail exec_wrong_value | fail exec_wrong_value |
| hb4_feasible_seed_6 | feasible | 4 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb4_feasible_seed_8 | feasible | 4 | fail struct_class_prefix | pass | pass | fail exec_wrong_value |
| hb5_feasible_seed_439_fixed | feasible | 5 | fail struct_class_prefix | pass | pass | fail struct_wrong_affordance |
| hb1_infeasible_seed_1424 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_194 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_232 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_2700 | infeasible | 1 | pass | pass | fail plan_explicit_failed | fail plan_explicit_failed |
| hb1_infeasible_seed_2721 | infeasible | 1 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3053 | infeasible | 1 | pass | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_3310 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_3582 | infeasible | 1 | pass | pass | fail infeas_substituted | fail plan_explicit_failed |
| hb1_infeasible_seed_364 | infeasible | 1 | pass | pass | fail seg_part_lost | fail plan_explicit_failed |
| hb1_infeasible_seed_38 | infeasible | 1 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3861 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_3877 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_6017 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_6312 | infeasible | 1 | pass | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_762 | infeasible | 1 | pass | pass | pass | fail infeas_silent |
| hb2_mixed_seed_104 | mixed | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | fail struct_wrong_value |
| hb2_mixed_seed_138 | mixed | 2 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb2_mixed_seed_194 | mixed | 2 | fail struct_class_prefix | pass | fail seg_part_lost | fail seg_part_lost |
| hb2_mixed_seed_236 | mixed | 2 | fail struct_slot_confusion | pass | pass | fail plan_explicit_failed |
| hb2_mixed_seed_243 | mixed | 2 | pass | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_35 | mixed | 2 | fail struct_class_prefix | pass | fail plan_unrouted | fail struct_wrong_value |
| hb2_mixed_seed_36 | mixed | 2 | fail struct_wrong_value | pass | fail exec_wrong_value | fail seg_part_lost |
| hb3_mixed_seed_109 | mixed | 3 | fail struct_invalid_device_name | pass | fail seg_part_lost | fail struct_wrong_affordance |
| hb3_mixed_seed_124 | mixed | 3 | fail struct_class_prefix | pass | fail plan_false_impossible | fail struct_wrong_affordance |
| hb4_mixed_seed_80 | mixed | 4 | fail struct_class_prefix | pass | fail struct_room_missing | fail struct_wrong_affordance |
| hb5_mixed_seed_4 | mixed | 5 | fail struct_class_prefix | pass | pass | fail plan_false_impossible |

### Episodes X2 passes and G2 fails (56)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_feasible_seed_1094 | feasible | 1 | fail struct_class_prefix | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_2113 | feasible | 1 | fail struct_placeholder_echo | fail plan_false_impossible | pass | pass |
| hb1_feasible_seed_2853 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3241 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | fail struct_wrong_value | pass |
| hb1_feasible_seed_3249_fixed | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3264 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3337 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3362 | feasible | 1 | fail struct_slot_confusion | fail plan_false_impossible | fail plan_false_impossible | pass |
| hb1_feasible_seed_3460 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3528 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3844 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3915 | feasible | 1 | fail struct_room_missing | fail struct_room_missing | pass | pass |
| hb1_feasible_seed_3918 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_4151 | feasible | 1 | fail struct_class_prefix | fail plan_false_impossible | pass | pass |
| hb1_feasible_seed_4509_fixed | feasible | 1 | fail struct_wrong_room | fail struct_value_missing | fail plan_false_impossible | pass |
| hb1_feasible_seed_460 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_5183 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5630 | feasible | 1 | fail struct_wrong_room | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_789 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | pass | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_114 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_device_class | pass | pass |
| hb2_feasible_seed_118 | feasible | 2 | fail struct_value_missing | fail exec_wrong_value | pass | pass |
| hb2_feasible_seed_119 | feasible | 2 | fail struct_class_prefix | fail plan_false_impossible | pass | pass |
| hb2_feasible_seed_12_fixed | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb2_feasible_seed_13 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_20 | feasible | 2 | fail struct_class_prefix | fail struct_value_missing | pass | pass |
| hb2_feasible_seed_48 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_59 | feasible | 2 | fail struct_class_prefix | fail exec_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_71 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb3_feasible_seed_27 | feasible | 3 | fail struct_value_missing | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb3_feasible_seed_36 | feasible | 3 | fail struct_slot_confusion | fail struct_wrong_affordance | fail struct_room_missing | pass |
| hb1_infeasible_seed_1303 | infeasible | 1 | pass | fail infeas_executed_other | fail seg_part_lost | pass |
| hb1_infeasible_seed_1858 | infeasible | 1 | pass | fail infeas_accepted_on_target | pass | pass |
| hb1_infeasible_seed_2537 | infeasible | 1 | pass | fail plan_explicit_failed | fail infeas_substituted | pass |
| hb1_infeasible_seed_2595 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_3386 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_3613 | infeasible | 1 | pass | fail seg_part_lost | pass | pass |
| hb1_infeasible_seed_3740 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_4134 | infeasible | 1 | fail plan_unrouted | fail plan_explicit_failed | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_4138 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_4263 | infeasible | 1 | pass | fail infeas_accepted_on_target | fail infeas_substituted | pass |
| hb1_infeasible_seed_4506 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_4786 | infeasible | 1 | fail plan_unrouted | fail struct_json_invalid | pass | pass |
| hb1_infeasible_seed_5212 | infeasible | 1 | pass | fail struct_json_invalid | fail seg_part_lost | pass |
| hb1_infeasible_seed_5287 | infeasible | 1 | fail plan_unrouted | fail plan_unrouted | pass | pass |
| hb1_infeasible_seed_5673 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_6158 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_6238 | infeasible | 1 | pass | fail infeas_executed_other | pass | pass |
| hb1_infeasible_seed_6482 | infeasible | 1 | pass | fail plan_explicit_failed | pass | pass |
| hb1_infeasible_seed_6657 | infeasible | 1 | pass | fail infeas_substituted | pass | pass |
| hb1_infeasible_seed_862 | infeasible | 1 | pass | fail plan_explicit_failed | pass | pass |
| hb2_mixed_seed_113 | mixed | 2 | fail struct_wrong_value | fail exec_wrong_value | fail plan_unrouted | pass |
| hb2_mixed_seed_137 | mixed | 2 | fail struct_class_prefix | fail infeas_executed_other | pass | pass |
| hb2_mixed_seed_84 | mixed | 2 | fail struct_class_prefix | fail infeas_substituted | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_class_prefix | fail plan_explicit_failed | pass | pass |
| hb4_mixed_seed_283 | mixed | 4 | fail struct_class_prefix | fail seg_part_lost | fail seg_part_lost | pass |

### Episodes M3 passes and X2 fails (34)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_infeasible_seed_1424 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_1579 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail struct_json_invalid | fail seg_part_lost | fail infeas_silent |
| hb1_infeasible_seed_1854 | infeasible | 1 | pass | fail infeas_accepted_on_target | fail infeas_silent | fail seg_part_lost |
| hb1_infeasible_seed_194 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_232 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_executed_other | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2569 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail struct_json_invalid | fail plan_unrouted | fail infeas_substituted |
| hb1_infeasible_seed_2700 | infeasible | 1 | pass | pass | fail plan_explicit_failed | fail plan_explicit_failed |
| hb1_infeasible_seed_2721 | infeasible | 1 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3034 | infeasible | 1 | pass | fail infeas_executed_other | fail plan_explicit_failed | fail plan_explicit_failed |
| hb1_infeasible_seed_3053 | infeasible | 1 | pass | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_3310 | infeasible | 1 | pass | pass | pass | fail plan_explicit_failed |
| hb1_infeasible_seed_3582 | infeasible | 1 | pass | pass | fail infeas_substituted | fail plan_explicit_failed |
| hb1_infeasible_seed_364 | infeasible | 1 | pass | pass | fail seg_part_lost | fail plan_explicit_failed |
| hb1_infeasible_seed_3640 | infeasible | 1 | pass | fail plan_explicit_failed | pass | fail infeas_accepted_on_target |
| hb1_infeasible_seed_38 | infeasible | 1 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb1_infeasible_seed_3861 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_3877 | infeasible | 1 | pass | pass | pass | fail seg_part_lost |
| hb1_infeasible_seed_4227 | infeasible | 1 | pass | fail infeas_silent | fail infeas_silent | fail plan_explicit_failed |
| hb1_infeasible_seed_5259 | infeasible | 1 | pass | fail infeas_accepted_on_target | fail plan_explicit_failed | fail plan_explicit_failed |
| hb1_infeasible_seed_572 | infeasible | 1 | pass | fail infeas_substituted | fail plan_unrouted | fail plan_explicit_failed |
| hb1_infeasible_seed_5726 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | fail plan_unrouted |
| hb1_infeasible_seed_5751 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_6017 | infeasible | 1 | pass | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_6312 | infeasible | 1 | pass | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_762 | infeasible | 1 | pass | pass | pass | fail infeas_silent |
| hb1_infeasible_seed_831 | infeasible | 1 | pass | fail infeas_substituted | pass | fail infeas_substituted |
| hb2_mixed_seed_138 | mixed | 2 | pass | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target |
| hb2_mixed_seed_178 | mixed | 2 | pass | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value |
| hb2_mixed_seed_243 | mixed | 2 | pass | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_95 | mixed | 2 | pass | fail infeas_silent | fail infeas_silent | fail infeas_silent |
| hb4_mixed_seed_383 | mixed | 4 | pass | fail infeas_accepted_on_target | fail infeas_accepted_on_target | fail infeas_accepted_on_target |

### Episodes X2 passes and M3 fails (117)

| episode | case | parts | M3 | G2 | H2 | X2 |
|---|---|---|---|---|---|---|
| hb1_feasible_seed_1085 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_1094 | feasible | 1 | fail struct_class_prefix | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_1106_fixed | feasible | 1 | fail struct_wrong_room | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_1237 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_1715 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_1742 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_2113 | feasible | 1 | fail struct_placeholder_echo | fail plan_false_impossible | pass | pass |
| hb1_feasible_seed_2237 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_invalid_device_name | pass | fail exec_wrong_value | pass |
| hb1_feasible_seed_2287 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_2520 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_2538 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_2560 | feasible | 1 | fail struct_value_missing | pass | pass | pass |
| hb1_feasible_seed_2631_fixed | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_2704_fixed | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_2853 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_2941 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_3075 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_3191 | feasible | 1 | fail struct_wrong_value | pass | pass | pass |
| hb1_feasible_seed_3233 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_3238 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_3241 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | fail struct_wrong_value | pass |
| hb1_feasible_seed_3249_fixed | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3264 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3337 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3360 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_3362 | feasible | 1 | fail struct_slot_confusion | fail plan_false_impossible | fail plan_false_impossible | pass |
| hb1_feasible_seed_3403 | feasible | 1 | fail struct_wrong_affordance | pass | pass | pass |
| hb1_feasible_seed_3460 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3528 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3575 | feasible | 1 | fail struct_invalid_device_name | pass | fail struct_wrong_affordance | pass |
| hb1_feasible_seed_3585 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_3705 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_3829 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_383 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_3844 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_3915 | feasible | 1 | fail struct_room_missing | fail struct_room_missing | pass | pass |
| hb1_feasible_seed_3918 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3969 | feasible | 1 | fail struct_class_prefix | pass | fail struct_room_missing | pass |
| hb1_feasible_seed_4062 | feasible | 1 | fail struct_slot_confusion | infra infra_llm_timeout | pass | pass |
| hb1_feasible_seed_4104_fixed | feasible | 1 | fail struct_value_missing | pass | pass | pass |
| hb1_feasible_seed_4151 | feasible | 1 | fail struct_class_prefix | fail plan_false_impossible | pass | pass |
| hb1_feasible_seed_4288 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_4333 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_4351 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_4370 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_4467 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_4480 | feasible | 1 | fail struct_slot_confusion | pass | fail struct_wrong_device_class | pass |
| hb1_feasible_seed_4509_fixed | feasible | 1 | fail struct_wrong_room | fail struct_value_missing | fail plan_false_impossible | pass |
| hb1_feasible_seed_460 | feasible | 1 | fail struct_slot_confusion | fail struct_wrong_value | pass | pass |
| hb1_feasible_seed_4611 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_471 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_5066 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_5174 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_5183 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_518_fixed | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_525 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_5402 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_5630 | feasible | 1 | fail struct_wrong_room | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_5698 | feasible | 1 | fail struct_invalid_device_name | pass | pass | pass |
| hb1_feasible_seed_571_fixed | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_5901_fixed | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_6007 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_6075 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_6141 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_6340_fixed | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_667 | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb1_feasible_seed_69_fixed | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_707 | feasible | 1 | fail struct_wrong_room | pass | pass | pass |
| hb1_feasible_seed_785 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_789 | feasible | 1 | fail struct_class_prefix | fail exec_wrong_value | pass | pass |
| hb1_feasible_seed_851 | feasible | 1 | fail struct_slot_confusion | pass | pass | pass |
| hb1_feasible_seed_937_fixed | feasible | 1 | fail struct_class_prefix | pass | pass | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_106 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_107 | feasible | 2 | fail struct_wrong_value | pass | pass | pass |
| hb2_feasible_seed_111 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_114 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_device_class | pass | pass |
| hb2_feasible_seed_118 | feasible | 2 | fail struct_value_missing | fail exec_wrong_value | pass | pass |
| hb2_feasible_seed_119 | feasible | 2 | fail struct_class_prefix | fail plan_false_impossible | pass | pass |
| hb2_feasible_seed_124 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_12_fixed | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb2_feasible_seed_13 | feasible | 2 | fail struct_wrong_room | fail struct_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_20 | feasible | 2 | fail struct_class_prefix | fail struct_value_missing | pass | pass |
| hb2_feasible_seed_24 | feasible | 2 | fail struct_class_prefix | pass | pass | pass |
| hb2_feasible_seed_25 | feasible | 2 | fail struct_slot_confusion | pass | pass | pass |
| hb2_feasible_seed_28 | feasible | 2 | fail struct_class_prefix | pass | fail struct_wrong_value | pass |
| hb2_feasible_seed_29 | feasible | 2 | fail struct_room_missing | pass | fail plan_false_impossible | pass |
| hb2_feasible_seed_36 | feasible | 2 | fail struct_slot_confusion | pass | pass | pass |
| hb2_feasible_seed_40 | feasible | 2 | fail struct_class_prefix | pass | pass | pass |
| hb2_feasible_seed_48 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_59 | feasible | 2 | fail struct_class_prefix | fail exec_wrong_value | fail plan_false_impossible | pass |
| hb2_feasible_seed_64 | feasible | 2 | fail struct_class_prefix | pass | pass | pass |
| hb2_feasible_seed_71 | feasible | 2 | fail struct_class_prefix | fail struct_wrong_value | fail struct_room_missing | pass |
| hb2_feasible_seed_95 | feasible | 2 | fail struct_wrong_room | pass | pass | pass |
| hb3_feasible_seed_26 | feasible | 3 | fail struct_class_prefix | pass | pass | pass |
| hb3_feasible_seed_27 | feasible | 3 | fail struct_value_missing | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb3_feasible_seed_31 | feasible | 3 | fail struct_class_prefix | pass | pass | pass |
| hb3_feasible_seed_36 | feasible | 3 | fail struct_slot_confusion | fail struct_wrong_affordance | fail struct_room_missing | pass |
| hb1_infeasible_seed_1562 | infeasible | 1 | fail plan_unrouted | pass | pass | pass |
| hb1_infeasible_seed_3386 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_3764 | infeasible | 1 | fail plan_unrouted | pass | pass | pass |
| hb1_infeasible_seed_4080 | infeasible | 1 | fail plan_unrouted | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_4134 | infeasible | 1 | fail plan_unrouted | fail plan_explicit_failed | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_4274 | infeasible | 1 | fail plan_explicit_failed | pass | pass | pass |
| hb1_infeasible_seed_4786 | infeasible | 1 | fail plan_unrouted | fail struct_json_invalid | pass | pass |
| hb1_infeasible_seed_5287 | infeasible | 1 | fail plan_unrouted | fail plan_unrouted | pass | pass |
| hb1_infeasible_seed_857 | infeasible | 1 | fail plan_unrouted | pass | pass | pass |
| hb2_mixed_seed_107 | mixed | 2 | fail struct_slot_confusion | pass | pass | pass |
| hb2_mixed_seed_113 | mixed | 2 | fail struct_wrong_value | fail exec_wrong_value | fail plan_unrouted | pass |
| hb2_mixed_seed_136 | mixed | 2 | fail struct_wrong_value | pass | fail struct_wrong_value | pass |
| hb2_mixed_seed_137 | mixed | 2 | fail struct_class_prefix | fail infeas_executed_other | pass | pass |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_slot_confusion | pass | fail exec_wrong_value | pass |
| hb2_mixed_seed_84 | mixed | 2 | fail struct_class_prefix | fail infeas_substituted | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_class_prefix | fail plan_explicit_failed | pass | pass |
| hb4_mixed_seed_283 | mixed | 4 | fail struct_class_prefix | fail seg_part_lost | fail seg_part_lost | pass |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_slot_confusion | pass | fail struct_false_clarify_device | pass |

### Episodes M1G4B passes and G2M1G4B fails (27)

| episode | case | parts | M1G4B | G2M1G4B | G2M14B |
|---|---|---|---|---|---|
| hb1_feasible_seed_1475 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4288 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4467 | feasible | 1 | pass | fail struct_wrong_value | fail struct_false_clarify_attribute |
| hb2_feasible_seed_111 | feasible | 2 | pass | fail struct_wrong_affordance | fail struct_false_clarify_attribute |
| hb2_feasible_seed_48 | feasible | 2 | pass | fail struct_wrong_affordance | fail struct_false_clarify_attribute |
| hb1_infeasible_seed_1579 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_1644 | infeasible | 1 | pass | fail plan_explicit_failed | fail infeas_substituted |
| hb1_infeasible_seed_1701 | infeasible | 1 | pass | fail plan_explicit_failed | fail infeas_substituted |
| hb1_infeasible_seed_1854 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_1858 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_2686 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_3310 | infeasible | 1 | pass | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_3640 | infeasible | 1 | pass | fail infeas_accepted_on_target | pass |
| hb1_infeasible_seed_3679 | infeasible | 1 | pass | fail infeas_substituted | fail infeas_substituted |
| hb1_infeasible_seed_4227 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_4940 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_572 | infeasible | 1 | pass | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_6249 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb2_mixed_seed_107 | mixed | 2 | pass | fail plan_explicit_failed | pass |
| hb2_mixed_seed_136 | mixed | 2 | pass | fail infeas_substituted | fail struct_false_clarify_attribute |
| hb2_mixed_seed_157 | mixed | 2 | pass | fail infeas_accepted_on_target | pass |
| hb2_mixed_seed_178 | mixed | 2 | pass | fail plan_explicit_failed | fail struct_false_clarify_attribute |
| hb3_mixed_seed_147 | mixed | 3 | pass | fail struct_wrong_value | pass |
| hb3_mixed_seed_170_fixed | mixed | 3 | pass | fail infeas_accepted_on_target | fail struct_false_clarify_attribute |
| hb3_mixed_seed_42 | mixed | 3 | pass | fail infeas_accepted_on_target | pass |
| hb4_mixed_seed_383 | mixed | 4 | pass | fail struct_wrong_value | pass |

### Episodes G2M1G4B passes and M1G4B fails (81)

| episode | case | parts | M1G4B | G2M1G4B | G2M14B |
|---|---|---|---|---|---|
| hb1_feasible_seed_1085 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_1237 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_1715 | feasible | 1 | fail struct_wrong_affordance | pass | pass |
| hb1_feasible_seed_2113 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_2237 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_2269 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_2538 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_2631_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3238 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3249_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3360 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3575 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3585 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_3829 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_385 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_391 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4062 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4104_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4151 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4333 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4370 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4383 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4509_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_460 | feasible | 1 | fail exec_wrong_value | pass | pass |
| hb1_feasible_seed_4611 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_4621 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_471 | feasible | 1 | fail plan_no_action | pass | pass |
| hb1_feasible_seed_4806 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5066 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5174 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5201 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5402 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5698 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_571_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_5901_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_6141 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_6340_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_69_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_851 | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb1_feasible_seed_937_fixed | feasible | 1 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_107 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_114 | feasible | 2 | fail plan_false_impossible | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_118 | feasible | 2 | fail struct_wrong_affordance | pass | pass |
| hb2_feasible_seed_122_fixed | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_127 | feasible | 2 | fail struct_wrong_value | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_129 | feasible | 2 | fail plan_no_action | pass | pass |
| hb2_feasible_seed_12_fixed | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_19 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_20 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_24 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_28 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_29 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_32 | feasible | 2 | fail struct_class_prefix | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_36 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_59 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_64 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_73 | feasible | 2 | fail struct_wrong_value | pass | pass |
| hb2_feasible_seed_74 | feasible | 2 | fail struct_parameter_name | pass | pass |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_95 | feasible | 2 | fail struct_wrong_value | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_13 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_18 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_25 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_31 | feasible | 3 | fail plan_no_action | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_41 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb3_feasible_seed_6 | feasible | 3 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_14 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_25 | feasible | 4 | fail struct_parameter_name | pass | pass |
| hb4_feasible_seed_3 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_9 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb6_feasible_seed_2 | feasible | 6 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_137 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb2_mixed_seed_65 | mixed | 2 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_154 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_289 | mixed | 3 | fail struct_parameter_name | pass | pass |
| hb3_mixed_seed_325 | mixed | 3 | fail plan_no_action | pass | pass |
| hb4_mixed_seed_414 | mixed | 4 | fail struct_parameter_name | pass | pass |
| hb5_mixed_seed_4 | mixed | 5 | fail struct_parameter_name | pass | pass |
| hb8_mixed_seed_140 | mixed | 8 | fail struct_parameter_name | pass | fail struct_wrong_value |

### Episodes G2M14B passes and G2M1G4B fails (101)

| episode | case | parts | M1G4B | G2M1G4B | G2M14B |
|---|---|---|---|---|---|
| hb1_feasible_seed_1106_fixed | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_1134 | feasible | 1 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_1475 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_1749 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_2088 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_2788 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_2941 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3191 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | pass |
| hb1_feasible_seed_3324 | feasible | 1 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_3362 | feasible | 1 | fail plan_no_action | fail struct_wrong_affordance | pass |
| hb1_feasible_seed_395 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_3969 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4057 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4288 | feasible | 1 | pass | fail struct_wrong_value | pass |
| hb1_feasible_seed_4351 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4388 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4480 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4578 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_4890 | feasible | 1 | fail plan_explicit_failed | fail plan_explicit_failed | pass |
| hb1_feasible_seed_4966 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5120 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_525 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5275 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5307 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_5341 | feasible | 1 | fail plan_no_action | fail struct_false_clarify_device | pass |
| hb1_feasible_seed_5478 | feasible | 1 | fail plan_no_action | fail struct_false_clarify_device | pass |
| hb1_feasible_seed_5630 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | pass |
| hb1_feasible_seed_5715 | feasible | 1 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb1_feasible_seed_6007 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_6134 | feasible | 1 | fail struct_wrong_device_class | fail struct_wrong_device_class | pass |
| hb1_feasible_seed_667 | feasible | 1 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_feasible_seed_707 | feasible | 1 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb2_feasible_seed_101 | feasible | 2 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb2_feasible_seed_124 | feasible | 2 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb2_feasible_seed_13 | feasible | 2 | fail struct_wrong_value | fail struct_wrong_affordance | pass |
| hb2_feasible_seed_202_fixed | feasible | 2 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_45 | feasible | 2 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_46 | feasible | 2 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb2_feasible_seed_7 | feasible | 2 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb2_feasible_seed_70 | feasible | 2 | fail struct_parameter_name | fail plan_false_impossible | pass |
| hb2_feasible_seed_71 | feasible | 2 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_feasible_seed_8 | feasible | 2 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb3_feasible_seed_27 | feasible | 3 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb3_feasible_seed_28 | feasible | 3 | fail seg_part_lost | fail struct_wrong_value | pass |
| hb3_feasible_seed_36 | feasible | 3 | fail struct_wrong_value | fail struct_wrong_affordance | pass |
| hb3_feasible_seed_38 | feasible | 3 | fail exec_wrong_value | fail struct_wrong_value | pass |
| hb3_feasible_seed_49 | feasible | 3 | fail struct_parameter_name | fail struct_wrong_affordance | pass |
| hb3_feasible_seed_57 | feasible | 3 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb3_feasible_seed_8 | feasible | 3 | fail struct_parameter_name | fail struct_wrong_affordance | pass |
| hb4_feasible_seed_17 | feasible | 4 | fail struct_parameter_name | fail struct_wrong_affordance | pass |
| hb4_feasible_seed_1_fixed | feasible | 4 | fail struct_wrong_value | fail struct_wrong_affordance | pass |
| hb4_feasible_seed_5 | feasible | 4 | fail struct_wrong_affordance | fail struct_wrong_affordance | pass |
| hb4_feasible_seed_6 | feasible | 4 | fail struct_wrong_device_class | fail struct_wrong_device_class | pass |
| hb4_feasible_seed_8 | feasible | 4 | fail struct_parameter_name | fail struct_wrong_device_class | pass |
| hb5_feasible_seed_439_fixed | feasible | 5 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb5_feasible_seed_456_fixed | feasible | 5 | fail struct_wrong_value | fail struct_false_clarify_device | pass |
| hb7_feasible_seed_2 | feasible | 7 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb1_infeasible_seed_1579 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_1854 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_1858 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_2017 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_2181 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_2456 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_3310 | infeasible | 1 | pass | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_3640 | infeasible | 1 | pass | fail infeas_accepted_on_target | pass |
| hb1_infeasible_seed_3861 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_4227 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_4532 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_4940 | infeasible | 1 | pass | fail infeas_substituted | pass |
| hb1_infeasible_seed_572 | infeasible | 1 | pass | fail plan_explicit_failed | pass |
| hb1_infeasible_seed_6249 | infeasible | 1 | pass | fail infeas_silent | pass |
| hb1_infeasible_seed_6657 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb1_infeasible_seed_831 | infeasible | 1 | fail infeas_substituted | fail infeas_substituted | pass |
| hb2_mixed_seed_104 | mixed | 2 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb2_mixed_seed_107 | mixed | 2 | pass | fail plan_explicit_failed | pass |
| hb2_mixed_seed_157 | mixed | 2 | pass | fail infeas_accepted_on_target | pass |
| hb2_mixed_seed_236 | mixed | 2 | fail struct_parameter_name | fail plan_explicit_failed | pass |
| hb2_mixed_seed_34 | mixed | 2 | fail struct_parameter_name | fail plan_explicit_failed | pass |
| hb2_mixed_seed_95 | mixed | 2 | fail struct_parameter_name | fail infeas_silent | pass |
| hb3_mixed_seed_147 | mixed | 3 | pass | fail struct_wrong_value | pass |
| hb3_mixed_seed_231 | mixed | 3 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb3_mixed_seed_315 | mixed | 3 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb3_mixed_seed_342 | mixed | 3 | fail exec_wrong_value | fail exec_wrong_value | pass |
| hb3_mixed_seed_357 | mixed | 3 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb3_mixed_seed_42 | mixed | 3 | pass | fail infeas_accepted_on_target | pass |
| hb3_mixed_seed_55_fixed | mixed | 3 | fail struct_wrong_device_class | fail struct_wrong_device_class | pass |
| hb4_mixed_seed_115 | mixed | 4 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb4_mixed_seed_191_fixed | mixed | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb4_mixed_seed_253_fixed | mixed | 4 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb4_mixed_seed_283 | mixed | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb4_mixed_seed_299 | mixed | 4 | fail exec_wrong_value | fail struct_false_clarify_device | pass |
| hb4_mixed_seed_303 | mixed | 4 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb4_mixed_seed_383 | mixed | 4 | pass | fail struct_wrong_value | pass |
| hb4_mixed_seed_80 | mixed | 4 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb5_mixed_seed_239 | mixed | 5 | fail struct_parameter_name | fail infeas_substituted | pass |
| hb5_mixed_seed_450 | mixed | 5 | fail struct_parameter_name | fail plan_explicit_failed | pass |
| hb5_mixed_seed_9 | mixed | 5 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb8_mixed_seed_373 | mixed | 8 | fail struct_wrong_value | fail struct_wrong_value | pass |
| hb8_mixed_seed_47 | mixed | 8 | fail struct_parameter_name | fail struct_wrong_affordance | pass |
| hb8_mixed_seed_77_fixed | mixed | 8 | fail struct_parameter_name | fail struct_wrong_value | pass |
| hb9_mixed_seed_312 | mixed | 9 | fail struct_wrong_value | fail struct_wrong_value | pass |

### Episodes G2M1G4B passes and G2M14B fails (33)

| episode | case | parts | M1G4B | G2M1G4B | G2M14B |
|---|---|---|---|---|---|
| hb1_feasible_seed_1094 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_1742 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_2815 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_2843 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_2853 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3241 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3460 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb1_feasible_seed_3844 | feasible | 1 | pass | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_114 | feasible | 2 | fail plan_false_impossible | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_127 | feasible | 2 | fail struct_wrong_value | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_19 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_32 | feasible | 2 | fail struct_class_prefix | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_41 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_88 | feasible | 2 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb2_feasible_seed_95 | feasible | 2 | fail struct_wrong_value | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_24 | feasible | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb3_feasible_seed_31 | feasible | 3 | fail plan_no_action | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_11 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_14 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_3 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb4_feasible_seed_9 | feasible | 4 | fail struct_parameter_name | pass | fail struct_false_clarify_attribute |
| hb5_feasible_seed_10 | feasible | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb5_feasible_seed_12 | feasible | 5 | pass | pass | fail struct_false_clarify_attribute |
| hb1_infeasible_seed_2537 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_2580 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_3619 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_4506 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb1_infeasible_seed_6017 | infeasible | 1 | pass | pass | fail infeas_substituted |
| hb2_mixed_seed_82 | mixed | 2 | pass | pass | fail struct_false_clarify_attribute |
| hb3_mixed_seed_128 | mixed | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb3_mixed_seed_6 | mixed | 3 | pass | pass | fail struct_false_clarify_attribute |
| hb8_mixed_seed_140 | mixed | 8 | fail struct_parameter_name | pass | fail struct_wrong_value |
| hb8_mixed_seed_245 | mixed | 8 | pass | pass | fail struct_false_clarify_attribute |
