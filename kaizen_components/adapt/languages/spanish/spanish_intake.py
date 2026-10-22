# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for adapt: intake."""

from __future__ import annotations

PACK: dict[str, str] = {'intake.field.offset': 'cantidad entera no negativa de unidades coincidentes que se omitirán; valor predeterminado 0',
 'intake.field.limit': 'máximo de unidades devueltas, entero 1..500; valor predeterminado 50',
 'intake.field.kind': 'caption|frame; omítalo para devolver ambas clases',
 'intake.field.text': 'filtro por subcadena sobre el texto de las unidades de origen',
 'intake.field.at_seconds': 'cadena decimal o número finito no negativo; inicio del subtítulo <= tiempo < fin, o tiempo exacto declarado del fotograma',
 'intake.field.statement': 'enunciado redactado o respuesta propuesta que se evalúa contra las unidades de origen seleccionadas',
 'intake.field.relation': 'support|contradiction|context; la evaluación del autor sobre cómo se relacionan las unidades con el enunciado',
 'intake.field.rationale': 'explicación de la relación entre la evidencia seleccionada y el enunciado',
 'intake.field.unit_keys': 'lista de 1..100 claves de unidades existentes y distintas de esta generación exacta de paquete',
 'intake.field.task_id': 'tarea opcional perteneciente al registro de investigación seleccionado',
 'intake.field.question_id': 'pregunta opcional perteneciente al registro de investigación seleccionado'}
