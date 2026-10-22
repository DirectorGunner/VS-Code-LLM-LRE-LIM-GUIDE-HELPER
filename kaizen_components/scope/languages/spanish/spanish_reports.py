# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish question report labels, pagination prompts and summaries for Scope."""

PACK = {
    "unanswered.heading": "Preguntas sin responder",
    "unanswered.question": "Pregunta {number}: {id}",
    "unanswered.parent": "Registro principal: {record_id}",
    "unanswered.asked": "Formulada originalmente: {created_at}",
    "unanswered.observed": "Observada en: {observed_at}",
    "unanswered.source": "Raíz de datos de origen: {source_data_root}",
    "unanswered.empty": "No hay preguntas sin responder.",
    "unanswered.prompt": "-- {shown}/{count} -- Enter/{next_token} siguiente, {exit_token}/Ctrl+C salir: ",
    "unanswered.summary": "Se mostraron {shown} de {count} preguntas sin responder.",
    "unanswered.report_count": "Preguntas: {count}; máximo solicitado: {requested_count}",
    "unanswered.order": "Orden: {order}",
    "unanswered.saved": "Se guardaron {count} preguntas sin responder en {path}",
}
