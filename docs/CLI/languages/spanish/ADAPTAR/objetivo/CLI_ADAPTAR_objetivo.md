<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo

La ejecución del objetivo indica el ID del objetivo. `implementar` registra que todos los registros enumerados por el objetivo están completados o abandonados; `completar` sigue a implemented, con la aprobación registrada del propietario cuando el interruptor del objetivo es true; y `abandonar` abandona solo el objetivo con un motivo: nada bajo un objetivo se abandona con él. Una revisión del objetivo, de un registro que enumera o del trabajo bajo ese registro devuelve el objetivo a ready, salvo que el objetivo esté abandonado.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca objetivos por texto o enumera todos en orden. Úselo para localizar el objetivo al que pertenece un trabajo. | [CLI_ADAPTAR_objetivo_buscar.md](CLI_ADAPTAR_objetivo_buscar.md) |
| `devolver` | Devuelve un objetivo por id con su estado, sus registros enumerados y su id de revisión actual. Úselo cuando se necesite el objetivo completo, o su id de revisión antes de implementarlo, completarlo o abandonarlo. | [CLI_ADAPTAR_objetivo_devolver.md](CLI_ADAPTAR_objetivo_devolver.md) |
| `implementar` | Registra que cada registro que enumera un objetivo está completado o abandonado, lo que pasa el objetivo a implemented. Úselo cuando haya terminado el último programa, plan o registro de investigación que enumera el objetivo. | [CLI_ADAPTAR_objetivo_implementar.md](CLI_ADAPTAR_objetivo_implementar.md) |
| `completar` | Pasa un objetivo de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del objetivo lo exige. Úselo cuando cada registro que enumera el objetivo esté terminado y se acepte su resultado. | [CLI_ADAPTAR_objetivo_completar.md](CLI_ADAPTAR_objetivo_completar.md) |
| `abandonar` | Abandona solo un objetivo, con el motivo; nada bajo el objetivo se abandona con él. Úselo cuando el propietario descarte el objetivo o este ya no pueda cumplirse. | [CLI_ADAPTAR_objetivo_abandonar.md](CLI_ADAPTAR_objetivo_abandonar.md) |
