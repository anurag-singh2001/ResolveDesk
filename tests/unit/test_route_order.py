"""An earlier route with a wildcard must not answer for a later, more exact one."""

import re
from uuid import uuid4

from fastapi.routing import APIRoute
from starlette.routing import Match

from app.main import create_app


def _api_routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif original := getattr(route, "original_router", None):
            yield from _api_routes(original.routes)


def test_every_route_answers_its_own_address():
    routes = list(_api_routes(create_app().routes))
    assert len(routes) > 50  # the walk above really found the API
    hidden = []
    for route in routes:
        path = re.sub(r"\{[^}]+\}", str(uuid4()), route.path)
        for method in route.methods:
            scope = {"type": "http", "path": path, "method": method, "headers": []}
            first = next(r for r in routes if r.matches(dict(scope))[0] is Match.FULL)
            if first is not route:
                hidden.append(f"{method} {route.path} is answered by {first.path}")
    assert hidden == []
