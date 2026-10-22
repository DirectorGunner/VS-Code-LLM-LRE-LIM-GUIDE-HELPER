"""Deploy targets cannot touch a campaign's files.

Deploying writes and retires files across its whole target, so a target may not lie inside, or hold, the source root,
campaign-files folder or work folder of any campaign the campaign database registers, the deploying campaign's own
included: the source copy is a reprose's only backup, and the work folder holds the staged candidate a deployment
reads.
"""

from kaizen_components.paths import shown_path

from .contracts import Failure, load_json, require
from .paths import no_links


def protected(path=None):
    """The source roots, campaign-files folders and work folders of every campaign the campaign database at ``path``
    registers, the sources read from their configuration files.

    A database that cannot be read, or a registered campaign missing a configuration file, refuses, since the
    folders it would name cannot be ruled out.
    """

    from .. import campaign_layout
    from ..campaign import configuration
    from ..database import campaigns
    from ..database.connection import DatabaseError
    try:
        registered = campaigns.registered(path=path)
    except DatabaseError as exc:
        raise Failure("rewrite_inventory", str(exc)) from exc
    folders = []
    for identifier, row in registered.items():
        configs = [no_links(config) for config in campaign_layout.config_paths(identifier, row["shards"])]
        require(all(config.is_file() for config in configs), "rewrite_inventory", identifier)
        folders += [no_links(configuration.stored_source_root(load_json(config)["source_root"])) for config in configs]
        pair = campaign_layout.pair_for(identifier)
        folders += [no_links(pair.campaign_folder), no_links(pair.work_folder)]
    return folders


def check(targets, roots=None, *, path=None):
    """Refuse a target inside or holding one of ``roots``, by default the folders the campaign database at ``path``
    protects."""

    roots = protected(path) if roots is None else roots
    for target in targets:
        place = no_links(target)
        for root in roots:
            folder = no_links(root)
            require(not place.is_relative_to(folder) and not folder.is_relative_to(place), "target_protected",
                    f"{shown_path(place)} lies inside or holds {shown_path(folder)}")
