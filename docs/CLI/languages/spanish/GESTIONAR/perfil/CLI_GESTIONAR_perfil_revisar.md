<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar perfil revisar

[Índice del área y verbos disponibles](CLI_GESTIONAR_perfil.md).

Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: establecer cambia el modo de permisos de un perfil, sus raíces de escritura bajo la raíz de datos, nunca db/, o su resumen, mientras listar y mostrar leen perfiles; `gestionar perfil crear` y `gestionar perfil seleccionar` hacen lo mismo. Úselo cuando el propietario cambie un perfil existente.

Uso: `kaizen.py gestionar perfil revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | listar\|mostrar\|establecer; listar si se omite. El almacén de perfiles lee la acción del cuerpo, cualquiera sea el verbo indicado. Valores admitidos: listar \| mostrar \| establecer. |
| `nombre` | campo opcional | el nombre del perfil; obligatorio para mostrar y establecer |
| `modo_de_permisos` | campo opcional | establecer: planificar\|preguntar\|agente\|completo. Valores admitidos: planificar \| preguntar \| agente \| completo. |
| `raíces_de_escritura_designadas` | campo opcional | establecer: raíces en las que puede escribir el perfil, como una lista, relativas a la raíz de datos del proyecto, que es $KAIZEN cuando Kaizen trabaja sobre sí mismo y $DEVROOT/PROJECTS/Kaizen_<project folder name> en los demás casos; nunca db/ |
| `resumen` | campo opcional | establecer: el resumen del perfil; si se omite, se usa el resumen predeterminado generado para el perfil |

Ejemplo: `kaizen.py gestionar perfil revisar --entrada_json request.json --salida_json`
