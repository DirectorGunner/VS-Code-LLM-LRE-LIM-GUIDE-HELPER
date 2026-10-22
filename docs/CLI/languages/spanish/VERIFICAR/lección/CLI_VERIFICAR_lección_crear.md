<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar lección crear

[Índice del área y verbos disponibles](CLI_VERIFICAR_lecci%C3%B3n.md).

Promueve un APRENDIZAJE a una LECCIÓN cuando la investigación ha establecido su causa raíz, y registra esa causa, la explicación que la evidencia descarta y los archivos que distinguen ambas, cada uno leído y con su hash calculado al promoverlo. Úselo cuando se demuestre la causa de un problema de desempeño del modelo; la lección espera entonces al propietario y se convierte en PRECAUCIÓN solo por decisión suya.

Uso: `kaizen.py verificar lección crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_aprendizaje` | campo obligatorio | el APRENDIZAJE del que se promueve la lección |
| `causa_raíz` | campo obligatorio | la causa raíz establecida por la investigación, en un párrafo |
| `alternativa_rechazada` | campo obligatorio | la explicación que descarta la evidencia |
| `rutas_de_evidencia` | campo obligatorio | las rutas del repositorio de los archivos que demuestran la causa raíz, como un arreglo; cada uno se lee y se calcula su hash al promover |
| `título` | campo opcional | nombre de la lección en una línea; un nombre fijo si se omite |
| `resumen` | campo opcional | la lección en un párrafo; la causa raíz si se omite |
| `cuerpo` | campo opcional | el texto de la lección; la causa raíz y la alternativa rechazada si se omite |

Ejemplo: `kaizen.py verificar lección crear --entrada_json request.json --salida_json`
