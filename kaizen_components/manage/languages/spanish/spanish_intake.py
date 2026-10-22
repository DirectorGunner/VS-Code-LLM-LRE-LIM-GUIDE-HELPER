# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for manage: intake."""

from __future__ import annotations

PACK: dict[str, str] = {'intake.field.frame_manifest_path': 'manifiesto opcional de fotogramas en la misma carpeta de video; los recursos permanecen en sus rutas originales',
 'intake.field.request_id': 'identidad estable para reintentos; reutilice la misma solicitud completa después de una interrupción',
 'intake.verify': 'registre evidencia de conformidad de fuente VERIFIED_ACCEPTABLE sin hallazgos para este hash exacto de candidato y destino',
 'intake.request': 'vuelva a intentar la misma solicitud preparada completa con los recursos de origen sin cambios',
 'intake.busy': 'termine la solicitud preparada de este almacén antes de iniciar otra operación de incorporación',
 'intake.assessment': 'evalúe la URL exacta del video de origen o la ruta de transcripción antes de prepararla'}
