# Episode Replay Viewer v3, slice 4: packaging, fetch-and-verify, README

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the session's
launch folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`; nothing was changed
there). Plan task: `plan_20261128_episode_replay_viewer_v3:task_7`. Nothing uploaded, no repo created, nothing
pushed; `demo_viewer/` untouched; every run folder read-only.

[measured] = checked in this session by running it; [read] = taken from code or documents; [not verified] = said
as such.

## 0. Result in nine lines

1. **Packaging script**, `python -m episode_viewer.package_bundle` (`episode_viewer/package_bundle.py`): builds the
   full bundle of one dataset version into `tests/results/release/<version>/`: `ami-viewer-dataset-<version>.tar.gz`
   (split into `.partNNN` only above `--max-asset-bytes`, default 2,000,000,000), `SHA256SUMS`, `RELEASE_NOTES.md`.
   It uploads nothing and prints the exact manual steps.
2. **Fetch-and-verify script**, `python -m episode_viewer.fetch_dataset` (`episode_viewer/fetch_dataset.py`):
   standard library only, imports nothing from the repo. Downloads through the GitHub REST API with a token from
   `LLM_AGENTS_DATA_TOKEN`, or `gh release download` when `gh` is on PATH, or reads a local `--from-file`.
3. **Measured bundle**: **78,840,393 bytes compressed (78.8 MB, 75.2 MiB)**, 22,732 files, 1,079,115,730 bytes
   raw plus the manifest; packaged and self-verified in 26.6 s (level 9). No split needed (2 GB limit).
4. **The real run**: the dirty-tree guard refused the author's actual tree (19 uncommitted paths: XGrammar code and
   variant files); the real GitHub API answered 404 for `aimas-upb/llm-agents-for-ami-data` and the script refused
   ("unverifiable is not private").
5. **Fresh-clone walkthrough** [measured]: a local clone of the branch, a clean venv, the bundle unpacked by the
   fetch script (verify 3.5 s, unpack 18.2 s, `git status` clean), the viewer started and queried. It found two
   facts the README needed (section 4).
6. **README** (`episode_viewer/README.md`, English): the reviewer's part (prerequisites, token, fetch, verify,
   start, which commit) and the author's part (how to cut a new dataset version). One row added to the root
   README's documentation table.
7. **Tests**: 80 new tests, all pass (38 fetch, 42 packaging). Eight protections were removed one at a time; each
   removal made a test fail (section 6).
8. **Whole `tests/unit`**: 2,416 passed, **3 failed**, 5 skipped (10 min 12 s). The 3 failures are the same ones
   slices 1b and 2 reported (section 6); none touches this slice.
9. **Not verified**: the token instructions against the real private repo (it does not exist yet), Linux, any
   Python other than 3.12 (section 8).

## 1. Scripts and CLI

### `package_bundle`

```
python -m episode_viewer.dataset_build --dataset-version v1                         # first: the build
python -m episode_viewer.package_bundle [--dataset DIR] [--out DIR] [--dataset-version V]
                                        [--target-repo owner/name] [--allow-dirty]
                                        [--max-asset-bytes N] [--compresslevel 1-9]
                                        [--token-env NAME] [--api-base URL]
