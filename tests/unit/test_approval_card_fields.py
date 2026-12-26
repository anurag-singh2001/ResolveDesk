"""GET /approvals carries the approval card's read-only facts (S22 demo approval card).

No DB here: the response model and the published contract. The DB-backed values are checked
in tests/integration/test_approvals_filter.py::test_card_fields_come_from_the_order_and_settings.
"""

from pathlib import Path

import yaml

from app.api.routes_approvals import PendingOut
from app.main import create_app


def test_pending_out_has_optional_source_and_validity():
    fields = PendingOut.model_fields
    for name in ("order_source", "approval_valid_minutes"):
        assert name in fields
        assert fields[name].default is None  # read-only extras: older clients ignore them


def test_openapi_lists_the_new_fields_on_the_pending_schema():
    schema = create_app().openapi()["components"]["schemas"]["PendingOut"]["properties"]
    assert "order_source" in schema
    assert "approval_valid_minutes" in schema


def test_every_vertical_pack_defines_the_validity_as_a_limit():
    # The route reads the key approvals.decide() uses to stamp expires_at; a lower level may
    # only shorten it (limit kind), so the screen never promises more than the stamp gives.
    packs = sorted((Path(__file__).resolve().parents[2] / "verticals").glob("*.yaml"))
    assert packs
    for pack in packs:
        setting = yaml.safe_load(pack.read_text(encoding="utf-8"))["settings"][
            "approval_expiry_minutes"
        ]
        assert setting["kind"] == "limit"
        assert isinstance(setting["default"], int) and setting["default"] > 0
