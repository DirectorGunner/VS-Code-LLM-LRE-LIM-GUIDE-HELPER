<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar

La familia Gestionar mantiene utilizables los datos del trabajo. Registros, hashes, fuentes fijadas, informes, reglas y definiciones.

| Área | Uso | Abrir |
| --- | --- | --- |
| `anotación` | registra una observación ajena al trabajo de gestión actual para revisarla posteriormente | [CLI_GESTIONAR_anotación.md](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n.md) |
| `arranque` | sincroniza la plantilla docs/BOOTSTRAP.md y la proyecta con las reglas publicadas en AGENTS.md y CLAUDE.md | [CLI_GESTIONAR_arranque.md](arranque/CLI_GESTIONAR_arranque.md) |
| `cli` | administra la interfaz de la CLI | [CLI_GESTIONAR_cli.md](cli/CLI_GESTIONAR_cli.md) |
| `configuración` | administra la configuración y las generaciones de configuration.toml | [CLI_GESTIONAR_configuración.md](configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n.md) |
| `base_de_datos` | administra el ciclo de vida de la base de datos de control y la referencia del esquema | [CLI_GESTIONAR_base_de_datos.md](base_de_datos/CLI_GESTIONAR_base_de_datos.md) |
| `definiciones` | Administra definiciones mediante borradores individuales y publicación exacta aprobada | [CLI_GESTIONAR_definiciones.md](definiciones/CLI_GESTIONAR_definiciones.md) |
| `motores` | motores de Kaizen para realizar trabajo especializado | [CLI_GESTIONAR_motores.md](motores/CLI_GESTIONAR_motores.md) |
| `evidencia` | Lee evidencia conservada y comprobantes de dominio sin modificar su procedencia original. Las clases son receipt, case y run. La recuperación no confiere responsabilidad sobre impedimentos ni dominios protegidos. | [CLI_GESTIONAR_evidencia.md](evidencia/CLI_GESTIONAR_evidencia.md) |
| `flota` | administra el registro de máquinas de la flota | [CLI_GESTIONAR_flota.md](flota/CLI_GESTIONAR_flota.md) |
| `precaución` | crea, revisa y purga lecciones de PRECAUCIÓN, cada una por decisión del propietario del proyecto | [CLI_GESTIONAR_precaución.md](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n.md) |
| `grafo` | selecciona, deriva, busca y recupera el grafo de conocimiento de un proyecto, y genera su wiki del código | [CLI_GESTIONAR_grafo.md](grafo/CLI_GESTIONAR_grafo.md) |
| `interfaz_gráfica` | abre una interfaz gráfica de usuario de Kaizen | [CLI_GESTIONAR_interfaz_gráfica.md](interfaz_gr%C3%A1fica/CLI_GESTIONAR_interfaz_gr%C3%A1fica.md) |
| `arnés` | administra datos relacionados con el arnés | [CLI_GESTIONAR_arnés.md](arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s.md) |
| `incorporación` | conserva fuentes estructuradas, referencias a recursos y linaje de admisión | [CLI_GESTIONAR_incorporación.md](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n.md) |
| `sesión_kaizen` | administra la cadena de conversación dirigida por Kaizen | [CLI_GESTIONAR_sesión_kaizen.md](sesi%C3%B3n_kaizen/CLI_GESTIONAR_sesi%C3%B3n_kaizen.md) |
| `idiomas` | generar el mapa de idiomas | [CLI_GESTIONAR_idiomas.md](idiomas/CLI_GESTIONAR_idiomas.md) |
| `modelo` | administra modelos locales y puntos de conexión remotos de modelos | [CLI_GESTIONAR_modelo.md](modelo/CLI_GESTIONAR_modelo.md) |
| `perfil` | administra perfiles de modo del propietario | [CLI_GESTIONAR_perfil.md](perfil/CLI_GESTIONAR_perfil.md) |
| `proyectos` | administra las carpetas de Kaizen de los proyectos | [CLI_GESTIONAR_proyectos.md](proyectos/CLI_GESTIONAR_proyectos.md) |
| `sesión_del_proveedor` | administra transcripciones observadas de terceros y sesiones de campaña | [CLI_GESTIONAR_sesión_del_proveedor.md](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md) |
| `informe` | crea, busca y recupera informes generados | [CLI_GESTIONAR_informe.md](informe/CLI_GESTIONAR_informe.md) |
| `reglas` | Administra reglas mediante borradores individuales y publicación exacta aprobada | [CLI_GESTIONAR_reglas.md](reglas/CLI_GESTIONAR_reglas.md) |
| `entorno_de_ejecución` | administra el ciclo de vida del entorno de ejecución | [CLI_GESTIONAR_entorno_de_ejecución.md](entorno_de_ejecuci%C3%B3n/CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n.md) |
| `habilidades` | administra el ciclo de vida del almacén de habilidades | [CLI_GESTIONAR_habilidades.md](habilidades/CLI_GESTIONAR_habilidades.md) |
| `vector` | administra generaciones de almacenes vectoriales | [CLI_GESTIONAR_vector.md](vector/CLI_GESTIONAR_vector.md) |
| `flujo_de_trabajo` | administra el registro de flujos de trabajo | [CLI_GESTIONAR_flujo_de_trabajo.md](flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo.md) |

