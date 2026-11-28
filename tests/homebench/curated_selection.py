"""Pick the curated episodes to re-run with prompt capture (Episode Replay Viewer).

The viewer can only show prompts for runs made with ``--capture``, and the ECAI-400 runs
on fep were made without it. A handful of episodes is therefore re-run with capture on
(``rerun.*`` folders, labelled "re-run"). This script chooses which: from the paired
disagreements between a control run and an arm run (the cases the McNemar tables count),
one episode per error type, so the set shows each way the pipeline loses a request.

Reads only what the harness already wrote, no LLM call, standard library only:

    <run>/<episode>.eval.json            score (1 pass, 0 fail, -1 infrastructure) and case
    <run>/stats/errors_episodes.csv      primary_code (the error type) and n_parts (python -m
                                         tests.homebench.error_report <run> writes it)

Usage::

    venv/Scripts/python.exe -m tests.homebench.curated_selection \\
        [--seed 2026] [--max-types 12] [--max-parts 4] [--pick id1,id2]

Flow, on the real data (control M3, arms G2 / H2 / X2; control M1 for H2-M1):

    1. pool    every episode where control and arm differ and neither is infrastructure,
               keyed by the error type of the side that fails: 149 + 147 + 151 + 67 entries
    2. rank    the types by how many entries they have, over all pairs (most common first)
    3. cut     the first ``--max-types`` types are kept, the rest become extra candidates
    4. pick    for each kept type, the arm pair with the fewest picks so far (so the fep
               arms and the local arm all get some), then one episode drawn from a seeded
               generator keyed by (seed, type, arm): same inputs, same picks, and a change
               to one type never moves another type's pick
    5. lists   one episode list per arm: ``local_<arm>.txt`` (Ollama on the laptop) and
               ``fep_<arm>.txt`` (SLURM), plus ``selection.json`` and the markdown report

An episode picked from an arm's pair goes in that arm's list and in its control's list, so
both sides of the pair are re-run with capture. Hand-picked ids (``--pick``) go in the list
of every arm of ``--pick-arms``.

Infrastructure episodes and ``infra_*`` error types are never candidates: an episode that
failed on a timeout says nothing about the method.
"""

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from tests.simuhome.bench import arm_registry
from tests.simuhome.bench import metric_library as ml

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "tests" / "homebench" / "results" / "harness"
CURATED = ROOT / "tests" / "homebench" / "curated"
REPORT = ROOT / "work" / "reports" / "curated_selection.md"
VARIANTS = "tests/homebench/variants"
RERUN_PREFIX = "rerun."


# -- the arms ---------------------------------------------------------------------------

REGISTRY = arm_registry.load_registry()


def registry_folder(key: str) -> str:
    """The run folder (under results/harness) of the arm this script calls ``key``, from the arm
    registry (its ``curated_selection`` key). `arm_registry.UnknownArmError` if no run has it."""
    for entry in REGISTRY.runs:
        if entry["keys"].get("curated_selection") == key:
            return Path(entry["folder"]).name
    raise arm_registry.UnknownArmError(
        f"no run of the arm registry has curated_selection key {key!r}")


@dataclass(frozen=True)
class Arm:
    """One run of the ECAI-400 grid that can be a side of a pair."""

    key: str      # short name, used in the lists and the tables
    folder: str   # the original run's folder under results/harness
    config: str   # the harness config that reproduces it (its stem names the run folder)
    where: str    # "local" (Ollama on the laptop) or "fep" (genre_server on SLURM)
    label: str    # what the arm is, for the report

    @property
    def rerun_folder(self) -> str:
        """Folder a re-run writes to: the prefix before the config's stem (run.py)."""
        return RERUN_PREFIX + Path(self.config).stem


