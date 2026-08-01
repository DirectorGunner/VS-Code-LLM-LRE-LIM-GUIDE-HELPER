"""The one child-environment builder (CLAUDE F-23, CODEX A-04).

Before this module four independent secret filters decided what a Kaizen child could inherit, and
they disagreed: ``children.STRIP_ENV`` removed three exact names, ``claude_sdk_support`` classified
by suffix and substring over an allowlist, ``vendor_env_scrub`` removed five exact names, and
``comfy_mcp`` carried a fourth private copy of the suffix logic. A credential class denied on one
lane therefore crossed on another. One classifier now decides for every lane.

Policy is applied in a fixed order, and the order is the point:

1. **Classify.** ``is_secret_env_key`` denies by credential CLASS, case-insensitively, so an unknown
   provider's variable is denied on the same evidence as a known one. ``has_embedded_credential``
   denies by VALUE, catching the proxy URL whose name is innocuous and whose authority carries
   ``user:pass@``.
2. **Source the ambient set.** ``ambient_allow=None`` keeps the parent environment minus every
   classified entry; passing an allowlist keeps only those names (the strict Claude SDK lane).
3. **Apply controlled overrides.** Caller-supplied values, still subject to the classifier, so an
   override can never reinject what step 1 denied.
4. **Force Kaizen invariants.** Values Kaizen owns outright and that always win.
5. **Inject the selected provider's credential**, and only then. ``credential`` is the single
   sanctioned way a secret-classed name enters a child environment, which makes every real credential
   crossing greppable by one name.

PATH is passed through and never mutated here; no function in this module writes to ``os.environ``.
"""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Mapping

# The vendor credentials and credential-file locators a vendor hook/helper child must never inherit.
# ``vendor_env_scrub`` and ``codex_hook_shim`` both read this exact tuple instead of re-declaring it.
VENDOR_CREDENTIAL_ENV = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "KAIZEN_CODEX_API_KEY_FILE",
    "KAIZEN_CLAUDE_API_KEY_FILE",
)

# Named credentials. The classifier below catches every one of these by class as well; they are
# listed so the policy is legible and so a rename upstream cannot silently narrow the deny set.
_CREDENTIAL_ENV_EXACT = frozenset({
    *VENDOR_CREDENTIAL_ENV,
    "CLAUDE_CODE_OAUTH_TOKEN", "CODEX_API_KEY", "GOOGLE_API_KEY",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
    "KAIZEN_EMBED_API_KEY", "KAIZEN_LLM_API_KEY", "KAIZEN_OPENAI_COMPAT_API_KEY",
})

# Telemetry exporters and code-injection vectors are explicit POLICY entries, not credentials: they
# carry no secret by name, but they redirect a child's traffic or load attacker code into it.
_POLICY_ENV_EXACT = frozenset({
    "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_HEADERS", "OTEL_EXPORTER_OTLP_PROTOCOL",
    "SENTRY_DSN", "NODE_OPTIONS", "NODE_PATH", "CLAUDE_CODE_MAX_RETRIES",
})

SECRET_ENV_EXACT = frozenset(_CREDENTIAL_ENV_EXACT | _POLICY_ENV_EXACT)
SECRET_ENV_PREFIXES = ("OTEL_",)

# Whole words, matched between separators. ``AUTHORIZATION`` is the denied word and bare ``AUTH`` is
# not: denying ``AUTH`` would take ``SSH_AUTH_SOCK`` and the ``KAIZEN_FAKE_CLAUDE_AUTH_SOURCE`` worker
# seam with it, and neither is a credential. Word matching also keeps ``TOKENIZER`` out of ``TOKEN``.
SECRET_ENV_WORDS = frozenset({
    "KEY", "KEYS", "TOKEN", "TOKENS", "SECRET", "SECRETS", "PASSWORD", "PASSPHRASE",
    "CREDENTIAL", "CREDENTIALS", "AUTHORIZATION", "OAUTH", "BEARER", "APIKEY",
})

