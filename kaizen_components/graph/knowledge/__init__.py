"""The knowledge graph of a selected folder: packages, files, classes, functions and document sections with parent containment, and calls with source evidence over the current snapshot and optional retained Git history. Each selected folder has a derived store, registered page and stable checkout identity.

``project`` selects and identifies the source root; ``inputs`` and ``folder_inputs`` capture its files. ``revision`` extracts Python through ``python_extract``, ``scopes`` and ``resolve``, script and Markdown nodes through ``scripts_md``, and compiler-backed TypeScript through ``typescript`` and ``ts_extract.js``.

``build`` derives snapshots, ``assemble`` combines them, ``layout`` positions nodes, ``store`` holds the payload, ``page`` renders it, and ``publish`` installs a verified store and page. ``reads`` returns source nodes, calls and evidence with freshness; ``configuration`` reads graph settings and the Manage graph service exposes the commands."""
