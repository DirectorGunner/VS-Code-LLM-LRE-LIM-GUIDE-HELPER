# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: selectors_areas."""

from __future__ import annotations

PACK: dict[str, str] = {'area.audit': 'auditoría',
 'area.learned': 'lección',
 'area.test': 'prueba',
 'area.verify.annotation.short': 'registra una observación ajena al trabajo de verificación actual para revisarla posteriormente',
 'area.verify.audit.short': 'comprueba límites del código, prosa y datos personales',
 'area.verify.configuration.short': 'comprueba la configuración registrada contra configuration.toml',
 'area.verify.database.short': 'comprueba la integridad de la base de datos de control',
 'area.verify.delegation.short': 'comprueba un resultado contra su asignación y la evidencia de revisión',
 'area.verify.learned.short': 'registra LECCIONES y rastrea sus cadenas',
 'area.verify.skill.short': 'comprueba habilidades contra el almacén registrado',
 'area.verify.source.short': 'comprueba un candidato de origen preparado',
 'area.verify.test.short': 'ejecuta un destino de pruebas registrado',
 'area.verify.annotation.purpose': 'Una observación realizada durante la verificación que queda fuera del trabajo actual: se detecta de paso, no forma parte de la afirmación que se comprueba y se registra para una revisión posterior.',
 'area.verify.audit.purpose': '`analizar` comprueba los archivos de código contra los límites declarados, `analizar_contratos` comprueba si la prosa contiene relleno, expresiones evasivas y repetición, y `detectar_datos_personales` examina el texto en busca de secretos y datos personales y registra el análisis. Cada uno responde con sus hallazgos y cantidades por gravedad. Si se superan los hallazgos de `cli.audit_report_finding_threshold` o se '
                              'utiliza `--informe`, la respuesta se guarda en un archivo de informe bajo work/ y se devuelven las cantidades y la ruta. `devolver` lee una ejecución registrada de `analizar` por su id de ejecución.',
 'area.verify.configuration.purpose': 'Compruebe la generación de configuración registrada más reciente contra `configuration.toml`, clave por clave. No escribe nada.',
 'area.verify.database.purpose': 'Compruebe el estado del esquema de la base de datos de control y, opcionalmente, analice su integridad.',
 'area.verify.delegation.purpose': 'Compruebe si un resultado de delegación tiene fuentes íntegras, evidencia coincidente, comprobaciones completadas y revisión registrada del agente principal. El dictamen es orientativo; la finalización de la tarea permanece separada.',
 'area.verify.learned.purpose': 'Registros de LECCIÓN: se crean a partir de un APRENDIZAJE cuya causa raíz quedó establecida mediante investigación suficiente; incluyen esa causa raíz, la explicación que descarta la evidencia y los archivos que permiten distinguirlas, cada uno leído y con su hash calculado al promoverlo. Una LECCIÓN se redacta para que la revise el propietario y se convierte en PRECAUCIÓN solo por decisión suya. '
                                '`rastrear` recorre la cadena registrada de una lección.',
 'area.verify.skill.purpose': 'Comprobaciones de habilidades contra el almacén registrado. `comprobar` informa la vigencia de la instantánea y el estado de disponibilidad de cada habilidad.',
 'area.verify.source.purpose': 'Compruebe un candidato de origen preparado. Se rechaza un candidato cuyo hash de origen haya cambiado. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.',
 'area.verify.test.purpose': 'Ejecute un destino de pruebas registrado. Un módulo de pruebas es fast o verbose '
                             'según los segundos que tardó su última ejecución registrada, `last_seconds`, '
                             'frente a `tests.verbose_threshold_seconds` en configuration.toml, y un módulo sin '
                             'ejecución registrada es fast. Un destino de carril ejecuta los módulos fast del '
                             'carril, el destino `verbose` ejecuta cada módulo verbose de ambos carriles, y un '
                             'módulo nombrado directamente se ejecuta sea cual sea su clase. Cada ejecución '
                             'registra los segundos de cada módulo, de modo que un módulo que corre más rápido '
                             'tras una refactorización vuelve a ser fast en su siguiente ejecución.',
 'area.verify.research.purpose': 'Registre evidencia perteneciente a una revisión exacta de un plan de investigación. Se rechazan las revisiones ajenas a la investigación; recupere comprobantes mediante gestionar evidencia.',
 'area.verify.research.short': 'Registre evidencia perteneciente a una revisión exacta de un plan de investigación. Se rechazan las revisiones ajenas a la investigación; recupere comprobantes mediante gestionar evidencia.'}
