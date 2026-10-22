<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo reconstruir

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Construye el grafo de fuentes de una carpeta de proyecto a partir de sus archivos actuales y, cuando está disponible, de su historial de Git: paquetes, archivos, clases, funciones y secciones de documentos, con contención y llamadas respaldadas por evidencia, y verifica el nuevo almacén antes de que reemplace al anterior. Úselo cuando falte un grafo, se rechace por no coincidir o deba construirse de nuevo desde cero.

Lee las fuentes sin ejecutarlas ni instalarlas, toma los commits más recientes según knowledge_graph.history_commits cuando el historial de Git está disponible y escribe el almacén en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py ($KAIZEN para Kaizen mismo, o $DEVROOT/PROJECTS/Kaizen_<project folder name> en los demás casos), en db/graph/knowledge.db para la carpeta propia de ese proyecto y en db/graph/<checkout id>/knowledge.db para cualquier otra, con su registro y la página bajo graph/knowledge/<checkout id> en la misma carpeta.

Los archivos actuales siguen knowledge_graph.source_policy, incluidos los archivos .gitignore locales y las exclusiones explícitas. Git es opcional. Cuando no está disponible, la carpeta actual igualmente se construye; los cuadros de commits almacenados previamente se conservan y se marcan como no verificados contra el Git actual. El informe indica el motivo de indisponibilidad del historial y la cobertura de lenguajes y configuración TypeScript de cada revisión.

Los commits disponibles siguen el orden de ascendencia, nunca la marca de tiempo de registro del commit: una fusión sigue a sus padres y HEAD es el commit más reciente. El cuadro de la carpeta actual sigue al historial conservado.

El almacén y la página nuevos se verifican antes del primer cambio activo, y cada paso activo se comprueba; un paso fallido restaura el almacén, la página y el registro anteriores desde copias de recuperación y los verifica, o informa la inconsistencia e identifica las copias que no pudieron restaurarse. La publicación no es resistente a fallos abruptos ni protege a lectores simultáneos.

Uso: `kaizen.py gestionar grafo reconstruir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta cuyo grafo se construye o se lee, conservado en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py; Git es opcional; una ruta relativa se toma desde la raíz de la herramienta; por defecto, la carpeta de ese proyecto; un árbol de trabajo vinculado es una copia de trabajo propia |

Ejemplo: `kaizen.py gestionar grafo reconstruir --salida_json`
