<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar delegación comprobar

[Índice del área y verbos disponibles](CLI_VERIFICAR_delegaci%C3%B3n.md).

Comprueba un paquete de resultado de delegación: si sus fuentes están íntegras, si sus hashes de evidencia coinciden, si sus comprobaciones requeridas pasaron y si hay una revisión registrada del agente principal, y responde passed, failed o needs_review. El dictamen es orientativo y la comprobación no ejecuta pruebas. Úselo después de aceptar y revisar el resultado de un agente trabajador, antes de completar las tareas delegadas.

Comience con el ID del paquete de resultado devuelto por adaptar delegación aceptar:
    kaizen.py verificar delegación comprobar --id RESULT_PACKET_ID --salida_json
El dictamen es passed, failed o needs_review. La ausencia de evidencia, de comprobaciones obligatorias o de revisión del agente principal requiere revisión; las comprobaciones fallidas o las identidades dañadas producen un fallo. Lea el dictamen y los hallazgos, no solo el estatus. La comprobación lee la evidencia existente y no ejecuta pruebas.

Antes de preparar la solicitud, indique sus comprobaciones obligatorias en request.json:
    "contenido_json": {"verification": {"required_checks": ["unit_tests"]}}
Una solicitud sin esa lista guardada no puede aprobarse. Utilice una solicitud nueva cuando cambie la lista acordada.

Registre la evidencia de revisión:
1. Ejecute las comprobaciones indicadas con las herramientas de verificación pertinentes. Anote la ruta del repositorio y el sha256 de cada resultado revisado y de cada archivo de evidencia.
2. Copie el objeto binding de este comando en el objeto revisión. Fija la solicitud, el resultado, los IDs de planes y tareas seleccionados y el manifiesto de especificación. Mantenga esas identidades sin cambios.
3. Agregue outputs, checks, scope_review y requirements_review a ese objeto:
    "outputs": [{"path": "OUTPUT_PATH", "sha256": "OUTPUT_SHA256"}],
    "checks": [{"name": "unit_tests", "outcome": "passed",
                "evidence": [{"path": "TEST_OUTPUT_PATH", "sha256": "TEST_SHA256"}]}],
    "scope_review": "passed",
    "requirements_review": "passed"
Resultados posibles: passed, failed, skipped, not_run. Cada comprobación obligatoria necesita evidencia aprobada con hash comprobado. Utilice una lista outputs vacía solo cuando toda la salida esté en el paquete de resultado. Incluya todos los IDs de planes y tareas seleccionados, incluidos los miembros del programa. La revisión del agente principal evalúa el significado y la integridad de la lista de resultados.
4. Coloque el objeto en el campo revisión de review.json junto con resumen, conclusión y los hallazgos/soluciones que correspondan; luego regístrelo:
    kaizen.py verificar delegación registrar --entrada_json review.json
Utilice VERIFIED_ACCEPTABLE para una revisión aprobada, VERIFICATION_FAILED para una fallida o NEEDS_HUMAN_DECISION para una revisión incompleta. Una revisión estructurada positiva se rechaza hasta que sus comprobaciones se aprueben.
5. Ejecute esta comprobación de nuevo. Se aplica por defecto la revisión más reciente, incluida una revisión negativa posterior. Para examinar un comprobante específico, pase --entrada_json selection.json con {"id_de_verificación": "qv_..."}.

Los cambios en los bytes de la evidencia o de los resultados invalidan la revisión. Los cambios posteriores del plan no reescriben su asignación fijada. La corrección semántica sigue siendo decisión del agente principal.
Campos de revisión: kaizen.py verificar delegación registrar --ayuda.

Uso: `kaizen.py verificar delegación comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_verificación` | campo opcional | comprueba este comprobante exacto; si se omite, comprueba el comprobante de revisión de delegación más reciente del resultado |

Ejemplo: `kaizen.py verificar delegación comprobar --id RESULT_PACKET_ID --salida_json`
