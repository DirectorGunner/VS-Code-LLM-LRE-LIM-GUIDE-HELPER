<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [SECURITY.md](../../../SECURITY.md) · SHA-256: `7d48e508a32dfb06ec5ccedbc085879a5718e23d6d4e29213e789065227b4ec8` · [Índice en español](INDEX.md)

<a id="security-policy"></a>

# Política de seguridad

<a id="reporting-a-vulnerability"></a>

## Informar una vulnerabilidad

¿Encontraste un problema de seguridad sensible en el arnés Agent Kaizen? Infórmalo de forma privada mediante el [informe privado de vulnerabilidades](https://github.com/LevyBytes/agent-kaizen/security/advisories/new) de GitHub. Abre la pestaña **Security** del repositorio y elige **Report a vulnerability**. Así el informe se mantiene privado hasta que haya una corrección lista.

Para un error no sensible y sin riesgo de explotación, un [issue público](https://github.com/LevyBytes/agent-kaizen/issues/new) normal es adecuado y se clasifica más rápido. No hay un correo electrónico de seguridad; usa en su lugar el formulario de aviso privado.

Incluye:

- lo que observaste y por qué es un problema de seguridad;
- el comando exacto o los pasos para reproducirlo;
- el commit en el que estás (`git rev-parse --short HEAD`) y tu sistema operativo + versión de Python.

<a id="scope"></a>

## Alcance

Dentro del alcance: el código del arnés en este repositorio, es decir, `kaizen.py`, `kaizen_components/`, la infraestructura de pruebas y aceptación bajo `tests/`, y los scripts de configuración e instalación bajo `setup/`.

Fuera del alcance:

- **Tus datos y los servicios externos que elijas.** De forma predeterminada, los registros del proyecto se guardan en la base de datos local (`db/`). Las funciones configuradas explícitamente de modelos, ComfyUI, agentes de proveedores, sincronización o control de la flota y remotos de Git pueden enviar datos propios de cada operación a los servicios o extremos que selecciones; la configuración también puede descargar dependencias (consulta las [preguntas frecuentes](README.md#faq)). El manejo propio de esos servicios queda fuera del alcance, pero un error del arnés que transmita más de lo que requiere la operación o configuración seleccionada sí está dentro del alcance.
- Dependencias de terceros: infórmalas en su proyecto de origen. En los envíos a `main` y en las pull requests, el trabajo `audit` de la CI ejecuta `pip-audit` sobre los requisitos core, de documentación y opcionales de PyTorch.

<a id="related-hardening"></a>

## Refuerzo relacionado

- `.github/secret_scanning.yml`: el escaneo de secretos de GitHub está habilitado; solo excluye `tests/test_redaction.py`, que contiene fixtures con *forma* de secreto usados para demostrar que la barrera de ocultación los rechaza.
- `kaizen_components/redaction.py`: las rutas de escritura de archivos y registros pasan por una barrera de ocultación que rechaza las cadenas con forma de secreto antes de que se guarden.

<a id="skill-store-trust-boundary"></a>

## Límite de confianza del almacén de habilidades

Trata el almacén externo de habilidades configurado como una entrada de instrucciones y código confiable y controlada por el operador. Ninguna hoja de Kaizen coloca la prosa del `SKILL.md` de un paquete en el contexto del modelo; un host lee una habilidad enlazada mediante su propio enlace de carpeta, y la contención, la validación, los hashes vigentes del paquete y una superficie correcta del host seleccionado no pueden volver seguras unas instrucciones no confiables. La política de proyecto de Claude tiene un escritor admitido de cuatro estados; la política de Codex es actualmente solo de auditoría y está activada por defecto porque no existe un escritor admitido local al proyecto. Una etiqueta `published` significa solo que un remoto Git configurado del paquete se valida como GitHub; `staged` significa que no. El estado de publicación no es una decisión de confianza ni de activación, y un paquete preparado no se deshabilita automáticamente. Las lecturas y comprobaciones del inventario de habilidades no descargan ni publican repositorios, no instalan enlaces, no cambian la política del host, no habilitan habilidades ni ejecutan scripts de paquetes.
