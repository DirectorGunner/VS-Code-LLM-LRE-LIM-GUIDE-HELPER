"""Public daemon syntax and presentation over unchanged canonical wire identities."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any, NoReturn

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import word
from kaizen_components.savmi.catalogue.validation import _domain, normalize_token


COMMANDS = ("run", "status", "steer", "approve", "cancel", "attach", "dispatch-poll", "orchestrate", "session")
SESSION_COMMANDS = ("capabilities", "start", "turn", "close", "list", "events", "steer", "interrupt", "kill")
CHOICES = {
    "decision": ("approve", "deny"),
    "permission_mode": ("plan", "ask", "agent", "full"),
    "auth_mode": ("none", "subscription", "api-key"),
    "controller": ("kaizen_controlled", "externally_controlled"),
}
RESERVED_ROOTS = ("profile-store", "capability-snapshot", "runtime-availability")
FORMATTED_KEYS = frozenset({"daemon.error.action", "daemon.approve.action", "daemon.answers.action"})


@dataclass(frozen=True)
class Flag:
    name: str
    dest: str = ""
    required: bool = False
    kind: Any = str
    default: Any = None
    choices: str = ""


# Declarations name canonical options; only the parser boundary resolves surface spellings.
LEAVES = {
    ("run",): (Flag("workspace-root"),),
    ("status",): (),
    ("steer",): (Flag("run", "run_id"), Flag("session", "session_id"), Flag("instruction", required=True)),
    ("approve",): (Flag("approval-id"), Flag("correlation-id"), Flag("session", "session_id"),
                     Flag("decision", required=True, choices="decision"), Flag("answers-json-file")),
    ("cancel",): (Flag("run", "run_id", required=True),),
    ("attach",): (Flag("session", "session_id", required=True), Flag("expected-node", required=True),
                    Flag("expected-epoch", required=True, kind=int)),
    ("dispatch-poll",): (),
    ("orchestrate",): (Flag("task", required=True), Flag("scope", required=True)),
    ("session", "capabilities"): (Flag("refresh", kind=bool),),
    ("session", "start"): (Flag("engine", required=True), Flag("prompt", required=True), Flag("model"),
        Flag("permission-mode", choices="permission_mode"), Flag("auth-mode", choices="auth_mode"),
        Flag("reasoning-effort"), Flag("full-opt-in", kind=bool), Flag("max-turns", kind=int),
        Flag("approval-timeout", kind=float), Flag("workspace-root")),
    ("session", "turn"): (Flag("run", "run_id", required=True), Flag("prompt", required=True)),
    ("session", "close"): (Flag("run", "run_id", required=True),),
    ("session", "list"): (Flag("controller", choices="controller"), Flag("limit", kind=int)),
    ("session", "events"): (Flag("run", "run_id", required=True), Flag("since", kind=int, default=0),
                              Flag("wait", kind=float, default=0.0), Flag("limit", kind=int)),
    ("session", "steer"): (Flag("run", "run_id", required=True), Flag("instruction", required=True)),
    ("session", "interrupt"): (Flag("run", "run_id", required=True),),
    ("session", "kill"): (Flag("run", "run_id", required=True),),
}


def _token_domains():
    domains = {
        "daemon.root": tuple(("family." + name, "") for name in ("scope", "adapt", "verify", "manage", "improve"))
            + (("daemon.root.daemon", ""),)
            + tuple(("daemon.private." + name, "") for name in RESERVED_ROOTS),
        "daemon.command": tuple(("daemon.command." + name, "") for name in COMMANDS),
        "daemon.session": tuple(("daemon.session." + name, "") for name in SESSION_COMMANDS),
    }
    common = (("flag.help", "--"), ("flag.output_json", "--"))
    domains["daemon.flags.root"] = common
    domains["daemon.flags.session"] = common
    for path, flags in LEAVES.items():
        entries = common + tuple(("daemon.flag." + flag.name, "--") for flag in flags)
        if path == ("run",):
            entries += (("daemon.private.exit-after-boot", "--"), ("daemon.private.parent-watch", "--"))
        domains["daemon.flags." + ".".join(path)] = entries
    for domain, names in CHOICES.items():
        domains["daemon.choice." + domain] = tuple(("daemon.choice." + domain + "." + name, "") for name in names)
    return domains


TOKEN_DOMAINS = _token_domains()


def validate_catalogue(pack, *, fail) -> None:
    """Reserve private launch spellings without making private transport identities translatable."""
    reserved = {"daemon.private." + name: name for name in RESERVED_ROOTS}
    reserved.update({"daemon.private." + name: "--" + name for name in ("exit-after-boot", "parent-watch")})
    admitted = dict(pack) | reserved
    for label, entries in TOKEN_DOMAINS.items():
        _domain(admitted, label, entries, fail)


def flag_word(name: str) -> str:
    return word("flag." + name) if name in {"help", "output_json"} else word("daemon.flag." + name)


class HelpRequested(Exception):
    def __init__(self, parser):
        self.parser = parser


class _HelpAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        raise HelpRequested(parser)


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix=word("daemon.usage") + " ")


class _CommandMap(dict):
    """Argparse retains its selected surface while dispatch gets the declared canonical default."""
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


class _Choices:
    def __init__(self, domain):
        self.domain = domain
        self.names = CHOICES[domain]
        self.labels = tuple(word("daemon.choice." + domain + "." + name) for name in self.names)

    def resolve(self, value):
        folded = normalize_token(value)
        for name, label in zip(self.names, self.labels, strict=True):
            if folded in {normalize_token(name), normalize_token(label)}:
                return name
        return value

    def __contains__(self, value):
        return value in self.names

    def __iter__(self):
        return iter(self.labels)


class DaemonParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.update(add_help=False, allow_abbrev=False, formatter_class=_Formatter)
        super().__init__(*args, **kwargs)
        self._positionals.title = word("daemon.arguments")
        self._optionals.title = word("daemon.options")
        self.option_aliases = {}
        self._add_public("help", action=_HelpAction, nargs=0, help=word("daemon.help"))
        self.option_aliases["-h"] = flag_word("help")
        self._add_public("output_json", dest="json", action="store_true", default=argparse.SUPPRESS,
                         help=word("daemon.help.output_json"))

    def _add_public(self, name, **kwargs):
        surface = flag_word(name)
        self.option_aliases[normalize_token("--" + name)] = surface
        self.option_aliases[normalize_token(surface)] = surface
        return self.add_argument(surface, **kwargs)

    def _parse_optional(self, arg_string):
        flag, separator, value = arg_string.partition("=")
        surface = self.option_aliases.get(normalize_token(flag))
        if surface is not None:
            arg_string = surface + separator + value
        return super()._parse_optional(arg_string)

    def error(self, message) -> NoReturn:
        raise KaizenDenied("DENIED_DAEMON_USAGE", {
            "message": word("daemon.error.message"), "diagnostic": message,
            "usage": self.format_usage().strip(),
            "required_action": word("daemon.error.action", command=self.prog, help=flag_word("help")),
        }, exit_code=2)


def _subcommands(parser, dest):
    action = parser.add_subparsers(dest=dest, title=word("daemon.commands"), metavar=word("daemon.command_metavar"))
    choices = _CommandMap()
    action._name_parser_map = choices
    action.choices = choices
    return action, choices


def _command(action, choices, kind, name, dest):
    surface = word("daemon." + kind + "." + name)
    description = word("daemon.help." + kind + "." + name)
    parser = action.add_parser(surface, help=description, description=description)
    choices.bind(name, surface)
    parser.set_defaults(**{dest: name})
    return parser


def _flags(parser, path):
    for flag in LEAVES[path]:
        options = {"dest": flag.dest or flag.name.replace("-", "_"), "required": flag.required,
                   "help": word("daemon.help.flag." + flag.name)}
        if flag.kind is bool:
            options["action"] = "store_true"
        else:
            options.update(type=flag.kind, default=flag.default,
                           metavar=flag_word(flag.name).lstrip("-").replace("-", "_").upper())
        if flag.choices:
            choices = _Choices(flag.choices)
            options.update(type=choices.resolve, choices=choices)
            options.pop("metavar", None)
        parser._add_public(flag.name, **options)


def build_parser() -> DaemonParser:
    parser = DaemonParser(prog="kaizen.py " + word("daemon.root.daemon"), description=word("daemon.description"))
    parser.set_defaults(json=False)
    commands, names = _subcommands(parser, "daemon_command")
    for name in COMMANDS:
        child = _command(commands, names, "command", name, "daemon_command")
        if name == "session":
            sessions, session_names = _subcommands(child, "session_command")
            for session_name in SESSION_COMMANDS:
                session = _command(sessions, session_names, "session", session_name, "session_command")
                _flags(session, ("session", session_name))
        else:
            _flags(child, (name,))
        if name == "run":
            # Boot/orphan-sweep without the loop is an undocumented test seam.
            child.add_argument("--exit-after-boot", action="store_true", help=argparse.SUPPRESS)
            # Extension-owned engines watch stdin EOF and optionally the authenticated owning PID.
            # Bare --parent-watch retains the construction-time parent behavior.
            child.add_argument("--parent-watch", dest="parent_watch", nargs="?", const=True, default=False,
                               metavar="OWNER_PID", help=argparse.SUPPRESS)
    return parser


def selected_help(parser, args):
    if not args.daemon_command:
        return parser
    if args.daemon_command == "session" and not getattr(args, "session_command", None):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                return action.choices["session"]
    return None
