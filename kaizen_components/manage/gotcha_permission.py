"""The owner's permission gate on a GOTCHA write.

A GOTCHA is created or revised only with the project owner's explicit permission for that exact
record. The gate asks the operator at the terminal and takes one line from standard input: the
selected affirmative or canonical `yes` proceeds, anything else refuses. Nothing is stored; the answer holds for this invocation only. The
question and the denial's remedy come from the word catalogue, like every sentence a person sees.
"""

from __future__ import annotations

import sys

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import canonical, surface, word
from kaizen_components.savmi.choice_contract import DOMAINS, PROMPT_CHOICES


def confirm_owner_permission(action: str) -> None:
    """Ask on stderr and require one explicit affirmative from the selected vocabulary."""

    domain = PROMPT_CHOICES[("manage", "gotcha", action, "owner_permission")]
    affirmative = word("choice." + domain + ".yes")
    negative = word("choice." + domain + ".no")
    prompt = (word("prompt.gotcha.create", affirmative=affirmative, negative=negative)
              if action == "create" else
              word("prompt.gotcha.revise", affirmative=affirmative, negative=negative))
    sys.stderr.write(prompt + "\n")
    sys.stderr.flush()
    answer = sys.stdin.readline()
    if canonical("choice." + domain, answer.strip(), DOMAINS[domain]) != "yes":
        raise KaizenDenied(
            "DENIED_GOTCHA_OWNER_PERMISSION_NOT_CONFIRMED",
            {"action": action,
             "required_action": word("deny.gotcha_permission_not_confirmed",
                                     action=surface("verb", action), affirmative=affirmative)},
            exit_code=2,
        )


__all__ = ["confirm_owner_permission"]
