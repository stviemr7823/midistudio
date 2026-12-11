"""Explicit equipment requirements for frozen melodic qualification tests."""
import os
from pathlib import Path

import pytest

# Only the external-reference methods are marked; synthetic tests remain ordinary.
REFERENCE_TESTS = {
    "test_melodic_source_ml071d1.py::SourceTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_codec_ml072a.py::CodecTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_compact_ml072b5a.py::CompactTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_compact_service_ml072b5b.py::CompactServiceTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_inquiry_ml074b.py::InquiryTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_links_ml082b2.py::LinkTests::test_frozen_links": ("ML07_FIXTURES",),
    "test_melodic_pipeline_ml071d4.py::PipelineTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_projection_ml081b.py::ProjectionTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_protocol_ml074c.py::MelodicProtocolTests::test_frozen_minor_third": ("ML07_FIXTURES",),
    "test_melodic_service_ml072b2.py::ServiceTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_stages_ml071d2.py::StageTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_summary_ml073b.py::SummaryTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_texture_ml071d3.py::TextureTests::test_frozen": ("ML07_FIXTURES",),
    "test_melodic_briefing_ml073d.py::MelodicBriefingTests::test_reference_projections_and_provider": ("ML07_SUMMARIES",),
    "test_melodic_report_ml073c.py::MelodicReportTests::test_reference_rendering": ("ML073_REPORT_SUMMARIES",),
}

def pytest_addoption(parser):
    parser.addoption("--require-research-fixtures", action="store_true",
                     help="Require all selected frozen melodic research equipment.")

def pytest_configure(config):
    config.addinivalue_line("markers", "research_qualification: frozen external musical reference tests")

def reference_key(item):
    return item.nodeid.removeprefix("tests/")

def pytest_collection_modifyitems(config, items):
    for item in items:
        if reference_key(item) in REFERENCE_TESTS:
            item.add_marker(pytest.mark.research_qualification)

def pytest_collection_finish(session):
    if session.config.getoption("--require-research-fixtures"):
        selected = {reference_key(item) for item in session.items}
        missing = set(REFERENCE_TESTS) - selected
        if missing:
            raise pytest.UsageError("Strict qualification requires all reference tests: " + ", ".join(sorted(missing)))

@pytest.fixture(autouse=True)
def research_equipment(request):
    requirements = REFERENCE_TESTS.get(reference_key(request.node))
    if requirements is None:
        return
    missing = [key for key in requirements if not os.environ.get(key)]
    if missing:
        message = "Missing research equipment: " + ", ".join(missing)
        if request.config.getoption("--require-research-fixtures"):
            pytest.fail(message, pytrace=False)
        pytest.skip(message)
    # Supplied but invalid equipment must fail rather than silently skip.
    for key in requirements:
        root = Path(os.environ[key])
        if not root.is_dir():
            pytest.fail(f"Invalid research directory: {key}", pytrace=False)
        if key == "ML07_FIXTURES":
            for name in ("symphony", "sonata", "bach", "quartet"):
                if not list((root / name).glob("*.mid")):
                    pytest.fail(f"Missing MIDI reference: {key}/{name}", pytrace=False)
        elif not list(root.glob("*.json")):
            pytest.fail(f"No JSON reference files: {key}", pytrace=False)
    # Temporary diagnostic outputs by default; explicit destinations remain supported.
    monkeypatch = request.getfixturevalue("monkeypatch")
    tmp_path = request.getfixturevalue("tmp_path")
    for key in ("ML07_OUTPUT", "ML073_SUMMARY_OUTPUT"):
        if not os.environ.get(key):
            path = tmp_path / key
            path.mkdir()
            monkeypatch.setenv(key, str(path))
    if not os.environ.get("ML08_METRICS"):
        monkeypatch.setenv("ML08_METRICS", str(tmp_path / "projection-metrics.json"))
