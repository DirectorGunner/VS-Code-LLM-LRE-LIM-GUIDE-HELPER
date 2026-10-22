<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar entorno_de_ejecución

Ciclo de vida del entorno de ejecución local administrado de ComfyUI: iniciar, detener y conciliar.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `iniciar` | Inicia el entorno de ejecución local administrado de ComfyUI como un único proceso desacoplado de bucle local, registra su id de proceso y su archivo de registro, y espera hasta el tiempo límite a que responda; se rechaza un entorno que ya está en ejecución. Úselo antes de ejecutar un flujo de trabajo de ComfyUI cuando el entorno no esté activo. | [CLI_GESTIONAR_entorno_de_ejecución_iniciar.md](CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_iniciar.md) |
| `detener` | Detiene el entorno de ejecución local administrado de ComfyUI e informa que se detuvo solo cuando su proceso ha desaparecido. Úselo cuando termine el trabajo de generación y deba liberarse la memoria del entorno. | [CLI_GESTIONAR_entorno_de_ejecución_detener.md](CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_detener.md) |
| `conciliar` | Informa la instalación y el proceso del entorno de ejecución local administrado de ComfyUI y si responde su punto de conexión de bucle local, sin cambiar nada. Úselo antes de ejecutar un flujo de trabajo de ComfyUI o cuando falle una llamada de generación. | [CLI_GESTIONAR_entorno_de_ejecución_conciliar.md](CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n_conciliar.md) |
