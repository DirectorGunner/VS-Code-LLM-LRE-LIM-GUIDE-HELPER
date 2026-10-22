"""Human campaign CLI spellings over canonical command and argument identities."""
from __future__ import annotations

import argparse
from typing import NoReturn

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import word
from kaizen_components.savmi.catalogue.validation import _domain, normalize_token


COMMANDS = ('prepare', 'verify', 'integrate', 'reprocess', 'status', 'purge', 'conformance', 'scan', 'contract',
            'repin')
FLAGS = {
    'prepare': (('rel', True),),
    'verify': (('rel', True), ('patches', True)),
    'integrate': (('rel', True), ('patches', True), ('review', False)),
    'reprocess': (('rel', True), ('completion-sha256', False), ('apply', False)),
    'scan': (('limit', False),),
    'conformance': (('target', False), ('words', False), ('all', False)),
}
# The operations of the conformance command, and the flags each takes; an approval needs both of its flags.
CONFORMANCE = ('start', 'status', 'approve', 'deploy')
CONFORMANCE_FLAGS = {'start': (), 'status': (), 'approve': ('target', 'words'), 'deploy': ('all',)}
SWITCHES = ('apply', 'all')


def validate_catalogue(pack, *, fail):
    """Check identities in the exact command and option scopes that admit them."""
    _domain(pack, 'campaign.commands', tuple(('campaign.command.' + name, '') for name in COMMANDS), fail)
    _domain(pack, 'campaign.root_flags', (('flag.help', '--'), ('campaign.flag.campaign', '--')), fail)
    for name in COMMANDS:
        entries = (('flag.help', '--'),) + tuple(('campaign.flag.' + flag, '--') for flag, _ in FLAGS.get(name, ()))
        _domain(pack, 'campaign.flags.' + name, entries, fail)
    _domain(pack, 'campaign.conformance', tuple(('campaign.conformance.' + name, '') for name in CONFORMANCE), fail)


def flag_word(name):
    return word('flag.help') if name == 'help' else word('campaign.flag.' + name)


def _operation(text):
    """The conformance operation a localized or canonical operation word names."""

    names = {normalize_token(name): name for name in CONFORMANCE}
    names.update({normalize_token(word('campaign.conformance.' + name)): name for name in CONFORMANCE})
    found = names.get(normalize_token(text))
    if found is None:
        raise argparse.ArgumentTypeError(word(
            'campaign.error.conformance.operation', value=text,
            operations=', '.join(word('campaign.conformance.' + name) for name in CONFORMANCE)))
    return found


def check_conformance(parser, args):
    """Refuse a conformance operation given a flag it does not take, or an approval without its target and words,
    which no single argument can say, with the conformance command's usage."""

    if getattr(args, 'command', None) != 'conformance':
        return
    child = parser.conformance or parser
    for flag, _required in FLAGS['conformance']:
        if getattr(args, flag) not in (None, False) and flag not in CONFORMANCE_FLAGS[args.operation]:
            child.error(word('campaign.error.conformance.flag',
                             operation=word('campaign.conformance.' + args.operation), flag=flag_word(flag)))
    if args.operation == 'approve' and (args.target is None or args.words is None):
        child.error(word('campaign.error.conformance.approval', approve=word('campaign.conformance.approve'),
                         target=flag_word('target'), words=flag_word('words')))


class HelpRequested(Exception):
    def __init__(self, parser):
        self.parser = parser


class _Help(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        raise HelpRequested(parser)


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        # A subcommand's program name is the parent's usage formatted with an empty prefix, which stays empty.
        super().add_usage(usage, actions, groups, prefix=word('campaign.usage') + ' ' if prefix is None else prefix)


class _Commands(dict):
    def __init__(self):
        super().__init__()
        self.aliases = {}

    def bind(self, canonical, surface):
        self.aliases[normalize_token(canonical)] = surface
        self.aliases[normalize_token(surface)] = surface

    def _key(self, key):
        return self.aliases.get(normalize_token(key), key) if isinstance(key, str) else key

    def __contains__(self, key):
        return super().__contains__(self._key(key))

    def __getitem__(self, key):
        return super().__getitem__(self._key(key))


class CampaignParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.update(add_help=False, allow_abbrev=False, formatter_class=_Formatter)
        super().__init__(*args, **kwargs)
        self._positionals.title = word('campaign.arguments')
        self._optionals.title = word('campaign.options')
        self.aliases = {}
        # The conformance command's own parser, whose usage a refused combination of its arguments shows.
        self.conformance: CampaignParser | None = None
        self.public_flag('help', action=_Help, nargs=0, help=word('campaign.help'))
        self.aliases['-h'] = flag_word('help')

    def public_flag(self, name, **kwargs):
        surface = flag_word(name)
        self.aliases[normalize_token('--' + name)] = surface
        self.aliases[normalize_token(surface)] = surface
        return self.add_argument(surface, **kwargs)

    def _parse_optional(self, arg_string):
        name, separator, value = arg_string.partition('=')
        surface = self.aliases.get(normalize_token(name))
        if surface is not None:
            arg_string = surface + separator + value
        return super()._parse_optional(arg_string)

    def error(self, message) -> NoReturn:
        raise KaizenDenied('DENIED_CAMPAIGN_USAGE', {
            'message': word('campaign.error.message'), 'diagnostic': message,
            'usage': self.format_usage().strip(),
            'required_action': word('campaign.error.action', command=self.prog, help=flag_word('help')),
        }, exit_code=2)


def build_parser():
    parser = CampaignParser(prog='reprose-campaign', description=word('campaign.description'))
    parser.public_flag('campaign', dest='campaign', default=None,
                       metavar=flag_word('campaign').lstrip('-').upper(), help=word('campaign.help.flag.campaign'))
    commands = parser.add_subparsers(dest='command', required=True, metavar=word('campaign.command_metavar'))
    choices = _Commands()
    commands._name_parser_map = choices
    commands.choices = choices
    for name in COMMANDS:
        surface = word('campaign.command.' + name)
        description = (word('campaign.help.reprocess', apply=flag_word('apply')) if name == 'reprocess'
                       else word('campaign.help.' + name))
        child = commands.add_parser(surface, help=description, description=description)
        choices.bind(name, surface)
        child.set_defaults(command=name)
        if name == 'conformance':
            parser.conformance = child
            surfaces = {operation: word('campaign.conformance.' + operation) for operation in CONFORMANCE}
            child.add_argument('operation', type=_operation, metavar=word('campaign.conformance_metavar'),
                               help=word('campaign.help.conformance.operation', **surfaces, target=flag_word('target'),
                                         words=flag_word('words'), all=flag_word('all')))
        for flag, required in FLAGS.get(name, ()):
            settings = {'dest': flag.replace('-', '_'), 'required': required,
                        'help': word('campaign.help.flag.' + flag)}
            if flag in SWITCHES:
                settings['action'] = 'store_true'
            else:
                settings.update(default=None, type=int if flag == 'limit' else str,
                                metavar=flag_word(flag).lstrip('-').replace('-', '_').upper())
            child.public_flag(flag, **settings)
    return parser
