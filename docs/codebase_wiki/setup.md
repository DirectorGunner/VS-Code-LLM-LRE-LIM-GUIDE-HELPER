# `setup`

[Codebase wiki](CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`setup/deploy`](setup/deploy.md)
- [`setup/install-agent-kaizen-posix`](setup/install-agent-kaizen-posix.md)
- [`setup/install-agent-kaizen-windows`](setup/install-agent-kaizen-windows.md)
- [`setup/installer-common-posix`](setup/installer-common-posix.md)
- [`setup/installer-common-windows`](setup/installer-common-windows.md)
- [`setup/languages`](setup/languages.md): Language text owned by setup.

## Files

- `COMFYUI.md`
- `Install-Agent-Kaizen.cmd`
- `OLLAMA.md`
- `PYTORCH.md`
- `SETUP.md`
- `SetDevRoot.cmd`
- `declare_model_roots.py`: Declare where local model assets live, as the ascending DEVMODELS&lt;n> variables.
- `install-agent-kaizen.ps1`
- `install-agent-kaizen.sh`
- `install-comfyui.ps1`
- `install-comfyui.sh`
- `install-ollama.ps1`
- `install-ollama.sh`
- `install-pytorch.ps1`
- `install-pytorch.sh`
- `installer-common.ps1`
- `installer-common.sh`
- `installer-download.sh`
- `installer-language.cmd`
- `installer-language.ps1`
- `installer-language.sh`
- `installer_language.py`: Pure selected-language presentation for the documented Python setup helpers.
- `link-skills.ps1`
- `link-skills.sh`
- `provision-test-fixtures.py`: Provision the reusable outside-file sentinel and this checkout's directory link.
- `setup.sh`

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/savmi/catalogue`](kaizen_components/savmi/catalogue.md): 13
- [`kaizen_components`](kaizen_components.md): 5
