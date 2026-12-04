"""Micro-benchmarks of the XGrammar prototype (`decoding: xgrammar`), for
`work/reports/xgrammar_analiza.md`. CPU only, no LLM call, no model weights (only the
tokenizer), so it costs nothing and runs in about a minute.

    python work/reports/xgrammar_bench.py scale   --tokenizer-dir <DeepSeek-R1-Distill-Qwen-1.5B>
    python work/reports/xgrammar_bench.py strings --tokenizer-dir <...>

Needs `pip install xgrammar torch transformers` (a prototype dependency: not in
requirements.txt; the conda env of the repo has a CPU torch, which is enough here).

    scale     the grammar of synthetic homes of growing size: its size, the time XGrammar
              takes to compile it, and the cost of one decoding step through
              `XGrammarMask` against `GenreProcessor` (GENRE's Python walk), both replaying
              the same valid reply token by token with random scores, so what is timed is
              the mask and nothing else
    strings   the mask cost of one step INSIDE a free JSON string, for four ways of
              writing the string rule: the one the grammar first used (a starred rule,
              50 to 250 ms per step: a walk of the vocabulary) and the right-recursive
              one XGrammar's own JSON grammar uses (0.05 ms)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import torch  # noqa: E402
import xgrammar as xgr  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

from ami_agents.agents.user_assistant.utils.genre_decoding import (  # noqa: E402
    HomeRules, TokenTrie,
)
from ami_agents.agents.user_assistant.utils.xgrammar_decoding import (  # noqa: E402
    goal_grammar,
)
from tests.simuhome.bench.genre_server import GenreProcessor, XGrammarMask  # noqa: E402

# Device classes and actions the synthetic homes draw from (2 to 4 actions a device).
CLASSES = ["homeont:DimmableLight", "homeont:OnOffLight", "homeont:ColorLight",
           "homeont:AirConditioner", "homeont:Fan", "homeont:Curtain", "homeont:Speaker"]
ACTIONS = [("brightness", "saref:SetAbsoluteLevelCommand"),
           ("onOff", "homeont:SetOnOffCommand"), ("color", "homeont:SetColorCommand"),
           ("mode", "homeont:SetModeCommand")]


# -- the synthetic home and its reply -----------------------------------------

def synthetic_home(rooms: int, per_room: int) -> Dict[str, Any]:
    """The structured goal context of a home of ``rooms`` rooms with ``per_room``
    devices each (shape of `actuation_context.build_actuation_context`)."""
    spaces = []
    for r in range(rooms):
        artifacts = []
        for d in range(per_room):
            actions = [{"title": title, "command_types": [cls],
                        "input": {"form": "direct value", "type": "js:IntegerSchema"}}
                       for title, cls in ACTIONS[: 2 + (d % 3)]]
            artifacts.append({"title": f"room{r}_device{d}", "hmas_types": [],
                              "saref_types": [], "actions": actions,
                              "homeont_types": [CLASSES[(r + d) % len(CLASSES)]]})
        spaces.append({"title": f"Room {r}", "space_class": f"homeont:Room{r}",
                       "artifacts": artifacts})
    return {"workspaces": [{"title": "home", "artifacts": [], "workspaces": spaces}]}


def valid_reply(data: Dict[str, Any]) -> str:
    """A reply of the home that names the first room's first device and its first
    action, indented as a model writes it."""
    room = data["workspaces"][0]["workspaces"][0]
    device = room["artifacts"][0]
    action = device["actions"][0]
    return json.dumps({
        "goal_specificity": "explicit", "goal_kind": "achievement",
        "intent_text": "Set the brightness of the light to 10",
        "location_class": room["space_class"],
        "artifact_class": device["homeont_types"][0], "artifact_name": device["title"],
        "device_reference": "description",
        "affordance_class": action["command_types"][0], "parent_class": None,
        "affordance_name": action["title"], "parameter_name": "NA",
        "goal_effect": "set", "target_value_text": "10",
        "target_value_determined": "10", "target_value_is_percentage": False,
        "quantifier": None, "unmatched_device": None, "unmatched_action": None}, indent=1)


# -- the tokenizer ------------------------------------------------------------

def token_trie(tokenizer: Any) -> TokenTrie:
    """GENRE's token trie over the vocabulary (as `GenreModel._token_trie` builds it)."""
    texts = tokenizer.batch_decode([[i] for i in range(len(tokenizer))])
    special = set(tokenizer.all_special_ids)
    texts = [None if i in special or "�" in t else t for i, t in enumerate(texts)]
    pieces = [i for i, t in enumerate(texts) if t is None and i not in special]
    return TokenTrie(texts, pieces)


# -- scale --------------------------------------------------------------------