## `anotación`

- [`buscar`](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n_buscar.md)
- [`devolver`](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n_devolver.md)
- [`agregar`](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n_agregar.md)
- [`revisar`](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n_revisar.md)
- [`purgar`](anotaci%C3%B3n/CLI_GESTIONAR_anotaci%C3%B3n_purgar.md)

## `arranque`

- [`buscar`](arranque/CLI_GESTIONAR_arranque_buscar.md)
- [`devolver`](arranque/CLI_GESTIONAR_arranque_devolver.md)
- [`sincronizar`](arranque/CLI_GESTIONAR_arranque_sincronizar.md)
- [`generar`](arranque/CLI_GESTIONAR_arranque_generar.md)
- [`comprobar`](arranque/CLI_GESTIONAR_arranque_comprobar.md)

## `cli`

- [`ayuda`](cli/CLI_GESTIONAR_cli_ayuda.md)
- [`comandos`](cli/CLI_GESTIONAR_cli_comandos.md)

## `configuración`

- [`buscar`](configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n_buscar.md)
- [`devolver`](configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n_devolver.md)
- [`sincronizar`](configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n_sincronizar.md)
- [`depurar`](configuraci%C3%B3n/CLI_GESTIONAR_configuraci%C3%B3n_depurar.md)

## `base_de_datos`

- [`conciliar`](base_de_datos/CLI_GESTIONAR_base_de_datos_conciliar.md)
- [`purgar`](base_de_datos/CLI_GESTIONAR_base_de_datos_purgar.md)
- [`respaldar`](base_de_datos/CLI_GESTIONAR_base_de_datos_respaldar.md)
- [`restaurar`](base_de_datos/CLI_GESTIONAR_base_de_datos_restaurar.md)
- [`depurar`](base_de_datos/CLI_GESTIONAR_base_de_datos_depurar.md)
- [`esquema`](base_de_datos/CLI_GESTIONAR_base_de_datos_esquema.md)

## `definiciones`

- [`buscar`](definiciones/CLI_GESTIONAR_definiciones_buscar.md)
- [`devolver`](definiciones/CLI_GESTIONAR_definiciones_devolver.md)
- [`calcular_hash`](definiciones/CLI_GESTIONAR_definiciones_calcular_hash.md)
- [`crear`](definiciones/CLI_GESTIONAR_definiciones_crear.md)
- [`editar`](definiciones/CLI_GESTIONAR_definiciones_editar.md)
- [`sincronizar`](definiciones/CLI_GESTIONAR_definiciones_sincronizar.md)

## `motores`

- [`reprose`](motores/CLI_GESTIONAR_motores_reprose.md)

## `evidencia`

- [`buscar`](evidencia/CLI_GESTIONAR_evidencia_buscar.md)
- [`devolver`](evidencia/CLI_GESTIONAR_evidencia_devolver.md)

## `flota`

- [`buscar`](flota/CLI_GESTIONAR_flota_buscar.md)
- [`devolver`](flota/CLI_GESTIONAR_flota_devolver.md)
- [`inscribir`](flota/CLI_GESTIONAR_flota_inscribir.md)
- [`conciliar`](flota/CLI_GESTIONAR_flota_conciliar.md)

## `precaución`

- [`buscar`](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n_buscar.md)
- [`devolver`](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n_devolver.md)
- [`crear`](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n_crear.md)
- [`revisar`](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n_revisar.md)
- [`purgar`](precauci%C3%B3n/CLI_GESTIONAR_precauci%C3%B3n_purgar.md)

## `grafo`

- [`buscar`](grafo/CLI_GESTIONAR_grafo_buscar.md)
- [`devolver`](grafo/CLI_GESTIONAR_grafo_devolver.md)
- [`seleccionar`](grafo/CLI_GESTIONAR_grafo_seleccionar.md)
- [`reconstruir`](grafo/CLI_GESTIONAR_grafo_reconstruir.md)
- [`conciliar`](grafo/CLI_GESTIONAR_grafo_conciliar.md)
- [`wiki`](grafo/CLI_GESTIONAR_grafo_wiki.md)

## `interfaz_gráfica`

- [`monitorear`](interfaz_gr%C3%A1fica/CLI_GESTIONAR_interfaz_gr%C3%A1fica_monitorear.md)
- [`explorador`](interfaz_gr%C3%A1fica/CLI_GESTIONAR_interfaz_gr%C3%A1fica_explorador.md)

## `arnés`

- [`buscar`](arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s_buscar.md)
- [`devolver`](arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s_devolver.md)
- [`conciliar`](arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s_conciliar.md)
- [`estatus`](arn%C3%A9s/CLI_GESTIONAR_arn%C3%A9s_estatus.md)