# Separator-free spellings of the same classes. Every fragment is long enough to have no innocuous
# collision, which is why ``KEY`` and ``TOKEN`` appear only as words and never as fragments.
SECRET_ENV_FRAGMENTS = (
    "SECRET", "PASSWORD", "PASSPHRASE", "CREDENTIAL", "APIKEY", "AUTHTOKEN",
    "ACCESSTOKEN", "SESSIONTOKEN", "BEARERTOKEN", "OAUTH", "PRIVATEKEY",
)

_WORD_SPLIT = re.compile(r"[^A-Z0-9]+")
_URL_USERINFO = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://[^/\s@]+@")


def is_secret_env_key(name: str) -> bool:
    """Return whether an environment NAME belongs to a credential or telemetry class."""
    upper = str(name).upper()
    if upper in SECRET_ENV_EXACT or upper.startswith(SECRET_ENV_PREFIXES):
        return True
    if any(fragment in upper for fragment in SECRET_ENV_FRAGMENTS):
        return True
    return not SECRET_ENV_WORDS.isdisjoint(_WORD_SPLIT.split(upper))


def has_embedded_credential(value: str) -> bool:
    """Return whether a VALUE is a URL whose authority carries userinfo (``scheme://user:pass@host``).

    This is the proxy case: ``HTTPS_PROXY`` is an innocuous name holding a live credential."""
    return bool(_URL_USERINFO.match(str(value).strip()))


def blocked_env_entry(name: str, value: str) -> bool:
    """Return whether an entry is denied by its name or by its value."""
    return is_secret_env_key(name) or has_embedded_credential(value)


def build_child_env(
    *,
    base: Mapping[str, str] | None = None,
    ambient_allow: Collection[str] | None = None,
    overrides: Mapping[str, str] | None = None,
    override_allow: Collection[str] | None = None,
    override_prefixes: tuple[str, ...] = (),
    force: Mapping[str, str] | None = None,
    credential: tuple[str, str] | None = None,
) -> dict[str, str]:
    """Build one child environment. Pure: never reads or writes ``os.environ`` outside ``base``.

    ``base`` defaults to the current process environment. ``ambient_allow`` selects the mode: ``None``
    keeps everything the classifier permits and preserves each name's case; a collection keeps only
    those names and canonicalizes to upper case, because an allowlist is exact and Windows is not
    case-sensitive. ``override_allow`` and ``override_prefixes`` bound which overrides may apply;
    ``None`` means any override the classifier permits. ``credential`` is the one sanctioned
    secret-classed injection and is applied last.
    """
    source = os.environ if base is None else base
    folded = ambient_allow is not None

    def canonical(key: str) -> str:
        return str(key).upper() if folded else str(key)

    if ambient_allow is None:
        env = {
            str(key): str(value)
            for key, value in source.items()
            if not blocked_env_entry(key, value)
        }
    else:
        available = {str(key).upper(): str(value) for key, value in source.items()}
        env = {
            key: available[key]
            for key in (str(name).upper() for name in ambient_allow)
            if key in available and not blocked_env_entry(key, available[key])
        }
    allowed_overrides = None if override_allow is None else {str(key).upper() for key in override_allow}
    for key, value in (overrides or {}).items():
        name = canonical(key)
        permitted = allowed_overrides is None or (
            str(key).upper() in allowed_overrides or str(key).upper().startswith(override_prefixes)
        )
        if permitted and not blocked_env_entry(name, value):
            env[name] = str(value)
    for key, value in (force or {}).items():
        env[canonical(key)] = str(value)
    if credential is not None:
        name, value = credential
        env[canonical(name)] = str(value)
    return env


__all__ = (
    "VENDOR_CREDENTIAL_ENV", "SECRET_ENV_EXACT", "SECRET_ENV_PREFIXES", "SECRET_ENV_WORDS",
    "SECRET_ENV_FRAGMENTS", "is_secret_env_key", "has_embedded_credential", "blocked_env_entry",
    "build_child_env",
)
