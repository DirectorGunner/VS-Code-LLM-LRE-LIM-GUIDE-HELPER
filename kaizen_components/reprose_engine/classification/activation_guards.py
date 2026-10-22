"""Hold content activation against the live controllers of the campaign shard whose configuration it replaces."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kaizen_components.message_display import capture as owned_capture, exception as display_exception
from kaizen_components.paths import shown_error

from .bounded_regex import ClassificationError


@contextmanager
def inactive_controllers(campaign, *, database: Path | None = None) -> Iterator[None]:
    """Refuse while a controller of the campaign's shard is live, else let activation replace the configuration.

    A live row whose process is proven gone does not count, since nothing can work under it and its heartbeat will
    lapse. Nothing needs holding while the configuration is replaced: a scheduler reloads its campaign before every
    completion and refuses one whose configuration changed, so a controller that joins meanwhile commits nothing
    under the old configuration. A campaign database that cannot be read refuses.
    """

    from ..campaign.completion_catalog import campaign_scope
    from ..database.connection import DatabaseError
    from ..database.status import campaign_status
    from ..monitor.controller_files import _controller_process_health

    campaign_id, shard = campaign_scope(campaign)
    try:
        status = campaign_status(campaign_id, shard=shard, path=database)
    except DatabaseError as exc:
        raise display_exception(
            ClassificationError, 'template.authority.activation.controllers',
            owners=owned_capture([]), warnings=owned_capture([shown_error(exc)]),
        ) from exc
    rows = status["controllers"] if status is not None else []
    live = [row["controller_id"] for row in rows if row["live"] and _controller_process_health(row)[0]]
    if live:
        raise display_exception(
            ClassificationError, 'template.authority.activation.controllers',
            owners=owned_capture(live), warnings=owned_capture([]),
        )
    yield