ARM_LIST = (
    Arm("M3", registry_folder("M3"), f"{VARIANTS}/homebench.ecai.M3.yaml", "local",
        "M3, free structuring, DeepSeek-R1-7B (control of G2 / H2 / X2)"),
    Arm("G2", registry_folder("G2"), f"{VARIANTS}/homebench.ecai.M3.pv-trie-v2.yaml", "local",
        "G2, iri_trie_v2, DeepSeek-R1-7B"),
    Arm("H2", registry_folder("H2"), f"{VARIANTS}/homebench.ecai.M3.pv-genre-v2.yaml", "fep",
        "H2, genre_v2, DeepSeek-R1-7B (Hugging Face bf16)"),
    Arm("X2", registry_folder("X2"), f"{VARIANTS}/homebench.ecai.M3.pv-xgrammar.yaml", "fep",
        "X2, xgrammar_v2, DeepSeek-R1-7B (Hugging Face bf16)"),
    Arm("M1", registry_folder("M1"), f"{VARIANTS}/homebench.ecai.M1.yaml", "local",
        "M1-fep, free structuring, Qwen3-8B (control of H2-M1)"),
    Arm("H2M1", registry_folder("H2M1"), f"{VARIANTS}/homebench.ecai.M1.pv-genre-v2.yaml", "fep",
        "H2-M1, genre_v2, Qwen3-8B (Hugging Face bf16)"),
)
ARMS: Dict[str, Arm] = {arm.key: arm for arm in ARM_LIST}
ARM_ORDER = [arm.key for arm in ARM_LIST]

# (control, arm): the pairs the disagreements are drawn from, in the order that breaks a
# tie between pairs. H2-M1 is paired with M1-fep, its clean control (same Qwen3-8B,
# same fep, no decoding), not with M3, whose structuring model is another one.
PAIRS: Tuple[Tuple[str, str], ...] = (("M3", "G2"), ("M3", "H2"), ("M3", "X2"),
                                      ("M1", "H2M1"))
DEFAULT_HAND_ARMS = ("M3", "G2", "H2", "X2")


# -- reading a run ----------------------------------------------------------------------

@dataclass(frozen=True)
class Row:
    """One episode of one run: what the selection needs from its eval.json."""

    verdict: str   # "pass", "fail" or "infra"
    code: str      # primary error type from stats/errors_episodes.csv ("" when it passed)
    case: str      # feasible / infeasible / mixed
    n_parts: int   # gold parts of the request


