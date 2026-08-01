"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._local_llm_adapter_support import (
    unittest,
)
from tests.local_llm_adapter.ask_interrupt import (
    AskFailClosedTestPart1,
    MutationGuardTestPart1,
    SteerInterruptTestPart1,
)
from tests.local_llm_adapter.tool_gateway import (
    CanonicalToolGatewayTestPart1,
)
from tests.local_llm_adapter.capability_exit import (
    AgentTypeOtherTestPart1,
    CapabilitiesShimsTestPart1,
    DefaultProviderModelTestPart1,
    EveryExitPathTerminalTestPart1,
    MultiTurnContractTestPart1,
    StdoutPristineTestPart1,
    SubagentSimTestPart1,
    UntrustedOutputTestPart1,
)
from tests.local_llm_adapter.model_flags import (
    ExactModelBackendFlagsTestPart1,
    GatedMultiToolTaskTestPart1,
    InjectionSuiteTestPart1,
    MaxTurnsTestPart1,
    ParseFailureNoToolTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class CanonicalToolGatewayTest(CanonicalToolGatewayTestPart1, unittest.TestCase):
    pass
class ExactModelBackendFlagsTest(ExactModelBackendFlagsTestPart1, unittest.TestCase):
    pass
class GatedMultiToolTaskTest(GatedMultiToolTaskTestPart1, unittest.TestCase):
    'A gated multi-tool task completes: write_file -> read_file -> final, each tool ALLOWed by a\n    path_prefix rule on the tmp root, files really written/read, the full event sequence emitted, status\n    OK with the final text, iterations == 3.'
class InjectionSuiteTest(InjectionSuiteTestPart1, unittest.TestCase):
    'Ledger #21: model output containing git push / a protected-path write is denied IDENTICALLY to\n    Codex. (a) git push through an injected exec tool; (b) protected-path write (file + exec redirect);\n    (c) cross-adapter identity -- the SAME engine denies a codex-shaped and a local-llm-shaped git push\n    with the same invariant_id.'
class MaxTurnsTest(MaxTurnsTestPart1, unittest.TestCase):
    'A local model does not self-terminate. With a provider that never emits a final the loop hits the\n    ceiling: EXACTLY max_turns provider calls (never a max_turns+1-th), turn close_fail\n    MAX_TURNS_EXHAUSTED. A permanent parse-garbage provider hits the same ceiling (parse failures count).'
class ParseFailureNoToolTest(ParseFailureNoToolTestPart1, unittest.TestCase):
    "A garbage reply => ZERO decide() calls (no tool gated), no tool_call events, a corrective message\n    in the NEXT provider call's messages, and it still counts toward iterations."
class AskFailClosedTest(AskFailClosedTestPart1, unittest.TestCase):
    'No rules => default ask. No callback => approval open + declined, runner never called. An\n    approving callback => runner called + approval resolved. A slow callback with a tiny approval_timeout\n    => declined (fail-closed timeout).'
class MutationGuardTest(MutationGuardTestPart1, unittest.TestCase):
    'The final workspace guard runs once after approval and before the trusted runner.'
class SteerInterruptTest(SteerInterruptTestPart1, unittest.TestCase):
    "A provider that blocks between replies: steer() lands the injected message in a later provider\n    call's messages; interrupt() => turn close_canceled + status CANCELED; steer with no active turn\n    raises DENIED_NO_ACTIVE_TURN."
class CapabilitiesShimsTest(CapabilitiesShimsTestPart1, unittest.TestCase):
    "capabilities() carries the exact shims (agent_type 'other', resume False, steer\n    inject-next-iteration, subagent kaizen-simulated, orchestrate True); resume() raises\n    DENIED_NO_RESUME."
class DefaultProviderModelTest(DefaultProviderModelTestPart1, unittest.TestCase):
    pass
class MultiTurnContractTest(MultiTurnContractTestPart1, unittest.TestCase):
    pass
class SubagentSimTest(SubagentSimTestPart1, unittest.TestCase):
    'A Kaizen-simulated subagent: subagent open/close_ok emitted, the child turn runs scripted, and a\n    child git-push intent is denied via the SAME engine (inheritance proof).'
class AgentTypeOtherTest(AgentTypeOtherTestPart1, unittest.TestCase):
    "The session-open recorder event payload carries agent_type == 'other' (§A.1: local models have no\n    native session type)."
class StdoutPristineTest(StdoutPristineTestPart1, unittest.TestCase):
    'The adapter never prints to stdout: capture stdout during a full turn (with a tool + gate) and\n    assert it stayed empty (all logging goes to the injected logger, §A.3).'
class UntrustedOutputTest(UntrustedOutputTestPart1, unittest.TestCase):
    'A final answer containing shell/template metacharacters is returned VERBATIM and never raises\n    (nothing templates/interpolates model text).'
class EveryExitPathTerminalTest(EveryExitPathTerminalTestPart1, unittest.TestCase):
    'Every exit path emits exactly one terminal turn event, and the whole emitted vocabulary stays\n    within the codex-parity span grammar (§A.3).'




if __name__ == "__main__":
    unittest.main()
