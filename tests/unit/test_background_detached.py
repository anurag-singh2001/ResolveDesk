"""Every queued background task starts without the request's diagnostic parent (S19.1b/c)."""

import ast
import inspect

import pytest

from app.api import routes_approvals, routes_cases


@pytest.mark.parametrize("module", [routes_cases, routes_approvals])
def test_every_background_task_is_detached(module):
    tree = ast.parse(inspect.getsource(module))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_task"
    ]
    assert calls, "expected queued background work in this module"
    for call in calls:
        first = call.args[0]
        assert (
            isinstance(first, ast.Call)
            and isinstance(first.func, ast.Name)
            and first.func.id == "detached"
        ), f"add_task at line {call.lineno} is not wrapped in detached()"