```

Defaults: `--dataset` = `EPISODE_VIEWER_DATASET` or `tests/results/dataset`; `--out` = `tests/results/release`
(new `.gitignore` entry); the version is the manifest's. Exit status 0, or 2 on a refusal (message on stderr,
nothing written, no partial output left behind).

What goes into the archive: `manifest.json` first, then every file the manifest lists, in path order, at the
repo-relative path the viewer reads (`config.py` defaults): the 24 run folders, the HomeBench and SimuHome graph
dumps, the five `rerun.*` curated trace folders, and the tables and glossary under `tests/results/dataset/`. The
archive's manifest is the build's manifest plus a `release` block (`episode-dataset-release/1`: tag, packaging time,
commit, `allow_dirty`, `dirty_paths`, whether the manifest's commit equals HEAD); the build's own file is not
modified. The archive is reproducible (fixed mtime from `built_at`, fixed owner and mode, gzip header without name or
time): a test packages twice and compares bytes.

Refusals, all before the first archive byte, each with a test:

| refusal | rule |
|---|---|
| uncommitted changes | `git status` under `GUARDED_PATHS`: the files the dataset build imports (`METRIC_PATHS`, 27 entries) plus the code that produced the runs (`RUN_CODE_PATHS`: `ami_agents/`, both `variants/` folders, `genre_server.py`). `--allow-dirty` packages anyway and records the dirty paths in the manifest and the notes |
| stale or unreleasable manifest | built at a commit other than HEAD, version `unreleased` or malformed, version differing from `--dataset-version`, no file checksums (`--no-bundle-hash`) |
| stale data | a listed file whose checksum changed, a listed file gone, a new file inside a run or curated folder (a new file in a graph dump is only a warning) |
| public target | `--target-repo owner/name` (also a `github.com` URL, with or without `.git`): `aimas-upb/llm-agents-for-ami` is refused **before any request**, in any spelling or case; otherwise one anonymous or token GET of `/repos/{owner}/{name}`, and anything but `private: true` aborts, including 404, 401, 403, no network, and a repo whose `full_name` resolves to the public repo |
| existing output | the release folder already holds files |

After writing, the archive is verified by the same `verify_archive` the professor runs; a failure deletes the
output. The script runs only `git` as a subprocess and sends only GET requests (a test records both). It prints
the manual steps (create the private repo, add the reader, check the sums, `gh release create` with the real paths,
check visibility, a fetch dry run, tell the professor).

### `fetch_dataset`

```
python -m episode_viewer.fetch_dataset --tag dataset-v1                     # download, verify, unpack
python -m episode_viewer.fetch_dataset --from-file X.tar.gz [--sums F]      # offline (SHA256SUMS beside it)
   [--repo owner/name] [--asset NAME] [--dest DIR] [--force] [--verify-only]
   [--method auto|api|gh] [--token-env NAME] [--api-base URL]
```

`--dest` defaults to the repo root. There is no `--token` option (argument parsing has `allow_abbrev` off, so
`--token VALUE` is not read as `--token-env VALUE` either). Exit 0, or 1 with one line on stderr.

Order of work: assets (`SHA256SUMS` first; it names the archive or the parts) -> each asset against
`SHA256SUMS` (a split bundle also as a whole, from the `# joined:` line) -> **every file inside against the
manifest** (extra, missing, wrong size or hash, unsafe path, link member: all refused) -> conflicts decided before
writing (identical existing file: skipped; differing file: stop, nothing written, unless `--force`) -> unpack
file by file through `<name>.fetching`, hashed again on the way -> report the commit. Nothing reaches the checkout
until everything verified.

Commit report: `code commit: <sha> (branch ...)`, `check it out with: git fetch && git checkout <sha>`, and a
`WARNING` (stderr) when HEAD differs, when the HEAD cannot be read, or when the dataset was built from a dirty tree.

## 2. The token never leaves

The token is read from the environment only. One `Redactor` (exact token, URL-quoted token, and anything shaped like a
GitHub token) is shared by everything that can print:

* HTTP errors: status, a hint and GitHub's own `message` field, never headers; the message goes through the redactor;
* **redirects**: asset downloads redirect to a storage host, and `urllib` would forward the `Authorization` header
  there. A redirect handler drops it whenever scheme, host or port changes. The asset URL is built from the asset id,
  never taken from the API's JSON, so a crafted answer cannot steer the token elsewhere;
* the token is refused over plain `http` unless the host is loopback (the tests);
* `gh`: the token goes in `GH_TOKEN`, not on the command line; its error output is redacted;
* logging: a filter on the module's logger and on every root handler; exceptions are logged as redacted type and message;
* `main` catches everything and prints `type: redacted message`; **no traceback is ever printed**;
* nothing is written to disk except the verified bundle files and a temporary folder removed in `finally`.

