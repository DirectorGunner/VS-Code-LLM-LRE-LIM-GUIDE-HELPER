<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo sondear

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Sondea la disponibilidad de modelos y guarda la salud y los modelos anunciados de cada punto de conexión: uno con --id o, si no, los backends locales configurados, cargando pesos donde haga falta, y cada punto de conexión habilitado. Úselo después de registrar un punto de conexión o cuando falle un carril de modelo.

Con --id, sondea únicamente ese punto de conexión, aunque esté deshabilitado. Sin --id, sondea los backends locales configurados, cargando los pesos cuando corresponda, y luego todos los puntos de conexión habilitados.

El resultado de cada punto de conexión incluye en advertised_models los ids de modelos que enumera en <base_url>/models. model_advertised informa si su modelo registrado figura en esa lista. La fila del punto de conexión guarda ambos campos junto con health y last_probe.

Una lista de modelos no disponible o malformada establece advertised_models y model_advertised en null; no reemplaza el estado de salud medido de forma independiente. Inspeccione los resultados de los carriles y la configuración del punto de conexión cuando falle un sondeo.

Uso: `kaizen.py gestionar modelo sondear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar modelo sondear --salida_json`
