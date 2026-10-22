# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/fleet."""

PACK = {
    'runtime.fleet.required_action.active_lease_holder_may': 'solo el titular del arrendamiento activo puede '
                                                             'fusionar en la rama de integración',
    'runtime.fleet.required_action.active_lease_scope_release': 'no hay ningún arrendamiento activo sobre este '
                                                                'alcance que liberar',
    'runtime.fleet.required_action.active_lease_scope_revoke': 'no hay ningún arrendamiento activo sobre este '
                                                               'alcance que revocar',
    'runtime.fleet.required_action.apply_active_worktree_needs': 'aplicar en el árbol de trabajo activo necesita '
                                                                 "una aprobación en estado 'approved'",
    'runtime.fleet.required_action.bind_local_control_tailnet': 'enlaza 127.0.0.1 para el control local, o una '
                                                                'dirección de la tailnet',
    'runtime.fleet.required_action.bind_tailnet_interface_join': 'enlaza una interfaz de la tailnet (únete a la '
                                                                 'tailnet) o usa loopback',
    'runtime.fleet.required_action.body_carry_events_coord': 'el cuerpo debe llevar events: [filas coord_event]',
    'runtime.fleet.required_action.body_carry_scope_key': 'el cuerpo debe llevar scope_key',
    'runtime.fleet.required_action.body_carry_scope_key_target': 'el cuerpo debe llevar scope_key, target_node, '
                                                                 'task',
    'runtime.fleet.required_action.call_digest_readonly_existing': 'llama a digest_readonly sobre un almacén de '
                                                                   'flota solo existente',
    'runtime.fleet.required_action.check_dispatch_id_list': 'comprueba el id del despacho con list',
    'runtime.fleet.required_action.check_hub_daemon_control': 'comprueba el demonio del concentrador y '
                                                              'KAIZEN_CONTROL_BIND en main',
    'runtime.fleet.required_action.chunks_may_target_paths': 'los fragmentos solo pueden apuntar a rutas '
                                                             'declaradas en el manifiesto',
    'runtime.fleet.required_action.commit_stash_dirty_tree': 'confirma o guarda en stash el árbol sucio, o '
                                                             'adquiere como titular anterior',
    'runtime.fleet.required_action.content_length_non_negative': 'Content-Length debe ser un entero no negativo',
    'runtime.fleet.required_action.coordinator_sole_grantor_may': 'solo el coordinador (único otorgante) puede '
                                                                  'otorgar, renovar, revocar o transferir; '
                                                                  'reclama primero el rol',
    'runtime.fleet.required_action.data_b64_valid_base64': 'data_b64 debe ser base64 válido',
    'runtime.fleet.required_action.declare_assumed_epoch_every': 'declara assumed_epoch en cada mutación del '
                                                                 'otorgante: lee la época actual del coordinador '
                                                                 '(fleet digest) y pásala',
    'runtime.fleet.required_action.dispatchs_target_node_may': 'solo el nodo destino del despacho puede '
                                                               'aceptarlo',
    'runtime.fleet.required_action.dispatchs_target_node_may_advance': 'solo el nodo destino del despacho puede '
                                                                       'avanzar esta transición',
    'runtime.fleet.required_action.every_submitted_path_exist': 'cada ruta enviada debe existir',
    'runtime.fleet.required_action.every_submitted_path_repo': 'cada ruta enviada debe ser relativa al '
                                                               "repositorio, sin segmentos '..', barra inicial ni "
                                                               'letra de unidad',
    'runtime.fleet.required_action.every_submitted_path_stay': 'cada ruta enviada debe quedar dentro del '
                                                               'directorio files/ del envío',
    'runtime.fleet.required_action.exchange_never_writes_working': 'el intercambio nunca escribe en el árbol de '
                                                                   'trabajo; aprueba el envío e impleméntalo '
                                                                   'desde work/ como un proceso SAVMI en main',
    'runtime.fleet.required_action.git_apply_failed_clean': 'git apply falló tras una comprobación limpia; '
                                                            'inspecciona el estado del árbol',
    'runtime.fleet.required_action.grant_lease_renewing': 'otorga el arrendamiento antes de renovarlo',
    'runtime.fleet.required_action.hold_lease_scope_key': 'mantén el arrendamiento sobre scope_key antes de '
                                                          'despachar',
    'runtime.fleet.required_action.hub_reachable_claim_without': 'el concentrador es alcanzable; reclama sin '
                                                                 'isolated=True (se aplican las reglas de '
                                                                 'disputa) o transfiere el rol',
    'runtime.fleet.required_action.hub_restore_suspected_verify': 'se sospecha una restauración del '
                                                                  'concentrador: verifícalo y después vuelve a '
                                                                  'arrancarlo según '
                                                                  'vscode_ext/runbooks/hub.md; establece '
                                                                  'KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1 para '
                                                                  'UNA aceptación deliberada',
    'runtime.fleet.required_action.implement_staged_folder_savmi': 'implementa desde la carpeta preparada como '
                                                                   'un proceso SAVMI en main; el intercambio '
                                                                   'mismo no escribe nada fuera de work/',
    'runtime.fleet.required_action.lease_holder_may_release': 'solo el titular del arrendamiento puede liberarlo',
    'runtime.fleet.required_action.merge_failed_without_conflict': 'la fusión falló sin marcadores de conflicto '
                                                                   '(rama desconocida o historia no '
                                                                   'relacionada); corrige la referencia y '
                                                                   'reintenta',
    'runtime.fleet.required_action.mutating_control_posts_carry': 'los envíos de control que mutan deben llevar '
                                                                  'origin_node',
    'runtime.fleet.required_action.node_id_single_non': 'node_id debe ser un único token no vacío seguro para '
                                                        'referencias',
    'runtime.fleet.required_action.open_fleet_store_through': 'abre el almacén de flota mediante una operación '
                                                              'explícita de escritura o inicio',
    'runtime.fleet.required_action.open_submission_v1_manifest': 'abre el envío primero con '
                                                                 '/v1/submission/manifest',
    'runtime.fleet.required_action.pass_git_runner_repo': 'pasa un git_runner o un repo_root',
    'runtime.fleet.required_action.process_supervisor_relay_configured': 'no hay ningún relé de supervisor en '
                                                                         'proceso configurado para dirigir o '
                                                                         'cancelar en vivo',
    'runtime.fleet.required_action.provide_node_identity_dict': 'proporciona un diccionario de identidad de nodo '
                                                                'con un node_id no vacío',
    'runtime.fleet.required_action.pull_coord_ledger_manage': 'trae el libro de coordinación (`manage fleet '
                                                              'reconcile`) antes de adquirir este alcance',
    'runtime.fleet.required_action.read_current_coordinator_epoch': 'vuelve a leer la época actual del '
                                                                    'coordinador (fleet digest) y reintenta; una '
                                                                    'época de controlador obsoleta es una '
                                                                    'partición',
    'runtime.fleet.required_action.recompute_manifest_sha256_over': 'recalcula manifest_sha256 sobre el JSON '
                                                                    'canónico del manifiesto',
    'runtime.fleet.required_action.reconnect_hub_retry_use': 'vuelve a conectar con el concentrador y reintenta, '
                                                             'o usa el modo de aviso (AP) para la coordinación '
                                                             'solo local',
    'runtime.fleet.required_action.release_revoke_held_authoritative': 'libera o revoca el arrendamiento '
                                                                       'autoritativo retenido antes de '
                                                                       'otorgarlo a otro titular',
    'runtime.fleet.required_action.resend_chunk_bytes_did': 'reenvía el fragmento; sus bytes no coincidieron con '
                                                            'chunk_sha256',
    'runtime.fleet.required_action.resend_failed_files_nothing': 'reenvía los archivos fallidos; no se aplicó '
                                                                 'nada',
    'runtime.fleet.required_action.resolve_conflict_off_band': 'resuelve el conflicto fuera de banda y después '
                                                               'llama a resolve_conflict(); el árbol se restauró '
                                                               'limpio',
    'runtime.fleet.required_action.resolve_fork_recommend': 'resuelve la bifurcación: {options} (se recomienda '
                                                            '{recommendation})',
    'runtime.fleet.required_action.returned_patch_apply_cleanly': 'el parche devuelto no se aplica limpiamente '
                                                                  'sobre el árbol local; el árbol NO se modificó',
    'runtime.fleet.required_action.route_fleet_operations_through': 'encamina las operaciones de flota a través '
                                                                    'del titular existente',
    'runtime.fleet.required_action.send_json_body': 'envía un cuerpo JSON',
    'runtime.fleet.required_action.send_manifest': 'envía {manifest: {name, machine, files[], deletes[], '
                                                   'manifest_sha256}}',
    'runtime.fleet.required_action.submit_repo_relative_paths': 'envía solo rutas relativas al repositorio',
    'runtime.fleet.required_action.submit_repo_relative_paths_parent': 'envía rutas relativas al repositorio sin '
                                                                       'segmento padre, raíz absoluta, letra de '
                                                                       'unidad ni componente .git',
    'runtime.fleet.required_action.task_single_non_empty': 'task debe ser un único token no vacío sin espacios, '
                                                           "barras ni '..'",
    'runtime.fleet.required_action.transfer_role_pinned_holder': 'transfiere el rol desde el titular fijado, o '
                                                                 'haz que lo desfije (reclamación itinerante) '
                                                                 'primero',
    'runtime.fleet.required_action.ttl_integer': 'ttl_s debe ser un entero',
    'runtime.fleet.required_action.use_allowed_event_kind': 'usa un par permitido (event_kind x marker)',
}
