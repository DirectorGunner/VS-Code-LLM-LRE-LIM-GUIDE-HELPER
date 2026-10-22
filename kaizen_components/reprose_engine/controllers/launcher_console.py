"""Select stable presentation for the launcher's authenticated private console protocol."""

from contextlib import contextmanager
import os


@contextmanager
def controller_console(argv: list[str]):
    """Read routing presence only; launcher_binding retains all authentication and consumption."""
    if tuple(argv[:3]) != ("manage", "engines", "reprose") or "REPROSE_CONTROLLER_LAUNCH" not in os.environ:
        yield
        return
    from kaizen_components.savmi.catalogue import using_language

    with using_language("english"):
        yield
