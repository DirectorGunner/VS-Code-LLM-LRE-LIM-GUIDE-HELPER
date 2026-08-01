"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

from tests._validate_dco_target_support import (
    unittest,
)
from tests.validate_dco.cli_contract import (
    CliContractPart1,
)
from tests.validate_dco.signoff_boundary import (
    BotProvenancePart1,
    CommitEvaluationPart1,
    InputBoundaryContractPart1,
    PaginationAndCoveragePart1,
    RepositoryBoundApiPart1,
    WholeLineSignoffPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class WholeLineSignoff(WholeLineSignoffPart1, unittest.TestCase):
    pass
class CommitEvaluation(CommitEvaluationPart1, unittest.TestCase):
    pass
class RepositoryBoundApi(RepositoryBoundApiPart1, unittest.TestCase):
    pass
class PaginationAndCoverage(PaginationAndCoveragePart1, unittest.TestCase):
    pass
class BotProvenance(BotProvenancePart1, unittest.TestCase):
    pass
class InputBoundaryContract(InputBoundaryContractPart1, unittest.TestCase):
    pass
class CliContract(CliContractPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
