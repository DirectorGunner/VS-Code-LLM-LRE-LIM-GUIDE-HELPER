# Codebase wiki

One page per folder that holds code, generated from the knowledge graph by `kaizen.py manage graph wiki --regenerate`, so a hand edit is overwritten. Each page says what its folder is for, routes to its subfolders and lists its files with the first sentence of each docstring, then names the command areas whose handler reaches the folder and the folders it calls and that call it, all from the graph's newest revision.

## Folders

- [`docs`](docs.md)
- [`kaizen_components`](kaizen_components.md): Components for the Agent Kaizen data-plane CLI.
- [`security`](security.md)
- [`setup`](setup.md)
- [`tests`](tests.md)
- [`vscode_ext`](vscode_ext.md)

## Files

- `CONTRIBUTING.md`
- `README.md`: Agent Kaizen
- `SECURITY.md`
- `configuration.toml`
- `kaizen.py`: Agent Kaizen data-plane CLI.
- `requirements-kaizen.txt`
- `requirements-pytorch.txt`

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/savmi`](kaizen_components/savmi.md): 1
