<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# Mapa de comandos de la CLI de Kaizen

`kaizen.py` es la única CLI determinista mediante la cual cada anfitrión de agentes lee y escribe registros de Kaizen. Su interfaz pública es `kaizen.py <familia> <área> <verbo> [opciones del comando]`: tres selectores que coinciden por nombre sin distinguir mayúsculas de minúsculas y nunca se abrevian. La ayuda es jerárquica en todos los niveles (`kaizen.py alcance --ayuda`, `kaizen.py alcance plan crear --ayuda`).

Abra la página de una familia para consultar sus áreas, el índice de un área para elegir un verbo y leer su flujo de trabajo compartido, y luego la página del verbo para ver uso, argumentos, ejemplos y recuperación.

| Familia | Uso | Abrir |
| --- | --- | --- |
| `alcance` | Convierte la intención y la evidencia en planes. Desarrollo iterativo de especificaciones, supuestos y criterios de aceptación. | [CLI_ALCANCE.md](ALCANCE/CLI_ALCANCE.md) |
| `adaptar` | Cambia el sistema mediante trabajo acotado. Ejecución, contratos, parches, scripts y artefactos. | [CLI_ADAPTAR.md](ADAPTAR/CLI_ADAPTAR.md) |
| `verificar` | Decide si el resultado funciona. Decisión de continuar o detenerse, pruebas y hallazgos estructurados. | [CLI_VERIFICAR.md](VERIFICAR/CLI_VERIFICAR.md) |
| `gestionar` | Mantiene utilizables los datos del trabajo. Registros, hashes, bloqueos de fuentes, informes, políticas y motores relacionados. | [CLI_GESTIONAR.md](GESTIONAR/CLI_GESTIONAR.md) |
| `mejorar` | Decide qué mejorar a continuación. Retrospectiva, prioridades del siguiente ciclo y trabajo promovido. | [CLI_MEJORAR.md](MEJORAR/CLI_MEJORAR.md) |

## ALCANCE

- [anotación](ALCANCE/anotaci%C3%B3n/CLI_ALCANCE_anotaci%C3%B3n.md)
- [respuesta](ALCANCE/respuesta/CLI_ALCANCE_respuesta.md)
- [objetivo](ALCANCE/objetivo/CLI_ALCANCE_objetivo.md)
- [plan](ALCANCE/plan/CLI_ALCANCE_plan.md)
- [programa](ALCANCE/programa/CLI_ALCANCE_programa.md)
- [pregunta](ALCANCE/pregunta/CLI_ALCANCE_pregunta.md)
- [investigación](ALCANCE/investigaci%C3%B3n/CLI_ALCANCE_investigaci%C3%B3n.md)
- [habilidad](ALCANCE/habilidad/CLI_ALCANCE_habilidad.md)
- [fuente](ALCANCE/fuente/CLI_ALCANCE_fuente.md)
- [tarea](ALCANCE/tarea/CLI_ALCANCE_tarea.md)

## ADAPTAR

- [anotación](ADAPTAR/anotaci%C3%B3n/CLI_ADAPTAR_anotaci%C3%B3n.md)
- [impedimento](ADAPTAR/impedimento/CLI_ADAPTAR_impedimento.md)
- [delegación](ADAPTAR/delegaci%C3%B3n/CLI_ADAPTAR_delegaci%C3%B3n.md)
- [objetivo](ADAPTAR/objetivo/CLI_ADAPTAR_objetivo.md)
- [precaución](ADAPTAR/precauci%C3%B3n/CLI_ADAPTAR_precauci%C3%B3n.md)
- [aprendizaje](ADAPTAR/aprendizaje/CLI_ADAPTAR_aprendizaje.md)
- [plan](ADAPTAR/plan/CLI_ADAPTAR_plan.md)
- [programa](ADAPTAR/programa/CLI_ADAPTAR_programa.md)
- [investigación](ADAPTAR/investigaci%C3%B3n/CLI_ADAPTAR_investigaci%C3%B3n.md)
- [situación](ADAPTAR/situaci%C3%B3n/CLI_ADAPTAR_situaci%C3%B3n.md)
- [fuente](ADAPTAR/fuente/CLI_ADAPTAR_fuente.md)
- [tarea](ADAPTAR/tarea/CLI_ADAPTAR_tarea.md)

## VERIFICAR

