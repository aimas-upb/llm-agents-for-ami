# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `HASP is not reachable at http://localhost:8080/workspaces/garaj/artifacts` | HASP is not running | pass `--manage-hasp`, or start HASP yourself ([README, Setup §4](../README.md#4-specific-to-this-benchmark)). With `--manage-hasp`, the lines starting `[hasp]` just before the error say why it did not start |
| `No appropriate login method` / `Could not authenticate the agent` | an XMPP login was refused | the agents log in with `SPADE_USER_ASSISTANT_PASSWORD`, `SPADE_ENV_EXPLORER_PASSWORD` and `SPADE_INTERACTION_SOLVER_PASSWORD` from `.env` (else `SPADE_PASSWORD`); the test user as `orchestrator@localhost` with `SPADE_PASSWORD`. Each account must exist in Prosody with that password (`prosodyctl register`). `E2E_RUNNER_JID` picks another account for the test user |
| `EnvExplorer discovery did not complete` | the agents could not read the home from HASP | check `curl -s http://localhost:8080/workspaces/garaj/artifacts`, and that `AREAS` holds the five BEIA areas |
| `no simulated clock at http://localhost:8080/_clock` (full run) | HASP serves no clock: `CLOCK_ENTITY` is not set where HASP runs, or the simulator is not running, or it does not publish `sensor.sim_time` | start the simulator; start HASP with `CLOCK_ENTITY=sensor.sim_time` (`--manage-hasp` passes it on) |
| a case times out waiting for the plan | planning took longer than the assistant waits for it | set `UA_GOAL_REQUEST_TIMEOUT=180` (seconds) in `.env` |
| `static=fail`, with `missing: [...]` | the plan lacks those facts | print the plan from the results file ([README, Results](../README.md#results)) and compare it with the case in [test-cases.md](test-cases.md) |
| `behaviour=skipped (static failed)` | in a full run, a plan that fails the static check is not run | fix the static failure, or pass `--behaviour-anyway` |
| devices or their states missing in HASP | the simulator is not running, so its devices are unavailable in Home Assistant | start the simulator and check `sensor.sim_time` changes |
| the wrong home is served (lab areas instead of the BEIA ones) | HASP was started without the `beia` profile | restart it with `python hasp.py --profile beia`, or let the runner start it with `--manage-hasp` ([README, HASP's settings](../README.md#hasps-settings)) |
| an unexpected model in the log's `LLM …` lines | `OPENAI_MODEL` or `OPENAI_REASONING_EFFORT` is set and overrides every task | unset them to use `agents.yaml`'s models |