## 3. Measured bundle size [measured]

Dataset rebuilt into a temporary folder (`dataset_build --out ... --dataset-version v0-measure`, 35 s; the author's
`tests/results/dataset` was not touched), then packaged with `--allow-dirty` (the tree is dirty):

| quantity | value |
|---|---|
| files in the archive | 22,732 (22,731 listed + `manifest.json`) |
| raw bytes listed in the manifest | 1,079,115,730 (1.005 GiB); 1,081.8 MB written on unpack |
| **archive, tar.gz level 9** | **78,840,393 bytes (78.8 MB, 75.2 MiB)** |
| sha256 | `96dc956861c54664cf330e63f70d95a4ba75db40a97f606aa1b9ac201c243a90` |
| packaging time, including the self-check | 26.6 s |
| fetch: verify all 22,732 files / unpack | 3.5 s / 18.2 s |
| longest path in the bundle | 123 characters |

The slice 2 report measured 80.9 MB at level 9 for a streamed tar; this archive is 2 MB smaller, plausibly because
it is sorted by path (similar files sit together). The 78.8 MB is one asset, far under 2 GB, so `.part` splitting did
not trigger on the real data; it is tested with a small limit.

## 4. Fresh-clone walkthrough [measured]

A local `git clone` of the branch (commit `0673306f`) into a temporary folder, a new venv, the bundle unpacked by
`fetch_dataset --from-file`, the viewer started with `python -m episode_viewer.server` and queried.

* **Dependencies.** `fastapi` is in **neither** `requirements.txt` nor `agents-requirements.txt` (only in the
  Home Assistant requirements); `uvicorn` is only in the second. In a venv with `fastapi uvicorn rdflib pyyaml` the viewer
  starts, the index, episode steps and metrics work, but the **context graph** fails with `No module named 'openai'`;
  installing what the error names, one at a time, needed `openai`, `spade` and `owlready2` (imported by the
  repo's graph-building code; the viewer calls no LLM). With those seven packages the context graph builds (58 nodes
  for a HomeBench episode). The README lists the seven. I did not run a clean `pip install -r requirements.txt`
  (it pulls `chromadb` and others).
