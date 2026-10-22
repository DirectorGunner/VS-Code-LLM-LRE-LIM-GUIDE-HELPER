<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance fuente evaluar

[Índice del área y verbos disponibles](CLI_ALCANCE_fuente.md).

Registra una evaluación de una fuente: dónde reside, la versión o el commit evaluado, su licencia, la hora de obtención y el hash del contenido, y por qué tiene autoridad para el trabajo, sustituyendo opcionalmente una evaluación anterior. Úselo cuando la investigación dependa de una fuente externa y deba registrarse su autoridad.

Uso: `kaizen.py alcance fuente evaluar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_fuente` | campo obligatorio | el identificador propio de la fuente, estable entre evaluaciones |
| `nivel_de_autoridad` | campo obligatorio | el lugar de la fuente en el orden de precedencia de evidencia: una norma o especificación, documentación oficial, una implementación mantenida u orientación de diseño. Valores admitidos: normativa \| documentación_oficial \| implementación \| orientación_de_diseño. |
| `url_o_repositorio` | campo obligatorio | dónde se encuentra la fuente |
| `resumen` | campo obligatorio | por qué la fuente tiene autoridad para el trabajo |
| `versión_o_commit` | campo opcional | la versión o el commit evaluados |
| `recuperado_en` | campo opcional | cuándo se recuperó la fuente |
| `hash_del_contenido` | campo opcional | sha256 de los bytes recuperados |
| `licencia` | campo opcional | la licencia de la fuente |
| `sustituye_a` | campo opcional | el id de fuente que sustituye esta evaluación |
| `cuerpo` | campo opcional | notas de evaluación |

Ejemplo: `kaizen.py alcance fuente evaluar --entrada_json request.json --salida_json`
