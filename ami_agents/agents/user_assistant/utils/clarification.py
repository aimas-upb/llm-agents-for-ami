"""
Merging the user's answer to a clarification with the goal it clarifies.

A clarification ends the request that asked it (the goal was not planned).
The user's answer arrives later as a new message, tagged by the client with
`clarifies_request=<id of the request that asked>`. Without the original goal
the answer alone means nothing, so the new request is given both.

Example:
    request req-1: "turn it off and open the blinds"
      -> "open the blinds" is planned
      -> "turn it off" is asked about: 'Which device do you mean?'
    user answers (clarifies_request=req-1): "the desk lamp"
      -> new request text: 'turn it off (the desk lamp)'

Only the goals that were asked about are re-run, not the whole original
utterance: the other goals already have plans, and re-running them would
propose them twice.
"""

from __future__ import annotations

from typing import List, Optional


# -- merging ----------------------------------------------------------------


def merge_clarification_answer(unclear_texts: List[str],
                               answer: str) -> Optional[str]:
    """The text of the request that re-runs the unclear goals with the answer.

    Returns None when there is nothing to merge with (no goal was recorded as
    unclear, for example when the client points at a request that asked
    nothing), so the caller handles the answer as an ordinary utterance.
    Returns the answer alone when it is empty of goals to merge.
    """
    # 1. Nothing recorded: the answer stands on its own.
    texts = [t.strip() for t in unclear_texts if t and t.strip()]
    answer = (answer or "").strip()
    if not texts:
        return None
    if not answer:
        return "; ".join(texts)

    # 2. One unclear goal: the answer qualifies it directly.
    if len(texts) == 1:
        return f"{texts[0]} ({answer})"

    # 3. Several: keep each goal, and give the answer once for all of them.
    #    The segmenter splits the goals again; the answer is the context each
    #    one needed.
    return "; ".join(texts) + f" ({answer})"
