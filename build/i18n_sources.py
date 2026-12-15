#!/usr/bin/env python3
"""
The messages to translate and where they come from: the templates, the data and the build scripts.

    python3 build/i18n_sources.py missing en                    # every message the catalog lacks
    python3 build/i18n_sources.py missing en data python        # only the data and the scripts
    python3 build/i18n_sources.py missing en rules_kids         # only one template

`missing` prints one catalog key per line and exits with 1 when any is missing.
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterable
from pathlib import Path

BUILD = Path(__file__).resolve().parent
sys.path.insert(0, str(BUILD))
from build import load_data, template_environment  # noqa: E402
from i18n import LANGUAGES, SOURCE_LANGUAGE, load_translator, normalize, translate_data  # noqa: E402

DATA_SOURCE, PYTHON_SOURCE = "data", "python"
TEMPLATE_SUFFIX = ".html.j2"


def all_messages(data: dict) -> set[str]:
    return template_messages() | python_messages() | data_messages(data)


def template_messages() -> set[str]:
    return set().union(*(messages_in_template(name) for name in template_names()))


def template_names() -> list[str]:
    return template_environment().list_templates(filter_func=lambda name: name.endswith(TEMPLATE_SUFFIX))


def messages_in_template(name: str) -> set[str]:
    """The constant messages of `_()` and `{% trans %}` in one template.

    `_()` of a variable has no constant to extract: such text has to come from the data.
    """
    environment = template_environment()
    source, _, _ = environment.loader.get_source(environment, name)
    messages = (constant_message(arguments) for _, _, arguments in environment.extract_translations(source))
    return {normalize(message) for message in messages if message is not None}


def constant_message(arguments: str | tuple | None) -> str | None:
    """The message of one extracted call: a call with variables comes as (message, None, …)."""
    message = arguments[0] if isinstance(arguments, tuple) else arguments
    return message if isinstance(message, str) else None


def python_messages() -> set[str]:
    """The constants passed to `translate("…")` in the build scripts."""
    messages: set[str] = set()
    for script in sorted(BUILD.glob("*.py")):
        tree = ast.parse(script.read_text(encoding="utf-8"))
        messages |= {normalize(node.args[0].value) for node in ast.walk(tree) if is_translate_call(node)}
    return messages


def is_translate_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not node.args:
        return False
    function = node.func
    name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", "")
    message = node.args[0]
    return name == "translate" and isinstance(message, ast.Constant) and isinstance(message.value, str)


def data_messages(data: dict) -> set[str]:
    """The text of the printed data fields: whatever `translate_data` asks to translate."""
    messages: set[str] = set()

    def collect(message: str) -> str:
        messages.add(normalize(message))
        return message

    translate_data(data, collect)
    return messages


def messages_of(sources: Iterable[str], data: dict) -> set[str]:
    """The messages of the named sources: template names (with or without the suffix), data, python."""
    messages: set[str] = set()
    for source in sources:
        if source == DATA_SOURCE:
            messages |= data_messages(data)
        elif source == PYTHON_SOURCE:
            messages |= python_messages()
        else:
            messages |= messages_in_template(source if source.endswith(TEMPLATE_SUFFIX) else source + TEMPLATE_SUFFIX)
    return messages


def main() -> int:
    ap = argparse.ArgumentParser(description="Lists the messages a catalog still lacks")
    commands = ap.add_subparsers(dest="command", required=True)
    missing = commands.add_parser("missing", help="print the messages without a catalog entry")
    missing.add_argument("language", choices=[language for language in LANGUAGES if language != SOURCE_LANGUAGE])
    missing.add_argument("sources", nargs="*",
                         help=f"template names, '{DATA_SOURCE}' or '{PYTHON_SOURCE}' (all by default)")
    args = ap.parse_args()

    known = {DATA_SOURCE, PYTHON_SOURCE, *template_names(), *(n.removesuffix(TEMPLATE_SUFFIX) for n in template_names())}
    unknown = [source for source in args.sources if source not in known]
    if unknown:
        ap.error(f"unknown source: {', '.join(unknown)}")

    data = load_data()
    messages = messages_of(args.sources, data) if args.sources else all_messages(data)
    absent = sorted(messages - set(load_translator(args.language).catalog))
    for message in absent:
        print(message)
    return 1 if absent else 0


if __name__ == "__main__":
    raise SystemExit(main())