def replay(processor: Any, ids: List[int], vocab_size: int) -> float:
    """Seconds spent in ``processor`` while the tokens ``ids`` are replayed through it
    (random scores: only the mask is timed)."""
    seq = torch.zeros((1, 1), dtype=torch.long)
    spent = 0.0
    for token in ids:
        scores = torch.randn(1, vocab_size)
        started = time.perf_counter()
        processor(seq, scores)
        spent += time.perf_counter() - started
        seq = torch.cat([seq, torch.tensor([[token]])], dim=1)
    return spent


def scale(tokenizer: Any, vocab_size: int) -> None:
    """Print the grammar's size, compile time and per-step mask cost, per home size."""
    info = xgr.TokenizerInfo.from_huggingface(
        tokenizer, vocab_size=vocab_size, stop_token_ids=[tokenizer.eos_token_id])
    tokens = token_trie(tokenizer)
    print(f"{'home':>10} {'rows':>5} {'rules':>6} {'ebnf KB':>8} {'compile s':>9} "
          f"{'xgrammar ms/step':>16} {'genre ms/step':>13} {'steps':>5}")
    for rooms, per_room in [(2, 2), (5, 5), (10, 5), (13, 4), (13, 10)]:
        # 1. The grammar of the home, compiled by the engine.
        data = synthetic_home(rooms, per_room)
        grammar = goal_grammar(data)
        started = time.time()
        compiled = xgr.GrammarCompiler(info).compile_grammar(grammar.ebnf)
        compile_s = time.time() - started
        # 2. The same reply through both masks.
        ids = tokenizer(valid_reply(data), add_special_tokens=False).input_ids
        xg = XGrammarMask(compiled, vocab_size, "torch_native")
        replay(xg, ids, vocab_size)
        genre = GenreProcessor(HomeRules(data, tokens), tokenizer, start=1,
                               eos_ids=[tokenizer.eos_token_id], beams=1)
        genre_s = replay(genre, ids, vocab_size)
        print(f"{rooms:>4}x{per_room:<5} {grammar.rows:>5} {grammar.rules:>6} "
              f"{len(grammar.ebnf) / 1024:>8.1f} {compile_s:>9.3f} "
              f"{1000 * xg.seconds / xg.steps:>16.2f} {1000 * genre_s / len(ids):>13.2f} "
              f"{len(ids):>5}")


# -- strings ------------------------------------------------------------------

STRING_HEAD = r'''root ::= "{" "\"k\"" ": " string "," " \"z\"" ": 1}"
'''
STRING_FORMS = {
    "starred rule (first version)": STRING_HEAD + r'''string ::= "\"" strchar* "\""
strchar ::= [^"\\\x00-\x1f] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4})''',
    "class star only (no escapes)": STRING_HEAD + r'''string ::= "\"" [^"\\\x00-\x1f]* "\""''',
    "right-recursive (shipped)": STRING_HEAD + r'''string ::= "\"" strbody
strbody ::= "\"" | [^"\\\x00-\x1f] strbody | "\\" strescape strbody
strescape ::= ["\\/bfnrt] | "u" [0-9a-fA-F]{4}''',
}


def strings(tokenizer: Any, vocab_size: int) -> None:
    """Print the mask cost of each step of a reply with a free string, per string rule."""
    info = xgr.TokenizerInfo.from_huggingface(
        tokenizer, vocab_size=vocab_size, stop_token_ids=[tokenizer.eos_token_id])
    text = '{"k": "Set the brightness of the light to ten", "z": 1}'
    ids = tokenizer(text, add_special_tokens=False).input_ids
    bitmask = xgr.allocate_token_bitmask(1, vocab_size)
    for name, ebnf in STRING_FORMS.items():
        matcher = xgr.GrammarMatcher(xgr.GrammarCompiler(info).compile_grammar(ebnf))
        times = []
        for token in ids:
            started = time.perf_counter()
            matcher.fill_next_token_bitmask(bitmask, 0)
            times.append(1000 * (time.perf_counter() - started))
            assert matcher.accept_token(token)
        print(f"{name:32s} steps {len(ids)}  max {max(times):8.3f} ms  "
              f"total {sum(times):8.1f} ms  steps over 5 ms: "
              f"{sum(1 for t in times if t > 5)}")


def main() -> None:
    """Run the chosen benchmark."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("which", choices=("scale", "strings"))
    parser.add_argument("--tokenizer-dir", required=True,
                        help="a Hugging Face model directory (only its tokenizer is read)")
    args = parser.parse_args()
    tokenizer = AutoTokenizer.from_pretrained(args.tokenizer_dir)
    vocab_size = max(len(tokenizer), 151936)    # the model's rows of logits, padding included
    {"scale": scale, "strings": strings}[args.which](tokenizer, vocab_size)


if __name__ == "__main__":
    main()
