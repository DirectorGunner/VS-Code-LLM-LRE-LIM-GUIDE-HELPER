<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/CLAIMS.md](../../CLAIMS.md) · SHA-256: `b71a959252cd5789e4f684a14741662ba09661d34fcf908651f5af20a46a85f5` · [Índice en español](INDEX.md)

<a id="claims-and-proof"></a>

# Afirmaciones y pruebas

Cada afirmación pública sobre rendimiento o calidad, vinculada con su fuente y con la forma de reproducirla.

| Afirmación publicada | Dónde aparece | Fuente de verdad | Reproducción o verificación |
| --- | --- | --- | --- |
| Conjunto de pruebas | Sección de pruebas del README | [tests/lane_manifest.py](../../../tests/lane_manifest.py) | `python tests/run_tests.py --lane core --lane platform` |
| CI automática del entorno de ejecución en Windows | Sección de pruebas o insignia del README | `windows-current` en [tests.yml](../../../.github/workflows/tests.yml); los trabajos reales de Linux y de ejecución de la extensión requieren selección manual para desarrollo | GitHub Actions, en cada envío |
| Continuidad entre agentes: Claude Code + Codex, una base de datos y una CLI | README, «¿Por qué no usar solamente la memoria integrada del agente?» | Ambos entornos escriben mediante `kaizen.py`; la lectura posterior se realiza con `manage harness status` | `CLAUDE.md` / `AGENTS.md` |
| La resolución de bloqueos queda vinculada con la evidencia de la investigación actual | README | `improve blocker_eval create` fija la aparición del bloqueo, la revisión de la tarea, los sujetos y los artefactos; la resolución de un fallo terminal comprueba esa vinculación | `python kaizen.py improve blocker_eval create --help`; `tests/records/test_blocker_evaluations.py` |
| Prioridad al funcionamiento local; sin telemetría integrada | Preguntas frecuentes del README | Los registros del proyecto se guardan por defecto en `db/`; las funciones de red requieren instalación o configuración explícita de la función (modelo/ComfyUI y agentes de proveedores, sincronización/control de flota, remotos de Git) | Inspeccione `kaizen_components/backends/`, `kaizen_components/comfyui.py`, `kaizen_components/fleet/`, `kaizen_components/orchestration/` y las rutas sin red del instalador; el trabajo de CI `audit` ejecuta `pip-audit` |
