# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: selectors_arguments."""

from __future__ import annotations

PACK: dict[str, str] = {
 'flag.outputfile': '--archivo_de_salida',
 'flag.outputfile.help': 'acepta dos valores: una cantidad decimal positiva y recientes|antiguas; guarda como máximo esa cantidad de preguntas abiertas en un archivo Markdown en KAIZEN/generation/reports sin solicitar interacción',
 'flag.id.question.search.help': 'id exacto de objetivo, programa, plan o investigación; enumera las preguntas formuladas a ese registro',
 'flag.initialize': '--inicializar',
 'flag.initialize.help': 'tres o cuatro palabras en minúsculas unidas por guiones bajos, de 35 caracteres como máximo, que '
                         'nombran el plan; asigna work/<yyyyMMddHHmm>_<words>/ bajo la raíz de datos del proyecto, registra la '
                         'asignación y responde las rutas de PLAN_INITIALIZE.json y TASKLIST.json que deben escribirse; se '
                         'rechaza junto con --entrada_json',
 'flag.id.answer.search.help': 'id exacto de objetivo, programa, plan o investigación; enumera las preguntas respondidas de ese registro',
 'flag.yt': '-yt',
 'flag.yt.help': 'id de video de YouTube o URL de visualización; sus pistas de subtítulos en inglés se guardan bajo generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/',
 'flag.doctrine_ids': (
    '--ids_doctrinales'),
 'flag.doctrine_ids.help': (
    'identificadores visibles de las reglas y definiciones publicadas que sigue el registro, separados por '
    'comas, como KAI-001,EXT-001,DIC-001, o identificadores permanentes con --ids_permanentes; junto con '
    '--id reemplaza la lista sin archivo JSON y se rechaza si también se indica --entrada_json')}
