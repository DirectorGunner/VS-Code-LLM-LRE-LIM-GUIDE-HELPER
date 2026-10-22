<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [CONTRIBUTING.md](../../../CONTRIBUTING.md) · SHA-256: `b7e0fd41573bcaa5c3afeffc27bfd0d6565d75fc0e16ec98fe34aebefbbd1b38` · [Índice en español](INDEX.md)

<a id="contributing-to-agent-kaizen"></a>

# Cómo contribuir a Agent Kaizen

Gracias por considerar una contribución. Esta guía muestra y estandariza los procedimientos para que se acepte una contribución. En términos de modelos, es un contrato sobre cómo definir el alcance de un cambio, demostrar que funciona, firmarlo y abrir una pull request. Es breve a propósito.

Las contribuciones se ofrecen bajo la licencia [AGPL-3.0](../../../LICENSE) del repositorio, y cada commit debe llevar la firma de conformidad del [Developer Certificate of Origin](#sign-your-commits-dco).

No necesitas el arnés de Kaizen, su base de datos ni ningún registro de Kaizen para contribuir. Esa es la forma en que quienes mantienen el proyecto lo gestionan internamente; una pull request se evalúa por su diff, sus pruebas y la CI, no por ningún artefacto de Kaizen. No pegues en una PR identificadores de registros de Kaizen, registros JSON, niveles ni identificadores internos.

<a id="how-this-project-thinks-about-a-change"></a>

## Cómo concibe este proyecto un cambio

El proyecto organiza el trabajo como **SAVMI (Scope, Adapt, Verify, Manage, Improve)** (consulta [`KAIZEN_SYSTEM.md`](KAIZEN_SYSTEM.md)). Una buena pull request recorre los mismos cinco pasos. Este es el marco actual del proyecto; puede evolucionar.

La arquitectura, el diseño y el método se rigen por los documentos definitorios del repositorio en [`docs/`](../../): establecen el comportamiento diseñado del sistema, y los cambios los siguen. Una pull request que toca un comportamiento cubierto debe preservar las reglas del contrato y citar los identificadores de las reglas afectadas (`ARC-###`, `EXT-###`, `FLT-###`, `MOO-###`) cuando sea útil.

- **Scope**: un cambio enfocado. Indica qué es, por qué se necesita y qué archivos o superficies toca. Abre primero un issue para cualquier cambio grande o ambiguo.
- **Adapt**: realiza el cambio. Describe el contrato visible para el usuario (comportamiento, opciones o salida nuevos o modificados) y cualquier impacto de compatibilidad.
- **Verify**: reproduce el problema, agrega o actualiza una prueba que falle antes y pase después, y registra el comando exacto que ejecutaste y su resultado. La CI sobre el commit actual de tu PR es la comprobación autorizada; tu resultado local es una divulgación, no una prueba.
- **Manage**: indica los riesgos, cómo revertir el cambio y cualquier inquietud que no hayas resuelto. Un aviso del tipo «esta parte no está probada» es bienvenido y nunca se usa en tu contra, así que no cambies la etiqueta de una carencia conocida para que parezca limpia.
- **Improve**: deja el árbol mejor que antes con una prueba de regresión que proteja la corrección, documentación actualizada y una nota breve sobre lo que un lector futuro debería saber.

<a id="what-to-include-by-change-type"></a>

## Qué incluir según el tipo de cambio

| Cambio | Aportar (Scope / Adapt) | Demostrar (Verify) | Cerrar (Manage / Improve) |
| --- | --- | --- | --- |
| Documentación o recurso sin efecto en el comportamiento | Resumen, páginas o recursos afectados, «sin cambio de comportamiento» | Comprobación de enlaces o de renderizado | Mantener la documentación coherente; no se necesita prueba |
| Corrección de un error | Reproducción y la corrección enfocada | Prueba de regresión nueva o actualizada; comando exacto + resultado | Riesgos, reversión; la prueba protege la corrección |
| Funcionalidad | Alcance, contrato visible para el usuario, impacto de compatibilidad | Pruebas del comportamiento nuevo; comando exacto + resultado | Reversión, documentación, inquietudes declaradas |
| Superficie sensible (flujo de trabajo, dependencia, instalador, política, esquema, validador, ejecutor de pruebas, seguridad) | Justificación, manifiestos afectados, impacto en permisos o en la cadena de suministro | Suite completa + resultados locales exactos | Reversión; espera que quienes mantienen el proyecto revisen el diff antes de que la CI se ejecute sobre un fork |

<a id="set-up-and-run-the-tests"></a>

## Preparar el entorno y ejecutar las pruebas

Los comandos dependen del público: **contribuyentes, mantenedores y agentes** usan el envoltorio del intérprete compartido de la [sección de pruebas del README](README.md#testing), mientras que la **CI** usa comandos fijos de [`tests.yml`](../../../.github/workflows/tests.yml). La CI automática de tiempo de ejecución usa el alcance actual de Windows; los trabajos reales de tiempo de ejecución en Linux y de la extensión requieren una selección manual explícita de desarrollo. Los comandos de la CI pertenecen a quienes mantienen el proyecto y nunca se copian del texto de una pull request.

Sigue la configuración del [README](README.md#setup), que crea el entorno compartido de Kaizen bajo `DEVROOT`, y luego ejecuta el ejecutor de pruebas:

```powershell
# Windows
& "$env:DEVROOT\Python\venvs\kaizen\Scripts\python.exe" tests/run_tests.py
```

```sh
# Linux / macOS development evaluation only
"$DEVROOT/Python/venvs/kaizen/bin/python" tests/run_tests.py
```

Usa siempre `tests/run_tests.py`, nunca `python -m unittest tests.<module>` directamente: el ejecutor asigna la raíz de la ejecución bajo `work/`, fija los directorios temporales debajo de ella, agrega `tests/records` a la ruta del proceso hijo para que los módulos de registros de control importen su fixture, y elimina la raíz cuando termina la ejecución. `tests/run_tests.py --list-lanes` nombra los carriles `core` y `platform`.

La CI ejecuta automáticamente los carriles core y platform en Windows, además de una auditoría de dependencias. Los trabajos reales de tiempo de ejecución core/platform en Linux y de la extensión son selecciones manuales de desarrollo; el host Ubuntu de la auditoría de dependencias no constituye evidencia de tiempo de ejecución en Linux. Incluye en la pull request el comando que ejecutaste y su resultado.

<a id="sign-your-commits-dco"></a>

## Firma tus commits (DCO)

Cada commit debe llevar una línea `Signed-off-by` que certifique que tienes derecho a enviarlo bajo la licencia del proyecto, según el [Developer Certificate of Origin 1.1](https://developercertificate.org/). Agrégala automáticamente con:

```sh
git commit -s -m "Your message"
```

Esto agrega un tráiler como `Signed-off-by: Your Name <you@example.com>`. Para firmar commits que ya hiciste, usa `git rebase --signoff` sobre el rango y luego actualiza tu rama con `git push --force-with-lease`. La CI comprueba cada commit; un commit sin firma no supera la comprobación DCO y debe corregirse. Una vez configurada como comprobación de estado obligatoria, esa falla bloquea la fusión; hasta entonces, quienes mantienen el proyecto aplican la misma política manualmente. La firma es una declaración, no una comprobación criptográfica de identidad.

<a id="open-the-pull-request"></a>

## Abrir la pull request

- Completa la plantilla de pull request; refleja los pasos SAVMI anteriores.
- Mantén el cambio enfocado; las limpiezas no relacionadas van en su propia PR.
- Si contribuyes desde un fork externo, espera la aprobación de quienes mantienen el proyecto antes de que se ejecute tu código y después de cada commit nuevo. Esto autoriza solamente la ejecución en los runners. No es una revisión de código ni una aprobación para fusionar.
- Los cambios en una **superficie sensible** (ver arriba) reciben una revisión manual del diff antes de esa aprobación.
- Quien mantiene el proyecto toma la decisión final de fusión. Espera una respuesta en unas dos semanas; después de ese plazo, es válido enviar un recordatorio.

<a id="reporting-security-issues"></a>

## Informar problemas de seguridad

No abras un issue público para una vulnerabilidad sensible. Sigue la [vía de informe privado](SECURITY.md#reporting-a-vulnerability). Los errores no sensibles pueden ir en un issue público normal.

<a id="license"></a>

## Licencia

Al contribuir, aceptas que tus contribuciones se licencian bajo [AGPL-3.0](../../../LICENSE), la misma licencia del proyecto.
