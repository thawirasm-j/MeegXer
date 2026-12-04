"""Keep the tests (and the daemons they start) away from the user's own MeegXer
settings and remembered state: every run gets an empty config folder.

Also the validation report's fixture (``docs/VALIDATION.md``): a test that
compares a built-in with its reference asks for ``validation`` and compares
through it; ``pytest -m validation`` runs only those tests, and with
``MEEGXER_VALIDATION_OUT`` set each comparison (and each such test skipped
here, with its reason) is written there for ``tools/validation_report.py``.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator

import pytest

from meegxer.core.validation import Recorder, record_skip

os.environ["MEEGXER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="meegxer-test-config-")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "validation: compares a built-in with its reference (report)"
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "validation" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.validation)


@pytest.fixture
def validation(request: pytest.FixtureRequest) -> Recorder:
    """Compare with a reference: asserted, and recorded for the report."""
    return Recorder(request.node.nodeid)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if report.skipped and item.get_closest_marker("validation") is not None:
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else ""
        record_skip(item.nodeid, str(reason).removeprefix("Skipped: "))
    return report
