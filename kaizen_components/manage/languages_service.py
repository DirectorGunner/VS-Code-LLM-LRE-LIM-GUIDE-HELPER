"""Dispatch explicit language-map generation, one map per language with a pack, with localized typed failures."""
import re
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import using_language, word
from kaizen_components.language_metadata import MetadataError, header
from pathlib import Path


def languages():
    """English, then in name order every other language some catalogue owner holds a pack manifest for."""

    from kaizen_components.language_pack_data import ROOT
    from kaizen_components.savmi.catalogue.owners import OWNERS

    found = {manifest.parent.name for owner in OWNERS
             for manifest in ROOT.joinpath(*owner.split('.'), 'languages').glob('*/__init__.py')
             if re.fullmatch(r'[a-z][a-z0-9_]*', manifest.parent.name)}
    return ('english', *sorted(found - {'english'}))


def execute(leaf, verb, options):
    if not options.get('--generate'):
        from kaizen_components.savmi.help_text import render_leaf
        return {'status': 'OK', 'message': render_leaf(leaf.family, leaf.area, leaf.verb)}
    from kaizen_components.paths import DATA_ROOT, SOURCE_ROOT
    from kaizen_components.manage.language_inventory import InventoryError
    from kaizen_components.manage.language_map import generate
    results = []
    try:
        for language in languages():
            with using_language(language):
                results.append(generate(SOURCE_ROOT, DATA_ROOT))
    except MetadataError as error:
        raise KaizenDenied('DENIED_LANGUAGE_MAP_METADATA', {
            'operation': 'metadata', 'path': error.path, 'field': error.field, 'reason': error.issue,
            'example': header(getattr(error, 'language', None) or 'english', 'messages', Path(error.path).suffix).strip(),
            'message': word('language_map.metadata_error', path=error.path, field=error.field),
            'required_action': word('language_map.metadata_action'),
        }, exit_code=2) from None
    except InventoryError as error:
        raise KaizenDenied('DENIED_LANGUAGE_MAP_' + error.reason.upper(), {
            'operation': error.operation, 'path': error.path, 'reason': error.reason,
            'message': word('language_map.error', path=error.path,
                            reason=word('language_map.reason.' + error.reason)),
            'required_action': word('language_map.action.' + error.reason),
        }, exit_code=2) from None
    lines = []
    for result in results:
        lines.append(word('language_map.success', path=result['path'], folders=result['folders']))
        drift = result['translation_drift']
        if drift['documents']:
            lines.append(word('language_map.drift', documents=drift['documents'], current=drift['current'],
                              source_changed=len(drift['source_changed']),
                              translation_changed=len(drift['translation_changed']),
                              header_stale=len(drift['header_stale']), missing=len(drift['missing']),
                              untranslated=len(drift['untranslated'])))
    return {'status': 'OK', 'language_maps': results, 'message': '\n'.join(lines)}
