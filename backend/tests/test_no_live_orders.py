"""Only one small module can send an order, and nothing can change or cancel one.

See ADR 0002. Widen these lists only together with that document.
"""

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


ALLOWED = {
    "broker/moomoo_orders.py": {"/orders"},
    "broker/moomoo_session.py": {"trade:write"},
}


def test_only_one_module_names_an_order_request() -> None:
    for path in SOURCE.rglob("*.py"):
        names = names_and_strings(ast.parse(path.read_text(encoding="utf-8")))
        found = {name for name in names if FORBIDDEN.search(name)}
        assert found == ALLOWED.get(path.relative_to(SOURCE).as_posix(), set()), path


def test_only_one_module_can_send_an_order() -> None:
    users = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if {"post_once", "ORDERS"} & names_and_strings(ast.parse(path.read_text(encoding="utf-8")))
    }
    assert users == {
        "broker/moomoo_cloud.py",  # defines the request
        "broker/moomoo_orders.py",
        "broker/moomoo_session.py",  # defines the permission
    }


def test_broker_code_posts_only_to_sign_in_or_once() -> None:
    """Every other request to moomoo is a GET, which cannot change an account."""
    once = 'f"{HOST}{path}"'
    for path in (SOURCE / "broker").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        posts = re.findall(r"\.(?:post|put|patch|delete|request)\(([^,]*)", text)
        allowed = {'f"{HOST}/oauth2/register"', 'f"{HOST}/oauth2/token"'}
        if path.name == "moomoo_cloud.py":
            allowed = {once}
            assert posts == [once]
            inside = re.findall(r"self\._post\(([^,]*)", text)
            assert inside == ['"/api/v1.0/quote/snapshot"', "path"]  # prices, and `post_once`
        assert set(posts) <= allowed, path