## `incorporación`

- [`buscar`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_buscar.md)
- [`devolver`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_devolver.md)
- [`inscribir`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_inscribir.md)
- [`preparar_entrega`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_preparar_entrega.md)
- [`admitir`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_admitir.md)
- [`conciliar`](incorporaci%C3%B3n/CLI_GESTIONAR_incorporaci%C3%B3n_conciliar.md)

## `sesión_kaizen`

- [`buscar`](sesi%C3%B3n_kaizen/CLI_GESTIONAR_sesi%C3%B3n_kaizen_buscar.md)
- [`comprobar`](sesi%C3%B3n_kaizen/CLI_GESTIONAR_sesi%C3%B3n_kaizen_comprobar.md)
- [`modificar`](sesi%C3%B3n_kaizen/CLI_GESTIONAR_sesi%C3%B3n_kaizen_modificar.md)

## `idiomas`

- [`mapa`](idiomas/CLI_GESTIONAR_idiomas_mapa.md)

## `modelo`

- [`buscar`](modelo/CLI_GESTIONAR_modelo_buscar.md)
- [`devolver`](modelo/CLI_GESTIONAR_modelo_devolver.md)
- [`inscribir`](modelo/CLI_GESTIONAR_modelo_inscribir.md)
- [`sondear`](modelo/CLI_GESTIONAR_modelo_sondear.md)
- [`conciliar`](modelo/CLI_GESTIONAR_modelo_conciliar.md)
- [`purgar`](modelo/CLI_GESTIONAR_modelo_purgar.md)

## `perfil`

- [`buscar`](perfil/CLI_GESTIONAR_perfil_buscar.md)
- [`devolver`](perfil/CLI_GESTIONAR_perfil_devolver.md)
- [`crear`](perfil/CLI_GESTIONAR_perfil_crear.md)
- [`revisar`](perfil/CLI_GESTIONAR_perfil_revisar.md)
- [`seleccionar`](perfil/CLI_GESTIONAR_perfil_seleccionar.md)

## `proyectos`

- [`inicializar`](proyectos/CLI_GESTIONAR_proyectos_inicializar.md)

## `sesión_del_proveedor`

- [`buscar`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_buscar.md)
- [`inscribir`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_inscribir.md)
- [`agrupar`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_agrupar.md)
- [`separar`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_separar.md)
- [`comprobar`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_comprobar.md)
- [`conciliar`](sesi%C3%B3n_del_proveedor/CLI_GESTIONAR_sesi%C3%B3n_del_proveedor_conciliar.md)

## `informe`

- [`buscar`](informe/CLI_GESTIONAR_informe_buscar.md)
- [`devolver`](informe/CLI_GESTIONAR_informe_devolver.md)
- [`crear`](informe/CLI_GESTIONAR_informe_crear.md)

## `reglas`

- [`buscar`](reglas/CLI_GESTIONAR_reglas_buscar.md)
- [`devolver`](reglas/CLI_GESTIONAR_reglas_devolver.md)
- [`calcular_hash`](reglas/CLI_GESTIONAR_reglas_calcular_hash.md)
- [`crear`](reglas/CLI_GESTIONAR_reglas_crear.md)
- [`editar`](reglas/CLI_GESTIONAR_reglas_editar.md)
- [`sincronizar`](reglas/CLI_GESTIONAR_reglas_sincronizar.md)

## `entorno_de_ejecución`

- [`iniciar`](entorno_de_ejecuci%C3%B3n/CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_iniciar.md)
- [`detener`](entorno_de_ejecuci%C3%B3n/CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_detener.md)
- [`conciliar`](entorno_de_ejecuci%C3%B3n/CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_conciliar.md)

## `habilidades`

- [`buscar`](habilidades/CLI_GESTIONAR_habilidades_buscar.md)
- [`inscribir`](habilidades/CLI_GESTIONAR_habilidades_inscribir.md)
- [`reconstruir`](habilidades/CLI_GESTIONAR_habilidades_reconstruir.md)
- [`conciliar`](habilidades/CLI_GESTIONAR_habilidades_conciliar.md)

## `vector`

- [`buscar`](vector/CLI_GESTIONAR_vector_buscar.md)
- [`reconstruir`](vector/CLI_GESTIONAR_vector_reconstruir.md)
- [`activar`](vector/CLI_GESTIONAR_vector_activar.md)
- [`conciliar`](vector/CLI_GESTIONAR_vector_conciliar.md)
- [`depurar`](vector/CLI_GESTIONAR_vector_depurar.md)

## `flujo_de_trabajo`

- [`buscar`](flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo_buscar.md)
- [`devolver`](flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo_devolver.md)
- [`inscribir`](flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo_inscribir.md)
- [`conciliar`](flujo_de_trabajo/CLI_GESTIONAR_flujo_de_trabajo_conciliar.md)
