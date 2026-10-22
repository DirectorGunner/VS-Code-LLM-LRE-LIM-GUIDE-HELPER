<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar configuración comprobar

[Índice del área y verbos disponibles](CLI_VERIFICAR_configuraci%C3%B3n.md).

Informa si la generación de configuración registrada más reciente aún coincide con los bytes de configuration.toml, y qué claves se agregaron o quitaron desde que se registró; no escribe nada. Úselo después de editar configuration.toml, o cuando un ajuste parezca no surtir efecto, para saber si debe ejecutarse `gestionar configuración sincronizar`.

Uso: `kaizen.py verificar configuración comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py verificar configuración comprobar --salida_json`
