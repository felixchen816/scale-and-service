from factory_twin.factory_page import factory_page


def test_factory_page_matches_factory_example_and_leaves_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    factory_page.cache_clear()
    html = factory_page()
    assert html is factory_page()
    assert html.count('href="/"') == 1
    assert "Back to shipping planner</a>" in html
    assert "Best Scenario (matched): baseline" in html
    assert "lower demand" in html and "Experiment only" in html
    assert "Nominal bottleneck press → inspector" in html
    assert "Total WIP trend" in html and "press queue trend" in html
    assert not list(tmp_path.iterdir())


def test_factory_page_uses_packaged_fixture_when_available(tmp_path, monkeypatch):
    monkeypatch.setattr("factory_twin.factory_page.__file__", str(tmp_path / "factory_page.py"))
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "factory.json").write_text(
        '[{"name":"Cut & form","machines":[{"name":"Mill","process_time":1}]}]'
    )
    factory_page.cache_clear()
    try:
        assert "Best Scenario (matched): Cut &amp; form" in factory_page()
    finally:
        factory_page.cache_clear()
