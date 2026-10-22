# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: fields_leaves."""

from __future__ import annotations

PACK: dict[str, str] = {'input.verify.audit.lint.path': 'un archivo o directorio que comprobar, devolviendo cada hallazgo y registrando el registro de análisis de cada archivo comprobado, su hash, su hora y su número de hallazgos; si se omiten ruta y rutas, abarca todo el código y registra la ejecución y cada hallazgo',
 'input.verify.audit.lint.paths': 'archivos o directorios que comprobar en una sola llamada, como una lista de rutas del repositorio, devolviendo cada hallazgo y registrando el registro de análisis de cada archivo comprobado; se rechaza junto con ruta',
 'input.verify.audit.lint.relocations': 'solo sin ruta: cada archivo o directorio movido desde el último análisis registrado, como un par "old=new" de rutas del repositorio. Proporcionar la lista, aunque esté vacía, registra como eliminación o adición cada otro archivo que haya desaparecido o aparecido',
 'input.verify.audit.contract_lint.body': 'la prosa que se comprobará',
 'input.verify.audit.contract_lint.path': 'un archivo con la prosa que se comprobará, leído cuando cuerpo no está presente',
 'input.verify.audit.pii_scan.prompt': 'el texto que se analizará',
 'input.verify.audit.pii_scan.body': 'el texto que se analizará, leído cuando instrucción no está presente',
 'input.verify.audit.pii_scan.path': 'un archivo con el texto que se analizará, leído cuando instrucción y cuerpo no están presentes',
 'input.verify.audit.pii_scan.task_id': 'la tarea indicada por el registro del análisis',
 'input.verify.audit.pii_scan.trace_id': 'el rastreo indicado por el registro del análisis',
 'input.verify.audit.pii_scan.summary': 'lo que abarcó el análisis; si se omite, la cantidad de coincidencias',
 'input.verify.database.check.integrity': 'true para agregar el análisis de integridad al estado del esquema',
 'input.verify.learned.create.learning_id': 'el APRENDIZAJE del que se promueve la lección',
 'input.verify.learned.create.root_cause': 'la causa raíz establecida por la investigación, en un párrafo',
 'input.verify.learned.create.rejected_alternative': 'la explicación que descarta la evidencia',
 'input.verify.learned.create.evidence_paths': 'las rutas del repositorio de los archivos que demuestran la causa raíz, como un arreglo; cada uno se lee y se calcula su hash al promover',
 'input.verify.learned.create.title': 'nombre de la lección en una línea; un nombre fijo si se omite',
 'input.verify.learned.create.summary': 'la lección en un párrafo; la causa raíz si se omite',
 'input.verify.learned.create.body': 'el texto de la lección; la causa raíz y la alternativa rechazada si se omite',
 'input.verify.delegation.check.verification_id': 'comprueba este comprobante exacto; si se omite, comprueba el comprobante de revisión de delegación más reciente del resultado',
 'input.verify.test.run.target': 'un carril, verbose, una identidad del registro, un elemento declarado o tests.<module>; se rechaza junto con destinos',
 'input.verify.test.run.targets': 'varios destinos de las formas que admite destino, como una lista, ejecutados en una sola llamada, cada uno con su propio resultado; se rechaza junto con destino'}