* **`../SimuHome`.** The viewer reads only the plain JSON files of `../SimuHome/data/benchmark` (each file holds
  the episode's initial home): without it a SimuHome episode loads with `initial state unavailable: simuhome
  benchmark folder not found`; with `EPISODE_VIEWER_SIMUHOME_BENCHMARK` pointing at a local SimuHome clone the same
  episode loads with no error and its context graph builds (57 nodes). SimuHome's code is not used by the viewer.
  So the README keeps the clone as a prerequisite, with this reason.
* **HomeBench benchmark.** `tests/homebench/ecai400/` is **tracked in git** despite its `.gitignore` line (438
  files), so a clone has it; the bundle does not need to carry it.
* **Metrics.** `/api/metrics/status` on the unpacked bundle: built, version `v0-measure`, 24 runs; the catalog lists 24.
  The committed frontend has **no Metrics tab yet** (only the endpoints, `0673306f`); the README says so.
* `git status` in the clone after the unpack: clean.

## 5. Tests

New files: `tests/unit/test_fetch_dataset.py` (38), `tests/unit/test_package_bundle.py` (42), helpers
`tests/unit/bundle_fixture.py` (a real tiny git repo, dataset and manifest built with the real `dataset_build`
helpers) and `tests/unit/fake_github.py` (a local HTTP server: repo, release, asset endpoints; the asset endpoint
redirects to another host name; it can echo the `Authorization` header in an error body; non-GET answers 501 and
is recorded).

| group | what is asserted |
|---|---|
| **checksum tamper** (14) | a flipped byte in the archive is caught by `SHA256SUMS`; a tampered `SHA256SUMS` line; a member rewritten **together with** `SHA256SUMS` is caught by the manifest (`checksum differs: runs/hb/ep1.json`); an extra file; a missing file; a truncated archive; `../`, absolute, `C:`, backslash and `..` member paths; a symlink member; a missing or malformed `SHA256SUMS`. In every case nothing is written under the destination |
| **token redaction** (14) | a fake token injected through the environment appears in no stdout, stderr, log record or written file, in: a successful download, a server that echoes the `Authorization` header in a 401 body (two token shapes), a 404, an unexpected exception carrying the token, a failing `gh` that echoes it, the logging filter (message, format args, exception). The redirect target sees no `Authorization` (`blob_auth == [None, None]`); the API calls did carry it; `gh` gets it only in `GH_TOKEN`; no `--token` option exists; plain `http` to another host is refused; the module imports only the standard library; the manifest's paths are checked for safety (1 further test) |
| **public-target refusal** (17) | public repo refused and nothing written; private accepted with exactly one GET; 404, 401, 403 and unreachable all refused; the public code repo refused in five spellings with **zero requests**; a repo that resolves to it refused; malformed names (including the empty string) refused; the token absent from the refusal text; only `git` and GET are ever used |
| **local round trip** (9) | `--from-file` into a temp dir: every file byte for byte at the viewer paths; second run skips identical files; a differing file stops the run with nothing written, `--force` replaces it; `--verify-only`; a split bundle from `.part001`, a damaged part, a missing part; HEAD differing from or equal to the dataset commit |
| packaging (25, the rest) | contents and archive paths, `release` block, reproducibility, dirty guard (modified, untracked, outside the guarded paths, `--allow-dirty`), manifest checks, stale data, CLI exit statuses, `GUARDED_PATHS` all exist and **cover every repo file the dataset build imports** (checked in a fresh interpreter) |

Two real bugs were found by these tests and fixed: `--target-repo ""` (an unset shell variable) skipped the
visibility check because the empty string is falsy; and `--token VALUE` was accepted by argparse as an abbreviation of
`--token-env`, which would have echoed the token in a "variable not set" message.

**Mutation check** [measured]: each of these was removed in turn and the 80 tests run; every one made a test fail
(and the file was restored): the redirect's `Authorization` drop; redaction of HTTP errors; the exact-match
redaction; the per-file manifest comparison; the `SHA256SUMS` comparison; the `private` check; the hard refusal of
the public repo; the dirty guard.

**Whole `tests/unit`** (`pytest tests/unit -o addopts=""`, 10 min 12 s): **2,416 passed, 3 failed, 5 skipped**.
The 3 failures: `test_namespaces::test_no_module_spells_out_a_vocabulary_iri` (a cp1252 `UnicodeDecodeError`;
**passes, 23 of 23, with `PYTHONUTF8=1`** [measured]) and `test_homebench_data::TestGate::
test_type_and_bucket_counts_match_the_plan` / `test_names_are_unique_stable_and_seeds_contiguous` (count the
gitignored `tests/homebench/data/`). They are the three reported by slices 1b and 2; I did not run the two data tests
on a clean HEAD, so "pre-existing" is inferred from those reports and from the files being untouched. Not run:
`tests/integration`, `tests/e2e`.

## 6. The author's manual steps

(Also in `episode_viewer/README.md`, second part; the script prints the same with real paths.)

1. Push the branch: `git push origin ami-hmas-semantic-fep`. Commit the XGrammar code and the variant files (the
   guard refuses otherwise).
2. Create the private repo `aimas-upb/llm-agents-for-ami-data` (visibility Private) and add the professor with the
   Read role. Have a token of your own that can read it in `LLM_AGENTS_DATA_TOKEN`.
3. `python -m episode_viewer.dataset_build --dataset-version v1` (about 35 s).
4. `python -m episode_viewer.package_bundle --target-repo aimas-upb/llm-agents-for-ami-data` (about 30 s).
5. `gh release create dataset-v1 --repo aimas-upb/llm-agents-for-ami-data --title "Episode viewer dataset v1"
   --notes-file tests/results/release/v1/RELEASE_NOTES.md tests/results/release/v1/ami-viewer-dataset-v1.tar.gz
   tests/results/release/v1/SHA256SUMS`
6. `python -m episode_viewer.fetch_dataset --repo aimas-upb/llm-agents-for-ami-data --tag dataset-v1 --verify-only`
7. Send the professor the tag, the code commit and the README.

## 7. Decisions you may want to change

* **The dirty guard is wider than "the paths that define the metrics".** `GUARDED_PATHS` = the metric code plus
  `RUN_CODE_PATHS` (`ami_agents/`, the variants, `genre_server.py`). I added the second group because the
  prerequisite "XGrammar code committed" would otherwise be unenforced, and slice 2 said a release should refuse a
  manifest from a dirty tree. The cost: any uncommitted file under `ami_agents/` blocks a release. To narrow it,
  edit `RUN_CODE_PATHS`.
* **The manifest's own `dirty` flag does not refuse by itself.** It counts the whole tree (a stray untracked file
  in `work/` would make every release need `--allow-dirty`); the guard checks the guarded paths now, and the
  manifest's commit must equal HEAD. A path that was dirty at build time and was reverted without a commit would not be
  caught; the author section says to build and package back to back.
* **Fetch is two-pass over the archive** (verify, then unpack) so nothing is written until all of it verified; the
  cost is decompressing twice (a few seconds here).

## 8. Caveats, not verified, open points

1. **Not verified against the real private repo**: it does not exist. In particular the README's token recipe
   (fine-grained token, **Contents: Read-only**, resource owner `aimas-upb`, possible organisation approval) is from
   GitHub's documentation, not tried; the `gh release download` and REST asset paths were tested against a fake
   server and a stub `gh`, not against GitHub.
2. **Platforms and versions**: tests ran on Windows with Python 3.12 only. The fetch script is written for Python 3.8+
   on Windows and Linux (`pathlib`, no OS-specific calls), but neither is tested.
3. **`pip install -r requirements.txt`** was not run in a clean venv; the README lists the seven packages that were.
   `fastapi` is not declared in any requirements file of the repo; I did not change them (outside this slice).
4. **The Metrics tab** is not in the committed frontend; the README names the endpoints instead and will need a line
   changed when the tab lands.
5. **Parallel work on the same branch.** While I worked, another session committed slice 3 (`0673306f`) and was
   editing `index.py`, `server.py`, `backend_api.md`, `metrics_*.py`, `dataset_store.py` and their tests. I staged my
   files by name and did not touch or commit theirs. Separately, to stop a duplicated pytest run of mine I stopped
   every process whose command line matched `pytest` and `tests/unit` (8); some may have belonged to that session.
6. **`manifest.json` inside the archive is not the build's file byte for byte** (it carries the `release` block); the
   archive checksum covers it, the per-file checks do not (a manifest cannot hold its own hash).
7. **A 404 from the visibility check is ambiguous by nature** (missing, or private and invisible to the token); the
   script refuses and says so.
8. The v0-measure bundle in `%TEMP%\real-release` and the clone and venv in `%TEMP%` are scratch; none is part of the
   repo.

## 9. What is committed

On `ami-hmas-semantic-fep`, local, **not pushed**, staged by file name (the repo's `CLAUDE.md` 4.4 forbids
AI-attribution trailers, so there is none):

* `1bcbbcb0` add: dataset bundle packaging and fetch-and-verify script with token redaction and tests:
  `episode_viewer/package_bundle.py`, `episode_viewer/fetch_dataset.py`, `tests/unit/test_package_bundle.py`,
  `tests/unit/test_fetch_dataset.py`, `tests/unit/bundle_fixture.py`, `tests/unit/fake_github.py`, `.gitignore`.
* the commit that adds `episode_viewer/README.md`, the root README row, the final edits of the two scripts and this
  report (`git log -- work/reports/v3_slice4_packaging_report.md`).

**Not committed, on purpose:** the XGrammar code, variant YAMLs and everything else that was modified or untracked
before this task, and the other session's slice 3 working-tree changes.