- [anotación](VERIFICAR/anotaci%C3%B3n/CLI_VERIFICAR_anotaci%C3%B3n.md)
- [auditoría](VERIFICAR/auditor%C3%ADa/CLI_VERIFICAR_auditor%C3%ADa.md)
- [configuración](VERIFICAR/configuraci%C3%B3n/CLI_VERIFICAR_configuraci%C3%B3n.md)
- [base_de_datos](VERIFICAR/base_de_datos/CLI_VERIFICAR_base_de_datos.md)
- [delegación](VERIFICAR/delegaci%C3%B3n/CLI_VERIFICAR_delegaci%C3%B3n.md)
- [lección](VERIFICAR/lecci%C3%B3n/CLI_VERIFICAR_lecci%C3%B3n.md)
- [investigación](VERIFICAR/investigaci%C3%B3n/CLI_VERIFICAR_investigaci%C3%B3n.md)
- [habilidad](VERIFICAR/habilidad/CLI_VERIFICAR_habilidad.md)
- [fuente](VERIFICAR/fuente/CLI_VERIFICAR_fuente.md)
- [prueba](VERIFICAR/prueba/CLI_VERIFICAR_prueba.md)

## GESTIONAR

- [anotación](GESTIONAR/anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n.md)
- [arranque](GESTIONAR/arranque/CLI_GESTIONAR_arranque.md)
- [cli](GESTIONAR/cli/CLI_GESTIONAR_cli.md)
- [configuración](GESTIONAR/configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n.md)
- [base_de_datos](GESTIONAR/base_de_datos/CLI_GESTIONAR_base_de_datos.md)
- [definiciones](GESTIONAR/definiciones/CLI_GESTIONAR_definiciones.md)
- [motores](GESTIONAR/motores/CLI_GESTIONAR_motores.md)
- [evidencia](GESTIONAR/evidencia/CLI_GESTIONAR_evidencia.md)
- [flota](GESTIONAR/flota/CLI_GESTIONAR_flota.md)
- [precaución](GESTIONAR/precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n.md)
- [grafo](GESTIONAR/grafo/CLI_GESTIONAR_grafo.md)
- [interfaz_gráfica](GESTIONAR/interfaz_gr%C3%A1fica/CLI_GESTIONAR_interfaz_gr%C3%A1fica.md)
- [arnés](GESTIONAR/arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s.md)
- [incorporación](GESTIONAR/incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n.md)
- [sesión_kaizen](GESTIONAR/sesi%C3%B3n_kaizen/CLI_GESTIONAR_sesi%C3%B3n_kaizen.md)
- [idiomas](GESTIONAR/idiomas/CLI_GESTIONAR_idiomas.md)
- [modelo](GESTIONAR/modelo/CLI_GESTIONAR_modelo.md)
- [perfil](GESTIONAR/perfil/CLI_GESTIONAR_perfil.md)
- [proyectos](GESTIONAR/proyectos/CLI_GESTIONAR_proyectos.md)
- [sesión_del_proveedor](GESTIONAR/sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md)
- [informe](GESTIONAR/informe/CLI_GESTIONAR_informe.md)
- [reglas](GESTIONAR/reglas/CLI_GESTIONAR_reglas.md)
- [entorno_de_ejecución](GESTIONAR/entorno_de_ejecuci%C3%B3n/CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n.md)
- [habilidades](GESTIONAR/habilidades/CLI_GESTIONAR_habilidades.md)
- [vector](GESTIONAR/vector/CLI_GESTIONAR_vector.md)
- [flujo_de_trabajo](GESTIONAR/flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo.md)

## MEJORAR

- [anotación](MEJORAR/anotaci%C3%B3n/CLI_MEJORAR_anotaci%C3%B3n.md)
- [antipatrón](MEJORAR/antipatr%C3%B3n/CLI_MEJORAR_antipatr%C3%B3n.md)
- [evaluación_de_impedimento](MEJORAR/evaluaci%C3%B3n_de_impedimento/CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento.md)
- [irl](MEJORAR/irl/CLI_MEJORAR_irl.md)
- [laboratorio](MEJORAR/laboratorio/CLI_MEJORAR_laboratorio.md)
- [caso_de_laboratorio](MEJORAR/caso_de_laboratorio/CLI_MEJORAR_caso_de_laboratorio.md)
- [retrospectiva](MEJORAR/retrospectiva/CLI_MEJORAR_retrospectiva.md)
