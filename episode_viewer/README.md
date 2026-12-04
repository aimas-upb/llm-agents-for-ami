# Episode Replay Viewer: the dataset and how to get it

The viewer replays HomeBench and SimuHome episodes step by step and compares runs. It reads result
folders, graph dumps and derived metric tables that are too large for git (about 1.1 GB unpacked,
about 80 MB as one download). They are published as one **dataset version** per release in a private
repo, `aimas-upb/llm-agents-for-ami-data`. This file has two parts: [For the reviewer](#for-the-reviewer-get-the-dataset-and-start-the-viewer)
(read-only access, no experiment is re-run) and [For the author](#for-the-author-cut-a-new-dataset-version).

Other viewer docs: [frontend_readme.md](frontend_readme.md) (what each panel shows),
[backend_api.md](backend_api.md) (endpoints).

---

## For the reviewer: get the dataset and start the viewer

Everything runs on your machine, on `127.0.0.1`. Nothing is uploaded and no LLM is called.

### 1. Prerequisites

| What | Why |
|---|---|
| **Python 3.12** and **git** | 3.12 is the version the project is developed and tested with. The fetch script alone needs only the Python standard library. |
| **A checkout of this repo**, at the commit named in the release notes | The viewer is code in this repo; the dataset only holds data. The commit is printed again by the fetch script. |
| **Eight Python packages** (below) | To run the viewer. |
| **The SimuHome benchmark folder**, `../SimuHome/data/benchmark` | See below. |
| **A read-only GitHub token** | To download from the private data repo (section 2). |

Install the packages in a virtual environment (any environment will do; the project's own is the conda
`ami-agents`, see [docs/installation.md](../docs/installation.md)):

```bash
python -m venv .venv                     # Linux / macOS: python3 -m venv .venv
# Windows: .venv\Scripts\activate        Linux / macOS: source .venv/bin/activate
pip install fastapi uvicorn rdflib pyyaml openai spade owlready2 greenlet
```

On Debian / Ubuntu `python -m venv` fails with "ensurepip is not available" until the system package is
installed: `sudo apt install python3-venv` (`python3.12-venv` for a 3.12 interpreter).

`fastapi` and `uvicorn` serve the viewer; `rdflib` and `pyyaml` read the graphs and the configs.
`openai`, `spade`, `owlready2` and `greenlet` are needed only because the code that builds the **context
graph** imports them: the viewer makes no LLM call and opens no XMPP connection. (`greenlet` is not pulled
in by `spade` or by SQLAlchemy 2.1, which `spade` needs: without it `import spade` fails.) Without these
four the viewer still starts and everything works except the context graph, which says
`could not be built: ModuleNotFoundError` or `... requires that the Python 'greenlet' library is
installed`. (If you prefer one install, the repo's `requirements.txt` contains all of these except
`fastapi`, `uvicorn` and `greenlet`.)

**Why the SimuHome clone.** Each SimuHome episode is a JSON file in SimuHome's own benchmark folder, and
that file holds the home the episode started from. The viewer reads it for the Home tab (initial state
and the diff) and for the graph of SimuHome episodes. The dataset does not carry those files (they
belong to the public SimuHome project). Without them a SimuHome episode shows
`initial state unavailable: simuhome benchmark folder not found`; the steps and the metrics still work.
Put the clone **next to** this repo's folder (the viewer looks for `../SimuHome/data/benchmark`):

```bash
git clone --depth 1 https://github.com/holi-lab/SimuHome.git ../SimuHome
```

or keep it anywhere and set `EPISODE_VIEWER_SIMUHOME_BENCHMARK` to its `data/benchmark` folder. The clone was
checked against the author's copy at SimuHome commit `83d28837` (2026-04-08), and the two benchmark folders
were identical; if upstream ever changes `data/benchmark`, use that commit. HomeBench's
benchmark (`tests/homebench/ecai400/`) is already in this repo, so there is nothing to clone for it.

### 2. A read-only token

1. Ask the author to add your GitHub account to `aimas-upb/llm-agents-for-ami-data` with the **Read** role,
   and accept the invitation GitHub sends you.
2. Create a fine-grained token: GitHub, *Settings*, *Developer settings*, *Personal access tokens*,
   *Fine-grained tokens*, *Generate new token*. Resource owner `aimas-upb` (an organisation owner may have
   to approve it), *Only select repositories*: `llm-agents-for-ami-data`; repository permission
   **Contents: Read-only**, nothing else. Give it a short expiry (30 days is plenty) and delete it when you are done.
3. Put it in an environment variable of the shell you will run the fetch in. It is read from there and is
   never printed, logged or written to disk by the script; there is deliberately no command-line option for it
   (an argument shows up in the process list and in the shell history).

```powershell
# PowerShell
$env:LLM_AGENTS_DATA_TOKEN = "github_pat_..."
```
```bash
# bash
read -rs LLM_AGENTS_DATA_TOKEN && export LLM_AGENTS_DATA_TOKEN
```

### 3. Fetch, verify, unpack

From the repo root, on the commit named in the release notes. The commit is on the branch
`ami-hmas-semantic-fep`, not on the default branch, so a fresh clone needs the branch named:

```bash
git clone --branch ami-hmas-semantic-fep https://github.com/aimas-upb/llm-agents-for-ami.git
cd llm-agents-for-ami && git checkout <commit>       # an existing checkout: git fetch && git checkout <commit>
```

Then:

```bash
python -m episode_viewer.fetch_dataset --tag dataset-v1
```

(`dataset-v1` is the release tag the author sends you.) The script:

1. downloads `SHA256SUMS` and the archive (`ami-viewer-dataset-<version>.tar.gz`; split into `.part001`,
   `.part002` ... only if it would pass GitHub's 2 GB asset limit) with the GitHub REST API; if the GitHub CLI
   `gh` is on your PATH it uses `gh release download` instead (`--method api` forces the REST API);
2. checks the archive against `SHA256SUMS`, then **every file inside** against the checksums in the dataset's
   own `manifest.json`. Nothing is written into the repo until all of it matches, so a damaged or tampered
   download leaves your checkout untouched;
3. unpacks into the paths the viewer already reads (`tests/homebench/results/`, `tests/simuhome/bench/results/`,
   `tests/homebench/results/graphs/`, `tests/simuhome/results/graphs/`, `tests/results/dataset/`), about 22,700
   files. All of them are git-ignored, so `git status` stays clean. An identical existing file is skipped; a
   file that differs stops the run before anything is written, unless you pass `--force`. Running it twice is safe;
4. prints the **code commit** the dataset was built from, and a `WARNING` if your checkout is on another
   commit (the viewer code may then not match the data), or if the dataset was built from a working tree with
   uncommitted changes.

Useful variants: `--verify-only` (download and check, unpack nothing), `--from-file ami-viewer-dataset-v1.tar.gz`
(an archive already on disk, with `SHA256SUMS` next to it: no network, no token), `--dest DIR` (unpack somewhere
other than the repo root). A failure prints one line and exits with status 1; it never prints a traceback or your token.
Keep the repo's folder path short: the longest path in the bundle is 123 characters, and Windows limits a
full path to 260.

To check by hand, put the downloaded files in one folder and run `sha256sum -c SHA256SUMS`
(PowerShell: `Get-FileHash -Algorithm SHA256 <file>` and compare with `SHA256SUMS`).

### 4. Start the viewer

```bash
python -m episode_viewer.server          # opens http://127.0.0.1:8770/ ; --no-browser, --port N
```

The experiment list shows the 24 runs of the dataset (20 HomeBench, 4 SimuHome), plus the five captured
re-runs, which hold the full prompts and replies. Every experiment is listed by a **name** that says what it is
(`Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)`); the short label of the written reports (`G2`) follows it in
brackets, and choosing an experiment without an episode, or pressing **Full configuration**, shows everything it ran
with: the model of every step, the decoding and the other settings, the hardware, and how it differs from the free
baseline. The top bar switches between **Replay** (one episode,
step by step) and **Metrics** (<http://127.0.0.1:8770/#/metrics>): the run catalog, one run's panels, and
three comparison modes (side by side, paired against a baseline, grouped by one dimension), with a
glossary behind every "?" and a click on any cell listing its episodes. The **experiment matrix**
(<http://127.0.0.1:8770/#/metrics/matrix>) puts two settings (default: structuring model by decoding) on the rows
and columns of a grid, one suite at a time, and shows which combinations were run (the pass rate), which were run
only partially or on another episode set (`~rate`, not comparable), which were **not run** (a gap) and which
**cannot exist** (n/a, the reason is in the cell). A click on a cell lists its runs. The same tables are served by the
`/api/metrics/...` endpoints, which you can try at <http://127.0.0.1:8770/docs> (`/api/metrics/status`
tells you which dataset version is loaded). What each panel means is in [frontend_readme.md](frontend_readme.md).
Run the command from the repo root, with the virtual environment of section 1 active. (The browser
smoke test `episode_viewer/capture_screenshots.py` is not needed to use the viewer; it also needs
`pip install websockets` and an Edge or Chrome, and its `other` scenario opens a run that is not in the
dataset, so it fails on that step on a fresh clone.)

### Which commit to check out

The one in the release notes and in the fetch script's last lines (`code commit: ...`). The viewer code
must match the dataset, because the tables are read by that commit's code and the run records were written
by the harness of that commit.

### Getting new experiments later

A new batch of runs reaches you as a **new dataset version** (`v2`, ...) and, usually, a new code commit.

1. `git fetch && git checkout <new commit>` (the one the author sends and the fetch script prints).
2. Fetch the new version over the old one **with `--force`**:
   `python -m episode_viewer.fetch_dataset --from-file <path>/ami-viewer-dataset-v2.tar.gz --force`
   (or `--tag dataset-v2`). Without `--force` it stops with `N existing file(s) differ from the bundle`
   and writes nothing, because `manifest.json` and the tables always change between versions. With it,
   the archive is checked in full first; files that are identical are skipped, so only the new runs and
   the changed tables are written (measured on a test bundle: a new run plus a changed table wrote
   4 files and skipped 9). Old runs stay.
3. Reload the page. The server does not need a restart: the Metrics tab re-reads the dataset when its
   `manifest.json` changes, and the Replay tab lists the run folders on every request.

`/api/metrics/status` shows which version is loaded.

**A run of your own** (a result folder you produced yourself, not part of a release): copy the folder
into `tests/homebench/results/harness/` (HomeBench) or `tests/simuhome/bench/results/` (SimuHome), or point
`EPISODE_VIEWER_HOMEBENCH_RESULTS` / `EPISODE_VIEWER_SIMUHOME_RESULTS` at another folder of runs, and reload.
It appears in the **Replay** tab (kind `other`, a name worked out from its `run.json`, no report label) with its
episodes and **Full configuration**. It does **not** appear in the Metrics tab or the matrix: those read only the
runs listed in `tests/simuhome/bench/arm_registry.json`, built into the dataset (see "For the author").

---

## For the author: cut a new dataset version

A dataset version is one release of the private data repo, tagged `dataset-<version>`, built from one code
commit. A new batch of runs means a new version (`v2`, ...); old releases stay.

### Prerequisites

- **The branch is pushed** (`git push origin ami-hmas-semantic-fep`): the reviewer checks out the commit
  recorded in the dataset, so it has to exist on the remote.
- **Everything that defines the metrics or produced the runs is committed**, XGrammar decoding code and the
  variant files included. The packaging script refuses otherwise (the exact paths are `GUARDED_PATHS` in
  `package_bundle.py`: the code the dataset build imports, plus `ami_agents/`, the two `variants/` folders and
  `genre_server.py`).
- **Every in-scope run is complete** (`arm_registry.json`); the dataset build stops on an unlabelled, missing or
  wrongly sized run.
- **The private data repo exists** (`aimas-upb/llm-agents-for-ami-data`, visibility *Private*) and the reviewer is a
  collaborator with the Read role. A script never creates it.
- **A token of yours that can read that repo**, in `LLM_AGENTS_DATA_TOKEN` (or name another variable with
  `--token-env`): the packaging script asks the REST API whether the repo is private, and a private repo answers
  404 to a reader without access.

### Steps

```bash
# 1. build the tables, the glossary and the manifest at the commit you are releasing (about 35 s)
python -m episode_viewer.dataset_build --dataset-version v1

# 2. package it (about 30 s, writes tests/results/release/v1/, uploads nothing)
python -m episode_viewer.package_bundle --target-repo aimas-upb/llm-agents-for-ami-data
```

Step 2 writes `ami-viewer-dataset-v1.tar.gz`, `SHA256SUMS` and `RELEASE_NOTES.md`, checks the archive with the same
code the reviewer runs, and **prints the exact commands for the rest**; the last step is yours:

```bash
# 3. create the release on the private repo and attach the files (the command is printed with your paths)
gh release create dataset-v1 --repo aimas-upb/llm-agents-for-ami-data \
    --title "Episode viewer dataset v1" --notes-file tests/results/release/v1/RELEASE_NOTES.md \
    tests/results/release/v1/ami-viewer-dataset-v1.tar.gz tests/results/release/v1/SHA256SUMS

# 4. check the upload the way the reviewer will (the printed dry run)
python -m episode_viewer.fetch_dataset --repo aimas-upb/llm-agents-for-ami-data --tag dataset-v1 --verify-only
```

Then send the reviewer the tag, the code commit and a link to this file.

### Adding a new experiment to the dataset

The Metrics tab and the matrix show only the runs of `tests/simuhome/bench/arm_registry.json`. For a new run
folder under `tests/homebench/results/harness/` or `tests/simuhome/bench/results/`:

1. **Add an entry to `runs`** in the registry: copy the entry of a similar run of the same suite and change `label`,
   `folder` (repo-relative, under the suite's results root), `description`, the `models` (all seven steps), `decoding`,
   `structuring_serving`, `hardware`, `expected_episodes` and `label_source` (`hand_decided`). `family` must agree with
   suite and decoding. A model name that `CANONICAL_MODELS` in `arm_registry.py` does not know (for example
   `gemma3-1b-16k`, the Gemma 3 1B of the `M1-gemma1B` variants) is an error until it is added there.
2. **Check it**: `python -m episode_viewer.dataset_build --dataset-version v2` stops, naming every problem, when
   the registry is invalid, the folder is unlabelled, the run's `run.json` disagrees with the entry (models, decoding,
   settings) or the episode count is wrong (`--allow-partial` builds a partial run as `flagged` instead).
3. **Commit** the registry, any new variant files and the code that produced the run (the guarded paths), then
   package as above. The commit has to be pushed (or bundled) for the reviewer.
4. The unit tests that count the real dataset (24 runs in `test_dataset_build` and `test_metrics_endpoints`, 20
   HomeBench runs in `test_metrics_matrix`) need their numbers updated.

A folder under a results root that is in neither `runs`, `aliases` nor `excluded` stops the build; list a run you
leave out in `excluded` with the reason.

What the packaging script refuses (exit status 2, nothing written):

- **uncommitted changes** under `GUARDED_PATHS` (`--allow-dirty` packages anyway and records the dirty paths in the
  manifest and in the release notes: for tests, not for a release you send out);
- a manifest built at **another commit than HEAD**, or with the version `unreleased`, or without file checksums;
- run files that **changed after the build**, files the manifest lists that are gone, or new files in a run
  folder (the dataset is stale: rebuild it);
- a **public target**: with `--target-repo owner/name` it asks the GitHub API and aborts unless the repo is
  private (a 404, an error, or no network also abort: unverifiable is not private). `aimas-upb/llm-agents-for-ami`,
  the public code repo, is refused before any request, whatever its visibility and however it is spelled.

Without `--target-repo` the visibility is not checked and the printed steps say so.
