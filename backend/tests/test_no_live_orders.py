"""The source has no way to change anything at a broker."""

import ast
import re
from pathlib import Path

import hedgefund

SOURCE = Path(hedgefund.__file__).parent
FORBIDDEN = re.compile(r"(place|modify|cancel|change)\w*order|unlock|/orders|trade:write", re.I)


def names_and_strings(tree: ast.AST) -> set[str]:
    """Identifiers and string values, without docstrings."""
    nodes = list(ast.walk(tree))
    docstrings = {id(node.value) for node in nodes if isinstance(node, ast.Expr)}
    found: set[str] = set()
    for node in nodes:
        if id(node) in docstrings:
            continue
        match node:
            case ast.Attribute(attr=name) | ast.Name(id=name) | ast.FunctionDef(name=name):
                found.add(name)
            case ast.alias(name=name) | ast.keyword(arg=str(name)):
                found.add(name)
            case ast.Constant(value=str(text)):
                found.add(text)
    return found


def test_scan_catches_every_way_to_name_a_call() -> None:
    examples = (
        "c.place_order()",
        "getattr(c, 'unlock_trade')",
        "from m import modify_order",
        "post(f'/accounts/{a}/orders')",
        "scope = 'trade:write'",
    )
    for code in examples:
        assert any(FORBIDDEN.search(name) for name in names_and_strings(ast.parse(code))), code


def test_source_has_no_order_or_unlock_calls() -> None:
    for path in SOURCE.rglob("*.py"):
        names = names_and_strings(ast.parse(path.read_text(encoding="utf-8")))
        assert not {name for name in names if FORBIDDEN.search(name)}, path


def test_broker_code_posts_only_to_sign_in() -> None:
    """Every other request to moomoo is a GET, which cannot change an account."""
    for path in (SOURCE / "broker").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        posts = re.findall(r"\.(?:post|put|patch|delete|request)\(([^,]*)", text)
        assert set(posts) <= {'f"{HOST}/oauth2/register"', 'f"{HOST}/oauth2/token"'}, path
