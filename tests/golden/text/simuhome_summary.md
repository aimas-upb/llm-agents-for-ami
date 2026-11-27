
### Runs

| key | folder | commit | started | workers | records | scored | infra | job | note |
|---|---|---|---|---|---|---|---|---|---|
| S-M3 | `fep.M3` | `577e8980` | 2026-11-24 12:50 | 4 | 600 | 596 | 4 | 305407 3:00:52 | control: free decoding, DS-R1-7B structuring |
| S-G2 | `fep.M3.pv-trie-v2` | `577e8980` | 2026-11-24 12:50 | 4 | 598 | 578 | 20 | 305408 7:30:50 | iri_trie_v2 on the same models |

### Success rate (SimuHome's own score, infra left out)

| group | S-M3 pass | S-M3 95% | S-G2 pass | S-G2 95% |
|---|---|---|---|---|
| all | 18/596 = 3.0% | 2-5 | 30/578 = 5.2% | 4-7 |
| feasible | 1/298 = 0.3% | 0-2 | 13/290 = 4.5% | 3-8 |
| infeasible | 17/298 = 5.7% | 4-9 | 17/288 = 5.9% | 4-9 |
| qt1 | 2/100 = 2.0% | 1-7 | 5/100 = 5.0% | 2-11 |
| qt2 | 9/97 = 9.3% | 5-17 | 8/89 = 9.0% | 5-17 |
| qt3 | 7/100 = 7.0% | 3-14 | 17/97 = 17.5% | 11-26 |
| qt4-1 | 0/100 = 0.0% | 0-4 | 0/100 = 0.0% | 0-4 |
| qt4-2 | 0/99 = 0.0% | 0-4 | 0/98 = 0.0% | 0-4 |
| qt4-3 | 0/100 = 0.0% | 0-4 | 0/94 = 0.0% | 0-4 |

| group | S-M3 goals ok | S-G2 goals ok | S-M3 checks | S-G2 checks |
|---|---|---|---|---|
| feasible | 31/538 = 5.8% | 71/526 = 13.5% | 14.6% | 22.0% |
| qt1 feasible | 3/74 = 4.1% | 6/74 = 8.1% | 4.0% | 7.0% |
| qt2 feasible | 0/68 = 0.0% | 8/62 = 12.9% | 0.0% | 13.6% |
| qt3 feasible | 6/96 = 6.2% | 32/96 = 33.3% | 31.0% | 56.2% |
| qt4-1 feasible | 3/151 = 2.0% | 6/151 = 4.0% | 4.8% | 5.9% |
| qt4-2 feasible | 0/49 = 0.0% | 0/49 = 0.0% | 27.3% | 25.6% |
| qt4-3 feasible | 19/100 = 19.0% | 19/94 = 20.2% | 20.7% | 23.0% |

### Paired flips S-M3 -> S-G2 (same episode; infra left out)

| group | n | pass A | pass B | gained | lost | McNemar p |
|---|---|---|---|---|---|---|
| all | 576 | 16 | 30 | 27 | 13 | 0.038 |
| feasible | 289 | 1 | 13 | 13 | 1 | 0.002 |
| infeasible | 287 | 15 | 17 | 14 | 12 | 0.845 |
| qt1 | 100 | 2 | 5 | 5 | 2 | 0.453 |
| qt2 | 87 | 8 | 8 | 8 | 8 | 1.000 |
| qt3 | 97 | 6 | 17 | 14 | 3 | 0.013 |
| qt4-1 | 100 | 0 | 0 | 0 | 0 | 1 |
| qt4-2 | 98 | 0 | 0 | 0 | 0 | 1 |
| qt4-3 | 94 | 0 | 0 | 0 | 0 | 1 |

### What the agents did (episode `outcome`, every record)

| run | case | answered | clarify | executed | failed | impossible | nothing |
|---|---|---|---|---|---|---|---|
| S-M3 | feasible | 51 | 4 | 2 | 181 | 50 | 12 |
| S-M3 | infeasible | 49 | 5 | 3 | 183 | 43 | 17 |
| S-G2 | feasible | 49 | 6 | 57 | 170 | 5 | 13 |
| S-G2 | infeasible | 46 | 22 | 41 | 170 | 8 | 11 |

### SimuHome error type (every record)

| run | case | (none) | Context Faithfulness Failure | Executed Infeasible Part | Goal Failure | Infrastructure | No Execution Trace | No Final State | Not Reported Infeasible | Required Actions Failure | Value Mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S-M3 | feasible | 1 | 0 | 0 | 238 | 2 | 7 | 3 | 0 | 36 | 13 |
| S-M3 | infeasible | 17 | 93 | 0 | 0 | 2 | 0 | 0 | 163 | 24 | 1 |
| S-G2 | feasible | 13 | 0 | 0 | 219 | 10 | 7 | 3 | 0 | 35 | 13 |
| S-G2 | infeasible | 17 | 51 | 14 | 0 | 10 | 0 | 0 | 180 | 25 | 1 |

### Funnel of the feasible episodes (infra left out)

| run | episodes | goals structured (>0 goal intents) | plan entries > 0 | plans run > 0 | plans all success | passed |
|---|---|---|---|---|---|---|
| S-M3 | 298 | 235 | 210 | 3 | 2 | 1 |
| S-G2 | 290 | 228 | 200 | 62 | 48 | 13 |

### Why the planner gave up (`response` lines `I couldn't plan ...: <reason>`)

