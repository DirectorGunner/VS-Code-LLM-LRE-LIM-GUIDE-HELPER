# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: evidence."""

from __future__ import annotations

PACK: dict[str, str] = {'evidence.field.candidate_id': 'el identificador del candidato de origen preparado',
 'evidence.field.evidence_paths': 'rutas del repositorio de los archivos en que se apoya la decisión, cada uno leído, con su hash calculado y registrado al escribir el comprobante',
 'evidence.field.conclusion': 'la decisión sobre la evidencia; EVIDENCE_RECORDED si se omite',
 'evidence.field.object_key': 'la clave de destino del candidato',
 'evidence.field.object_sha256': 'el hash exacto del objeto candidato',
 'evidence.field.remedies': 'acciones que atienden los hallazgos',
 'evidence.field.review': 'el objeto exacto de revisión estructurada de delegación, con los vínculos de asignación y evidencia',
 'evidence.field.to_store_id': 'el identificador del almacén de contenido de destino',
 'evidence.field.research_evidence': 'referencias de fuentes no vacías o evidencia de investigación estructurada; obligatorio salvo que rutas_de_evidencia no esté vacío',
 'evidence.research.required': 'proporcione evidencia de investigación no vacía o rutas_de_evidencia'}
