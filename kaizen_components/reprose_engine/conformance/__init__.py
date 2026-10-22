"""Conformance process of reprose campaigns: organize documentation into a skill whose folder and file names say what
each file holds, one complete subject per file within the line limit, with nothing added inside a file.

Its steps are campaign tasks in the campaign database, which the campaign's workers claim after authoring: audit,
decompose, repair, prepare, review and stage. The owner's approval creates the deploy tasks, which only the
``conformance deploy`` operation runs. Conformance can also start alone, skipping the author tasks that are not
finished.
"""

VERSION = "1.0.0"
