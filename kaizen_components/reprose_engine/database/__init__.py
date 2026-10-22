"""The campaign database: the work state every controller and worker of a reprose campaign shares.

One SQLite database, ``db/reprose.db`` in the data root, holds every campaign: its tasks, the controllers
working it, and the events and calls they record. It is the only channel controllers and workers coordinate
through. A worker claims one task in one short transaction, works it, and finishes it in another, so no lock,
pass or leftover file of one worker or controller can stop another. ``schema.sql`` is the contract a Rust
engine reads too, and each operation documents its statements beside its function.

The database holds work in progress, not history: a finished campaign's rows can be purged, because the
source copy and the output files remain. Only the engine writes it, and Kaizen reads it to show status.
"""
