"""Pure selected-language presentation for the documented Python setup helpers."""
from __future__ import annotations

import argparse
import sys
import unicodedata
from contextlib import ExitStack, contextmanager

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import read_topic
ENGLISH = read_topic('setup', 'english', 'english_selectors_arguments')
SPANISH = read_topic('setup', 'spanish', 'spanish_selectors_arguments')
from kaizen_components.savmi.catalogue import (
    active_language, fallback_word, normalize_token, using_language, word,
)


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix=word('runtime.manage.setup.usage') + ' ')


class SetupParser(argparse.ArgumentParser):
    """Keep canonical destinations while showing and admitting explicit catalogue aliases."""

    def __init__(self, **kwargs):
        super().__init__(add_help=False, formatter_class=_Formatter, **kwargs)
        self._positionals.title = word('runtime.manage.setup.arguments')
        self._optionals.title = word('runtime.manage.setup.options')
        self._aliases = {}
        self.canonical_diagnostic = None
        self.public_flag('--help', word('flag.help'), short='-h', action='help',
                         help=word('runtime.manage.setup.help'))
        self.public_flag('--language-pack', word('setup.flag.language'), dest='_language_pack',
                         metavar=word('setup.metavar.language'), default=None,
                         help=word('runtime.manage.setup.language_help'))

    def public_flag(self, canonical, surface, *, short=None, **kwargs):
        options = list(dict.fromkeys(value for value in (surface, canonical, short) if value))
        for option in options:
            valid = (isinstance(option, str) and (option == short or (option.startswith('--') and not option.startswith('---')))
                     and option.lstrip('-') and option.lstrip('-')[0].isalpha()
                     and all(character.isalnum() or unicodedata.category(character).startswith('M')
                             or character in '_-' for character in option.lstrip('-')))
            if not valid:
                self.exit(2, word('runtime.manage.setup.alias_invalid', flag=option) + '\n')
            folded = normalize_token(option)
            previous = self._aliases.get(folded)
            if previous is not None and previous != canonical:
                self.exit(2, word('runtime.manage.setup.alias_collision', first=previous, second=canonical) + '\n')
            self._aliases[folded] = canonical
        return self.add_argument(*options, **kwargs)

    def parse_args(self, args=None, namespace=None):
        result = super().parse_args(args, namespace)
        # Full language spellings are removed before selection. A prefix must not select a
        # different language after help and aliases have already been constructed.
        if result._language_pack is not None:
            self.error('language selector must use its complete declared spelling')
        return result

    def error(self, message):
        # Keep the stdlib's diagnostic intact for callers; the terminal refusal is owned prose.
        self.canonical_diagnostic = message
        self.print_usage(sys.stderr)
        self.exit(2, word('runtime.manage.setup.usage_error', command=self.prog, help=word('flag.help'), detail=message) + '\n')


@contextmanager
def language_arguments(argv=None):
    """Strip only declared selector tokens, select once, and always restore the caller context."""
    tokens = list(sys.argv[1:] if argv is None else argv)
    selectors = {ENGLISH['setup.flag.language'], SPANISH['setup.flag.language']}
    selected = None
    problem = None
    remaining = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == '--':
            remaining.extend(tokens[index:])
            break
        flag, equals, value = token.partition('=')
        if flag not in selectors:
            remaining.append(token)
            index += 1
            continue
        if selected is not None:
            problem = ('duplicate', flag)
            break
        if not equals:
            if index + 1 >= len(tokens) or tokens[index + 1].startswith('-'):
                problem = ('missing', flag)
                break
            index += 1
            value = tokens[index]
        if not value:
            problem = ('missing', flag)
            break
        selected = value
        index += 1
    with ExitStack() as stack:
        try:
            language = active_language() if selected is None else selected
            stack.enter_context(using_language(language))
        except KaizenDenied as denied:
            print(denied.code, file=sys.stderr)
            print(fallback_word('runtime.manage.setup.language_invalid',
                                flag=ENGLISH['setup.flag.language'],
                                value=selected if selected is not None else 'cli.language_pack'), file=sys.stderr)
            raise SystemExit(denied.exit_code) from None
        if problem is not None:
            kind, flag = problem
            message = (word('runtime.manage.setup.language_duplicate', flag=flag) if kind == 'duplicate'
                       else word('runtime.manage.setup.language_missing', flag=flag))
            print(message, file=sys.stderr)
            raise SystemExit(2)
        yield remaining
