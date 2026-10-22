# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Fresh availability display owned by kaizen_components/orchestration/adapters."""

PACK = {
    'daemon.availability.schema_failed': 'Falló la comprobación del esquema de Codex ({error_type})',
    'daemon.availability.missing_methods': 'Al servidor de aplicaciones de Codex le faltan métodos obligatorios: {methods}',
    'daemon.availability.bounded_reads': 'La versión instalada de Codex no puede limitar las lecturas fuera del espacio de trabajo; se requieren readOnly.access y workspaceWrite.readOnlyAccess',
    'daemon.availability.schema_passed': 'La seguridad del esquema se verificó; el modelo, la configuración y la preparación del entorno aislado se validan al iniciar',
}
