"""Reprose engine: reprose and conform documentation for use by inference models.

Technical manuals become skill reference material, and documentation in general becomes more appropriate for model
consumption once retrieval and graph relationships give a model the file to load into its context.

A reprose campaign runs over one source folder in two parts. Authoring rewrites the prose of each Markdown file, one
file per task, and keeps a rewrite only through deterministic verification against the pristine source bytes.
Conformance then organizes the result into a skill whose folder and file names say what each file holds, one complete
subject per file within the line limit, with nothing added inside a file: the model proposes, code verifies every byte,
review decides each item, and nothing deploys without the owner's approval. A campaign's tasks, claims and
controllers live in the campaign database, ``reprose.db``, the one channel its controllers and workers coordinate
through.
"""