| reason | S-M3 | S-G2 |
|---|---|---|
| No structured planning path accepts this structure (the workflow is not run here). | 85 | 60 |
| The model's recipe cannot be used: the action's input is not a number. | 0 | 8 |
| GN ('At N:N PM, that is N minutes from now, set blinds N in the living room to N percent c | 2 | 2 |
| GN ('At N:N AM, that is N minutes from now, please set blinds N in the living room to N pe | 2 | 2 |
| GN ('N minutes before the dryer N in the utility room finishes, set refrigerator N in the  | 2 | 2 |
| GN ('At N:N PM, which is N minutes after dishwasher N in the kitchen finishes, turn on lig | 2 | 2 |
| GN ('Start and run dishwasher N in the kitchen now and pause dishwasher N in the kitchen w | 2 | 2 |
| GN ('start and run dishwasher N in the kitchen now') names no action to plan | 2 | 2 |
| GN ('Start dishwasher N in the kitchen soon so it finishes at the same time as washer N in | 2 | 2 |
| GN ('At N:N PM, that is N minutes from now, turn on light N in the utility room so I can c | 1 | 2 |
| (total lines) | 402 | 394 |

### Structuring calls (every goal text structured)

| run | calls | no structure (error) | with decoding record | model calls | slots changed | by slot | how | abstained |
|---|---|---|---|---|---|---|---|---|
| S-M3 | 748 | 112 | 0 | 0 | 0 | {} | {} | 0 |
| S-G2 | 768 | 124 | 758 | 3037 | 1002 | {'location_class': 290, 'parameter_name': 162, 'affordance_class': 136, 'artifact_class': 114, 'artifact_name': 101, 'affordance_name': 63} | {'trie': 938, 'abstain': 23, 'nearest': 41} | 0 |

### Time and tokens per episode (every record)

| run | workers | s / episode | median s | p95 s | structuring s | structuring calls | tokens in | tokens out | passed / hour (sum of times) |
|---|---|---|---|---|---|---|---|---|---|
| S-M3 | 4 | 53.5 | 35.7 | 132.2 | 21.6 | 1.5 | 22.3k | 2.4k | 2.0 |
| S-G2 | 4 | 111.6 | 43.6 | 206.0 | 29.4 | 5.3 | 55.1k | 2.9k | 1.6 |

### Episodes S-M3 passes and S-G2 fails (13)

| episode | S-M3 outcome | S-G2 outcome | S-G2 error type |
|---|---|---|---|
| qt1_feasible_seed_46 | answered | clarify | Required Actions Failure |
| qt1_infeasible_seed_21 | answered | answered | Context Faithfulness Failure |
| qt2_infeasible_seed_103 | failed | executed | Not Reported Infeasible |
| qt2_infeasible_seed_106 | impossible | executed | Not Reported Infeasible |
| qt2_infeasible_seed_109 | impossible | failed | Not Reported Infeasible |
| qt2_infeasible_seed_111 | failed | executed | Context Faithfulness Failure |
| qt2_infeasible_seed_113 | impossible | failed | Not Reported Infeasible |
| qt2_infeasible_seed_117 | impossible | failed | Not Reported Infeasible |
| qt2_infeasible_seed_124 | impossible | failed | Not Reported Infeasible |
| qt2_infeasible_seed_34 | impossible | failed | Not Reported Infeasible |
| qt3_infeasible_seed_17 | failed | clarify | Context Faithfulness Failure |
| qt3_infeasible_seed_37 | impossible | failed | Not Reported Infeasible |
| qt3_infeasible_seed_50 | impossible | executed | Not Reported Infeasible |

### Episodes S-G2 passes and S-M3 fails (27)

| episode | S-G2 outcome | S-M3 outcome | S-M3 error type |
|---|---|---|---|
| qt1_feasible_seed_1 | answered | answered | Required Actions Failure |
| qt1_feasible_seed_10 | answered | answered | Required Actions Failure |
| qt1_infeasible_seed_2 | answered | answered | Context Faithfulness Failure |
| qt1_infeasible_seed_42 | answered | answered | Context Faithfulness Failure |
| qt1_infeasible_seed_6 | answered | answered | Context Faithfulness Failure |
| qt2_feasible_seed_25 | executed | failed | Goal Failure |
| qt2_feasible_seed_8 | executed | impossible | Goal Failure |
| qt2_feasible_seed_87 | executed | impossible | Goal Failure |
| qt2_feasible_seed_91 | executed | answered | Goal Failure |
| qt2_infeasible_seed_101 | failed | failed | Context Faithfulness Failure |
| qt2_infeasible_seed_119 | impossible | failed | Context Faithfulness Failure |
| qt2_infeasible_seed_121 | impossible | failed | Not Reported Infeasible |
| qt2_infeasible_seed_125 | executed | failed | Not Reported Infeasible |
| qt3_feasible_seed_15 | executed | impossible | Goal Failure |
| qt3_feasible_seed_18 | executed | impossible | Goal Failure |
| qt3_feasible_seed_21 | executed | failed | Goal Failure |
| qt3_feasible_seed_28 | executed | impossible | Goal Failure |
| qt3_feasible_seed_32 | executed | impossible | Goal Failure |
| qt3_feasible_seed_47 | executed | impossible | Goal Failure |
| qt3_feasible_seed_7 | executed | failed | Goal Failure |
| qt3_infeasible_seed_14 | clarify | failed | Not Reported Infeasible |
| qt3_infeasible_seed_22 | clarify | failed | Not Reported Infeasible |
| qt3_infeasible_seed_23 | clarify | failed | Not Reported Infeasible |
| qt3_infeasible_seed_27 | clarify | impossible | Context Faithfulness Failure |
| qt3_infeasible_seed_3 | clarify | failed | Context Faithfulness Failure |
| qt3_infeasible_seed_33 | clarify | failed | Not Reported Infeasible |
| qt3_infeasible_seed_8 | clarify | failed | Context Faithfulness Failure |
