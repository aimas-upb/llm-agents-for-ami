# How the benchmark evaluates a plan

A run takes each case through up to two checks:

1. **Static:** the plan the agents propose is compared with the case's ground truth. Nothing runs.
2. **Behavioural:** the plan is confirmed and runs. The simulator makes the rule's condition happen, and the devices' states are checked.

A case passes when both pass, or when the static check passes in a `--static-only` run. In a full run, a plan that fails the static check skips the behavioural one, unless `--behaviour-anyway` is given.

## The static check

A plan can be right in several ways: it may read one sensor or another, or nest the same steps differently. So the ground truth is not a tree to compare against. It is a list of **facts** the plan must have, each checked on its own (`ground_truth.py`).

| Fact | Holds when |
|---|---|
| `reads` | the plan compares one of the listed properties with the value, on the same side (`>` and `>=` count as the same side) |
| `acts` | every step of at least one alternative appears in the plan, with matching parameters, in order when the alternative says `ordered` |
| `alerts` | the plan raises an alert whose text contains one of the given words |
| `forbidden` | no action of the plan matches an entry: an affordance (optionally with parameters), a whole workspace (`ref_prefix`), or any action at all (`any_action`) |
| `shape.recurring` | the plan repeats ("whenever") |
| `shape.rearm` | after acting, it waits for the condition to end before it can act again |
| `shape.hold` | it waits for a condition to hold without a break for a span ("for 5 minutes") |

**How a plan is read.** The plan is the UserAssistant's plan JSON: `{"plans": [{"tree": ..., "runtime": ...}]}`.
- `action` nodes give the actions, in tree order.
- `condition` nodes give reads directly.
- `wait_for` / `check` nodes compare blackboard keys. Each key is traced back to its property through the entry's `runtime.reads` and the tree's `read` nodes.
- `alert` nodes give alerts.
- The shape comes from the composite nodes: `repeat`, and a `parallel` racing a `timer` against a broken condition.

Affordances are written `workspace/artifact/affordance`, whatever host the plan's URLs carry.

**The format.** For example, A6:

```json
"ground_truth": {
  "reads":  [{"any_of": ["garaj/weather_station_70_ee_50_2e_da_88/temperature",
                         "garaj/optix_lg/temperature",
                         "garaj/lg_garaj_hvac/climate_current_temperature"],
              "op": ">", "value": 26}],
  "acts":   {"any_of": [
               {"ordered": false, "steps": [
                 {"ref": "garaj/lg_garaj_hvac/climate_set_hvac_mode", "params": {"hvac_mode": ["cool", "auto"]}},
                 {"ref": "garaj/lg_garaj_hvac/climate_set_temperature", "params": {"temperature": 21}}]},
               {"ordered": true, "steps": [
                 {"ref": "garaj/priza_inteligenta_fibaro/switch_turn_on"},
                 {"ref": "garaj/broadlink_rm4_pro_garaj/send_command_set_value", "params": {"value": "lg_mode_cool"}},
                 {"ref": "garaj/broadlink_rm4_pro_garaj/send_command_set_value", "params": {"value": "lg_temp_21"}}]}]},
  "forbidden": [{"ref_prefix": "peroni_22/"},
                {"ref": "garaj/lg_garaj_hvac/climate_set_hvac_mode", "params": {"hvac_mode": "heat"}}],
  "shape":  {"recurring": true, "rearm": true}
}
```

Parameter values match:
- one of a list;
- inside a range (`{"min": 60, "max": 65}`);
- a number within the read's `tolerance`;
- the same text, case ignored.

A read may list `alternatives`, any of which will do.

A ground truth may also be several whole solutions, `{"any_of": [gt, gt]}`, each with its own reads, acts and shape. A5 uses this: a rule that reads the sensor, or the dehumidifier's own setpoint. The plan passes when it is one of them, and the result says which (`alternative`).

**The scorer's own tests.** `tests/unit/test_beia_ground_truth.py` checks that each case's hand-written correct plan (`reference_plans.py`) passes. It also checks that planted mistakes fail on the right fact:
- acting after a span instead of after a held span;
- the kitchen window;
- 22 °C instead of 21;
- a device action instead of an alert;
- a rule that never re-arms;
- the wrong threshold.

## The behavioural check

The runner:
1. resets the simulated world;
2. applies the case's `initial_state`;
3. sends the request and confirms the plan;
4. plays the `stimuli`. Each stimulus waits for its simulated time, makes its changes, then checks its assertions.

**Steps.** A step is one of:
- `sim`: set simulator entities. A number's value, a switch on or off, a button press. These go through Home Assistant's API, since they are not HASP devices;
- `request`: an HTTP call to HASP, usually an action such as opening a window;
- `sleep`: a wait, in real seconds.

**Assertions.** Timeouts are in simulated seconds.

| Type | Passes when |
|---|---|
| `property_equals`, `property_in`, `property_gte`, `property_lte` | the property reaches the value within `timeout_seconds` |
| `property_stays` | the property keeps the value (`equals`, `not_equals`, …) or, with none given, its first value, for `seconds`. This is how "must not act" is checked |
| `alert_raised` | the plan raises an alert containing one of `contains_any` within `timeout_seconds` |
| `no_alert` | the plan raises none for `seconds` |

Alerts are collected through the UserAssistant's alert hook (`alert_handlers`), so the runner sees each one as it is raised.

**After the case.** The plans are standing rules, so the runner cancels them. It also sets the simulator's speed back to 1.

## The simulated clock

A plan's waits ("for 5 minutes") and the case's timeline use the same clock, the simulator's:

```
simulator: sensor.sim_time ──► HASP: GET /_clock (CLOCK_ENTITY=sensor.sim_time)
                                   ├──► the agents' plan clock (CLOCK_SOURCE=http, CLOCK_URL=<hasp>/_clock)
                                   └──► the runner's timeline and timeouts
```

The runner sets `CLOCK_SOURCE` and `CLOCK_URL` for a full run, and each case's `sim_speed` (`number.sim_speed`) shortens the whole run. A static-only run doesn't use the clock.

## The results file

One JSON line per case, in `results/beia-<timestamp>.jsonl` (or `--results`):

| Field | Holds |
|---|---|
| `case`, `query` | the case id and its request |
| `passed` | the verdict |
| `static` | `reads_ok`, `acts_ok`, `alerts_ok`, `forbidden_hits`, `recurring_ok`, `rearm_ok`, `hold_ok`, `static_pass`, `missing` (and `alternative`) |
| `behaviour` | `passed`, `failed`, `not run (--static-only)` or `skipped (static failed)` |
| `assertions` | each assertion with its result and the value seen |
| `plan` | the plan the agents proposed (the UserAssistant's plan JSON) |
| `transcript` | the assistant's replies |
| `model_name`, `llm_calls`, `input_tokens`, `output_tokens`, `duration_seconds`, `started_at` | the run's cost and timing |
| `error` | what went wrong, if the case could not complete |

`score_plans.py <file>` scores the saved plans again against the current case files, with no agents and no LLM. Add `--write` to store the new scores in the file.

## Adding a case

1. Add `cases/<id>_<name>.json` with:
   - `id`, `name`, `query`, `kind`, `workspace_id`;
   - `ground_truth`;
   - `initial_state`, `stimuli`, `sim_speed`;
   - `auto_confirm: true`, `confirmation_text: "yes"`.
2. Add a correct plan for it to `reference_plans.py`, and run the unit tests: the plan must pass its own ground truth.
3. Run it with `--static-only` first, then in full.