def load_run(run_dir: Path) -> Dict[str, Row]:
    """The episodes of one run folder, from ``*.eval.json`` plus the error type of the
    stats CSV. Returns ``{}`` when the folder is missing, so the caller can say which
    arm has no data instead of failing on a path."""
    if not run_dir.is_dir():
        return {}
    # 1. The error type and the part count of each episode, as the error report computed
    # them (the first stage-and-code that lost the episode; eval.json's own count leaves
    # the infeasible parts out). A run without the CSV has no error types, which the
    # caller turns into an error (nothing could be picked "per error type").
    stats: Dict[str, dict] = {}
    csv_path = run_dir / "stats" / "errors_episodes.csv"
    if csv_path.exists():
        with open(csv_path, encoding="utf-8", newline="") as handle:
            stats = {r["episode"]: r for r in csv.DictReader(handle)}
    # 2. The verdict of each episode, from its score: -1 is infrastructure.
    rows: Dict[str, Row] = {}
    for path in sorted(run_dir.glob("*.eval.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        score = data.get("score", 0)
        verdict = ml.verdict_of_score(score)
        stat = stats.get(data["episode"], {})
        rows[data["episode"]] = Row(
            verdict, stat.get("primary_code", ""), data.get("case", ""),
            int(stat.get("n_parts") or 0))
    return rows


def load_runs(harness: Path, keys: Sequence[str] = ARM_ORDER) -> Dict[str, Dict[str, Row]]:
    """Every arm's rows, ``{arm key: {episode: Row}}``. Exits with a message when an arm
    has no episodes or no error-type CSV, naming the folder and the command that fixes it."""
    runs: Dict[str, Dict[str, Row]] = {}
    for key in keys:
        folder = harness / ARMS[key].folder
        rows = load_run(folder)
        if not rows:
            sys.exit(f"{key}: no *.eval.json in {folder}")
        if not (folder / "stats" / "errors_episodes.csv").exists():
            sys.exit(f"{key}: no stats/errors_episodes.csv; run "
                     f"`python -m tests.homebench.error_report {folder}` first")
        runs[key] = rows
    return runs


# -- the pool of disagreements ------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One disagreement of one pair: control and arm reach different verdicts."""

    episode: str
    control: str
    arm: str
    error_type: str   # primary code of the side that fails
    direction: str    # "fixed": the arm passes what the control fails; "broken": reverse
    n_parts: int
    case: str


def build_pool(runs: Dict[str, Dict[str, Row]]) -> List[Entry]:
    """Every disagreement of every pair, infrastructure left out (an episode scored as
    infrastructure in either run, or whose failing side has an ``infra_*`` or no error
    type). Sorted by (pair order, episode) so the later draws do not depend on the
    dictionaries' order."""
    pool: List[Entry] = []
    for control, arm in PAIRS:
        for episode in sorted(runs[control]):
            a, b = runs[control][episode], runs[arm].get(episode)
            if b is None or "infra" in (a.verdict, b.verdict) or a.verdict == b.verdict:
                continue
            # The failing side names the error type; its direction says whose it is.
            fixed = a.verdict == "fail"
            code = (a if fixed else b).code
            if not code or code.startswith("infra_"):
                continue
            pool.append(Entry(episode, control, arm, code, "fixed" if fixed else "broken",
                              a.n_parts, a.case))
    return pool


# -- the selection --------------------------------------------------------------------------

@dataclass(frozen=True)
class Pick:
    """One selected episode and the facts the report gives as its reason."""

    episode: str
    error_type: str
    control: str
    arm: str
    direction: str
    n_parts: int
    case: str
    rank: int          # of the error type, by number of disagreements (1 = most common)
    type_count: int    # disagreements of that type over all pairs
    n_candidates: int  # episodes the seeded draw chose from


def _prefer_small(entries: Sequence[Entry], max_parts: int) -> List[Entry]:
    """The entries of at most ``max_parts`` parts; all of them when none is that small.
    A 10-part request is slow to re-run (the GENRE arms spend minutes per part) and its
    trace is large, so small requests win when the type has one."""
    small = [e for e in entries if e.n_parts <= max_parts]
    return small or list(entries)


def select(pool: Sequence[Entry], max_types: int, max_parts: int,
           seed: int) -> Tuple[List[Pick], List[str]]:
    """One pick per error type for the ``max_types`` most common types; returns the picks
    and the types left out (most common first). The arm pair of each type is the one with
    the fewest picks so far, ties broken by ``PAIRS`` order; the episode is a seeded
    draw, so the result is the same on every run and each type's draw is independent."""
    # 1. Group by type and rank by size: the common errors are the ones worth showing.
    by_type: Dict[str, List[Entry]] = defaultdict(list)
    for entry in pool:
        by_type[entry.error_type].append(entry)
    ranked = sorted(by_type, key=lambda t: (-len(by_type[t]), t))
    kept, cut = ranked[:max_types], ranked[max_types:]
    # 2. One pick per kept type.
    picks: List[Pick] = []
    taken: set = set()
    per_arm: Counter = Counter()
    for rank, error_type in enumerate(kept, 1):
        usable = [e for e in by_type[error_type] if e.episode not in taken]
        if not usable:
            continue                       # every episode of the type is already picked
        small = _prefer_small(usable, max_parts)
        # 2a. The pair with the fewest picks so far among those that have the type.
        arm = min({e.arm for e in small}, key=lambda a: (per_arm[a], ARM_ORDER.index(a)))
        candidates = sorted((e for e in small if e.arm == arm), key=lambda e: e.episode)
        # 2b. The draw, seeded by (seed, type, arm) so it never depends on the other types.
        chosen = random.Random(f"{seed}:{error_type}:{arm}").choice(candidates)
        taken.add(chosen.episode)
        per_arm[arm] += 1
        picks.append(Pick(chosen.episode, error_type, chosen.control, chosen.arm,
                          chosen.direction, chosen.n_parts, chosen.case, rank,
                          len(by_type[error_type]), len(candidates)))
    return picks, cut


@dataclass(frozen=True)
class Extra:
    """A candidate the human may hand-pick for a meeting, with the reason it is listed."""

    episode: str
    error_type: str
    control: str
    arm: str
    direction: str
    n_parts: int
    case: str
    reason: str


def _extra_of(entry: Entry, reason: str) -> Extra:
    """An ``Entry`` as an ``Extra`` with its reason."""
    return Extra(entry.episode, entry.error_type, entry.control, entry.arm,
                 entry.direction, entry.n_parts, entry.case, reason)


def choose_extras(pool: Sequence[Entry], picks: Sequence[Pick], cut: Sequence[str],
                  runs: Dict[str, Dict[str, Row]], max_parts: int, seed: int,
                  count: int) -> List[Extra]:
    """Up to ``count`` candidates beyond the picks, three kinds, in this order:
    (a) one per error type that did not fit under the cap (at most 3), (b) arm breaks a
    case the control passed, one per type (at most 3; what the constraint costs), and
    (c) the three DeepSeek arms G2 / H2 / X2 do not agree on the episode (fill; the
    interesting ones for comparing methods). Seeded like ``select``."""
    taken = {p.episode for p in picks}
    extras: List[Extra] = []

    def add(entry: Entry, reason: str) -> None:
        """Append unless the episode is already a pick or an extra."""
        if entry.episode not in taken and len(extras) < count:
            taken.add(entry.episode)
            extras.append(_extra_of(entry, reason))

    def draw(entries: Sequence[Entry], key: str) -> Optional[Entry]:
        """A seeded draw among the unused entries, small requests first."""
        usable = [e for e in entries if e.episode not in taken]
        if not usable:
            return None
        small = sorted(_prefer_small(usable, max_parts), key=lambda e: (e.arm, e.episode))
        return random.Random(f"{seed}:extras:{key}").choice(small)

    # 1. (a) the types the cap cut.
    for error_type in list(cut)[:3]:
        entry = draw([e for e in pool if e.error_type == error_type], error_type)
        if entry:
            add(entry, f"error type `{error_type}` did not fit under the cap")
    # 2. (b) the arm breaks what the control passes, the types with the most such cases first.
    broken: Dict[str, List[Entry]] = defaultdict(list)
    for entry in pool:
        if entry.direction == "broken":
            broken[entry.error_type].append(entry)
    for error_type in sorted(broken, key=lambda t: (-len(broken[t]), t))[:3]:
        entry = draw(broken[error_type], f"broken:{error_type}")
        if entry:
            add(entry, f"{entry.arm} breaks a case {entry.control} passes "
                       f"({len(broken[error_type])} such cases of this type)")
    # 3. (c) the DeepSeek arms split: some pass, some fail, none infrastructure.
    split = []
    for entry in pool:
        if entry.control != "M3":
            continue
        verdicts = {runs[a].get(entry.episode, Row("infra", "", "", 0)).verdict
                    for a in ("G2", "H2", "X2")}
        if "infra" not in verdicts and len(verdicts) == 2:
            split.append(entry)
    entry = draw(split, "split")
    while entry and len(extras) < count:
        add(entry, "G2, H2 and X2 do not agree on this episode")
        entry = draw(split, f"split:{len(extras)}")
    return extras


# -- lists and hand picks ---------------------------------------------------------------------

def validate_hand_picks(ids: Sequence[str], arms: Sequence[str],
                        runs: Dict[str, Dict[str, Row]]) -> None:
    """Exits when a hand-picked id is not an episode of every arm it will be re-run on,
    so a typo fails here and not after an hour of re-running."""
    for episode in ids:
        missing = [a for a in arms if episode not in runs[a]]
        if missing:
            sys.exit(f"hand-picked episode {episode!r} is not in the run of: "
                     f"{', '.join(missing)}")


def build_lists(picks: Sequence[Pick], hand: Sequence[str],
                hand_arms: Sequence[str]) -> Dict[str, List[str]]:
    """The episodes each arm re-runs: a pick goes to its arm and its control, a hand
    pick to every arm of ``hand_arms``. Order is the picks' order, then the hand picks'."""
    lists: Dict[str, List[str]] = {key: [] for key in ARM_ORDER}

    def put(arm: str, episode: str) -> None:
        """Add once."""
        if episode not in lists[arm]:
            lists[arm].append(episode)

    for pick in picks:
        put(pick.control, pick.episode)
        put(pick.arm, pick.episode)
    for episode in hand:
        for arm in hand_arms:
            put(arm, episode)
    return lists


def write_outputs(curated: Path, meta: dict, picks: Sequence[Pick],
                  extras: Sequence[Extra], lists: Dict[str, List[str]]) -> List[Path]:
    """Write ``selection.json`` and one ``<where>_<arm>.txt`` per arm (one episode name
    per line, empty file when the arm has none). Returns the paths written."""
    curated.mkdir(parents=True, exist_ok=True)
    written = []
    payload = {**meta, "picks": [asdict(p) for p in picks],
               "extras": [asdict(e) for e in extras], "lists": lists}
    path = curated / "selection.json"
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", "utf-8")
    written.append(path)
    for key, episodes in lists.items():
        path = curated / f"{ARMS[key].where}_{key}.txt"
        path.write_text("".join(f"{e}\n" for e in episodes), "utf-8")
        written.append(path)
    return written


# -- the report -------------------------------------------------------------------------------

def _cell(runs: Dict[str, Dict[str, Row]], arm: str, episode: str) -> str:
    """One arm's verdict on an episode, with its error type when it failed."""
    row = runs[arm].get(episode)
    if row is None:
        return "-"
    return "pass" if row.verdict == "pass" else f"{row.verdict} {row.code}".strip()


def _verdict(row: Optional[Row]) -> str:
    """A run's verdict on an episode with its error type when it failed, ``-`` if none."""
    return f"{row.verdict} {row.code}".strip() if row else "-"


def _why(pick: Pick) -> str:
    """The reason a pick is in the set, from the facts ``select`` recorded."""
    side = ("fixed by " if pick.direction == "fixed" else "broken by ") + pick.arm
    return (f"type #{pick.rank} by size ({pick.type_count} disagreements); "
            f"pair {pick.control}->{pick.arm} had the fewest picks; drawn from "
            f"{pick.n_candidates} candidate(s); {side}")


def rerun_state(harness: Path, lists: Dict[str, List[str]]) -> List[dict]:
    """What exists on disk for each re-run: the arm's ``rerun.*`` folder, and per episode
    the verdict of the re-run next to the original run's, and whether the trace is whole."""
    state = []
    for key, episodes in lists.items():
        folder = harness / ARMS[key].rerun_folder
        original = load_run(harness / ARMS[key].folder)
        done = load_run(folder)
        for episode in episodes:
            trace = folder / "_trace" / f"{episode}.trace.json"
            calls, complete = None, None
            if trace.exists():
                head = json.loads(trace.read_text(encoding="utf-8")).get("capture", {})
                calls, complete = head.get("calls"), head.get("complete")
            state.append({"arm": key, "episode": episode, "folder": folder,
                          "original": original.get(episode), "rerun": done.get(episode),
                          "calls": calls, "complete": complete})
    return state


def render_report(meta: dict, picks: Sequence[Pick], extras: Sequence[Extra],
                  cut: Sequence[str], lists: Dict[str, List[str]],
                  runs: Dict[str, Dict[str, Row]], state: Sequence[dict]) -> str:
    """The markdown of ``curated_selection.md``: parameters, the picks with their reasons
    and every arm's verdict, the extra candidates, the lists, and the re-run state."""
    out: List[str] = []
    out.append("# Curated re-run selection (Episode Replay Viewer)\n")
    out.append("Generated by `tests/homebench/curated_selection.py`; re-run it to "
               "regenerate this file and `tests/homebench/curated/`. Nothing here "
               "calls an LLM.\n")
    # 1. Parameters.
    out.append("## 1. How the episodes were chosen\n")
    out.append(f"- Pairs (control -> arm): {', '.join(f'{a}->{b}' for a, b in PAIRS)}. "
               f"A disagreement is an episode the two runs score differently, neither "
               f"scored as infrastructure; `infra_*` error types are never candidates.")
    out.append(f"- Error type = `primary_code` of the failing side "
               f"(`stats/errors_episodes.csv`). The eval.json `error_type` has only "
               f"three values (Goal Failure, Not Reported Infeasible, Infrastructure), too "
               f"coarse for 10-15 episodes.")
    out.append(f"- Pool: {meta['pool_size']} disagreements "
               f"({', '.join(f'{k} {v}' for k, v in meta['pool_by_pair'].items())}), "
               f"{meta['types_total']} error types. The {meta['max_types']} most common "
               f"types get one episode each; seed {meta['seed']}; requests of at most "
               f"{meta['max_parts']} parts are preferred.")
    out.append("- H2-M1 is paired with M1-fep (its clean control), not M3: its structuring "
               "model is Qwen3-8B, so an M3 pair would compare two different models.")
    hand = meta["hand_picks"]
    given = (f"{', '.join(hand)} (arms {', '.join(meta['hand_arms'])})" if hand
             else "none given (`--pick id1,id2`)")
    out.append(f"- Hand-picked: {given}.\n")
    # 2. The picks.
    arms_shown = ["M3", "G2", "H2", "X2", "M1", "H2M1"]
    out.append("## 2. Selected episodes\n")
    out.append("Verdict of every arm on the episode in the original runs (`fail <type>`; "
               "`-` = not in that run).\n")
    out.append("| # | episode | error type | pair | direction | parts | case | "
               + " | ".join(arms_shown) + " | why |")
    out.append("|---|---|---|---|---|---|---|" + "---|" * len(arms_shown) + "---|")
    for i, p in enumerate(picks, 1):
        out.append(f"| {i} | `{p.episode}` | `{p.error_type}` | {p.control}->{p.arm} | "
                   f"{p.direction} | {p.n_parts} | {p.case} | "
                   + " | ".join(_cell(runs, a, p.episode) for a in arms_shown)
                   + f" | {_why(p)} |")
    out.append(f"\nTypes that did not fit under the cap: "
               f"{', '.join(f'`{t}`' for t in cut) or 'none'}.\n")
    # 3. Extras.
    out.append("## 3. Extra candidates for hand-picking\n")
    out.append("Not re-run. Pass any of them as `--pick` (and re-run the lists) to "
               "include it.\n")
    out.append("| episode | error type | pair | direction | parts | case | reason |")
    out.append("|---|---|---|---|---|---|---|")
    for e in extras:
        out.append(f"| `{e.episode}` | `{e.error_type}` | {e.control}->{e.arm} | "
                   f"{e.direction} | {e.n_parts} | {e.case} | {e.reason} |")
    # 4. Lists.
    out.append("\n## 4. Lists (one episode per line in `tests/homebench/curated/`)\n")
    out.append("| arm | where | list | episodes | config | re-run folder |")
    out.append("|---|---|---|---|---|---|")
    for key in ARM_ORDER:
        arm = ARMS[key]
        out.append(f"| {key} | {arm.where} | `{arm.where}_{key}.txt` | {len(lists[key])} | "
                   f"`{arm.config}` | `{arm.rerun_folder}` |")
    # 5. Re-run state.
    out.append("\n## 5. Re-run state on this machine\n")
    out.append("A re-run is not the original run (another machine, another day, Ollama "
               "is not bit-reproducible): the verdict can differ, which is why the viewer "
               "labels it \"re-run\".\n")
    out.append("| arm | episode | original | re-run | same verdict | trace calls | complete |")
    out.append("|---|---|---|---|---|---|---|")
    done = same = 0
    for s in state:
        if not s["folder"].is_dir():
            continue
        orig, again = s["original"], s["rerun"]
        # A re-run counts once it is scored; "same" compares the verdicts, not the codes.
        match = bool(orig and again and orig.verdict == again.verdict)
        done += again is not None
        same += match
        out.append(f"| {s['arm']} | `{s['episode']}` | {_verdict(orig)} | "
                   f"{_verdict(again) if again else 'not run'} | "
                   f"{'yes' if match else 'no' if again else '-'} | "
                   f"{s['calls'] if s['calls'] is not None else '-'} | "
                   f"{s['complete'] if s['complete'] is not None else '-'} |")
    if done:
        out.append(f"\nSame verdict as the original run: {same} of {done} re-runs. The "
                   f"episodes were chosen because two runs disagreed on them, so they are "
                   f"the flaky ones: an example picked as \"arm breaks it\" may pass in "
                   f"the re-run, and the viewer shows what the re-run did, not the original.")
    # 6. The commands of the local re-runs, from the arm table so they cannot drift from it.
    out.append("\n## 6. Local re-run commands (Ollama on the laptop, no API cost)\n")
    out.append("Folders are written under `tests/homebench/results/harness/` (git-ignored). "
               "The harness skips episodes already recorded, so a repeat is a no-op; for a "
               "fresh run delete the `rerun.*` folder first. `error_report` adds the error "
               "types that section 5 shows for the re-runs (no LLM call).\n")
    out.append("```bash")
    for key in ARM_ORDER:
        arm = ARMS[key]
        if arm.where != "local":
            continue
        out.append(f"venv/Scripts/python.exe -m tests.simuhome.bench.harness "
                   f"--config {arm.config} \\\n"
                   f"    --out tests/homebench/results/harness --capture "
                   f"--out-prefix {RERUN_PREFIX} \\\n"
                   f"    --episodes \"$(paste -sd, tests/homebench/curated/local_{key}.txt)\"")
        out.append(f"venv/Scripts/python.exe -m tests.homebench.error_report "
                   f"tests/homebench/results/harness/{arm.rerun_folder}")
    out.append("```")
    return "\n".join(out) + "\n"


# -- command line -----------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    """Select, write the lists and the report; print what was written."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--harness", type=Path, default=HARNESS, help="results/harness dir")
    parser.add_argument("--out-dir", type=Path, default=CURATED, help="lists and JSON")
    parser.add_argument("--report", type=Path, default=REPORT, help="markdown report")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--max-types", type=int, default=12,
                        help="error types kept, one episode each (default 12)")
    parser.add_argument("--max-parts", type=int, default=4,
                        help="prefer requests of at most this many parts (default 4)")
    parser.add_argument("--extras", type=int, default=8, help="extra candidates (default 8)")
    parser.add_argument("--pick", default="", help="hand-picked episode ids, comma-separated")
    parser.add_argument("--pick-arms", default=",".join(DEFAULT_HAND_ARMS),
                        help="arms the hand picks are re-run on")
    args = parser.parse_args(argv)

    # 1. Read the runs and build the pool.
    runs = load_runs(args.harness)
    pool = build_pool(runs)
    hand = [e.strip() for e in args.pick.split(",") if e.strip()]
    hand_arms = [a.strip() for a in args.pick_arms.split(",") if a.strip()]
    unknown = [a for a in hand_arms if a not in ARMS]
    if unknown:
        sys.exit(f"unknown arm(s) in --pick-arms: {', '.join(unknown)}")
    validate_hand_picks(hand, hand_arms, runs)
    # 2. Select, then the extras, then the lists.
    picks, cut = select(pool, args.max_types, args.max_parts, args.seed)
    extras = choose_extras(pool, picks, cut, runs, args.max_parts, args.seed, args.extras)
    lists = build_lists(picks, hand, hand_arms)
    # 3. Write.
    meta = {"seed": args.seed, "max_types": args.max_types, "max_parts": args.max_parts,
            "pairs": [list(p) for p in PAIRS], "pool_size": len(pool),
            "pool_by_pair": {f"{c}->{a}": sum(1 for e in pool if (e.control, e.arm) == (c, a))
                             for c, a in PAIRS},
            "types_total": len({e.error_type for e in pool}), "cut_types": cut,
            "hand_picks": hand, "hand_arms": hand_arms}
    written = write_outputs(args.out_dir, meta, picks, extras, lists)
    state = rerun_state(args.harness, lists)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(render_report(meta, picks, extras, cut, lists, runs, state),
                           encoding="utf-8")
    for path in [*written, args.report]:
        sys.stdout.write(f"wrote {path}\n")
    sys.stdout.write("episodes per arm: "
                     + ", ".join(f"{k} {len(v)}" for k, v in lists.items()) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
