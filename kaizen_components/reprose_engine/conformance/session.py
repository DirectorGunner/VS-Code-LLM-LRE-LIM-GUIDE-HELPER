"""Session: the monitor's runner of one campaign's conformance operations.

The monitor's conformance page runs the operations of the campaign it shows through one session, off the Qt thread
and one at a time. Each operation in ``OPERATIONS`` is the service operation of the same name with the arguments it
lists, ``evidence`` lists the campaign's evidence items, and ``deploy_all`` deploys every ready file. A session makes
no model call: controllers' workers run the conformance steps (``pipeline``), and the page follows them through
``status``.

Cancelling stops a running deployment of every file between files, leaving the rest ready, and a running evidence
capture between pages, listing the pages left unfetched; the other operations are short reads or single transactions
and finish. A cancel that arrives while no operation runs refuses the next one with ``cancelled``, so it is never
lost, until ``reset_cancel`` clears it. Closing cancels and refuses every later operation.
"""

import threading

from . import service
from .contracts import require

# Each operation a session runs, with the arguments it takes besides the campaign.
OPERATIONS = {
    "start": (), "status": (), "outputs": (), "output": ("rel",), "evidence": (), "import_evidence": ("file",),
    "capture_evidence": ("urls",), "preview": ("target",), "approve": ("target", "words"), "deploy": (),
    "deploy_all": (),
}


class Session:
    """The conformance operations of one campaign for the monitor, run one at a time and cancellable."""

    def __init__(self, campaign_id, *, path=None, fetch=None):
        """``path`` is the campaign database, None for the default one, and ``fetch`` gives a captured page's bytes,
        media type and charset, None for the service's own fetch."""

        self.campaign_id = campaign_id
        self.path = path
        self._fetch = fetch
        self._cancel = threading.Event()
        self._closed = threading.Event()
        self._busy = threading.Lock()

    @property
    def busy(self):
        return self._busy.locked()

    def cancel(self):
        """Stop the running operation at its next safe point, or refuse the next one."""

        self._cancel.set()

    def reset_cancel(self):
        """Clear a cancel for the next operation; refused while one runs."""

        require(not self._busy.locked(), "session_busy", f"an operation of {self.campaign_id} is running")
        self._cancel.clear()

    def close(self):
        """Cancel the running operation and refuse every later one."""

        self._closed.set()
        self._cancel.set()

    def run(self, operation, **arguments):
        """Run one operation with its arguments and return its result."""

        require(operation in OPERATIONS, "operation", f"{operation} is not a conformance operation")
        require(set(arguments) == set(OPERATIONS[operation]), "contract",
                f"{operation} takes {', '.join(OPERATIONS[operation]) or 'no arguments'}")
        require(not self._closed.is_set(), "session_closed", f"the session of {self.campaign_id} is closed")
        require(self._busy.acquire(blocking=False), "session_busy", f"an operation of {self.campaign_id} is running")
        try:
            require(not self._cancel.is_set(), "cancelled", f"{operation} of {self.campaign_id} was cancelled")
            return self._run(operation, arguments)
        finally:
            self._busy.release()

    def _run(self, operation, arguments):
        campaign_id, path, stop = self.campaign_id, self.path, self._cancel.is_set
        if operation == "evidence":
            return {"campaign_id": campaign_id, "items": service.evidence(campaign_id)}
        if operation == "capture_evidence":
            return service.capture_evidence(campaign_id, arguments["urls"], path=path, fetch=self._fetch,
                                            should_stop=stop)
        if operation == "deploy_all":
            return service.deploy(campaign_id, every=True, should_stop=stop, path=path)
        return getattr(service, operation)(campaign_id, **arguments, path=path)
