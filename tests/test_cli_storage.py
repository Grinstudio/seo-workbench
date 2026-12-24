import pytest

from seo_workbench.cli import main
from seo_workbench.errors import WorkbenchError
from seo_workbench.storage import snapshot_dir


def test_snapshot_dir_picks_newest_folder_with_the_file(tmp_path, caplog):
    for date in ("2026-12-15", "2026-12-22"):
        (tmp_path / "s" / date).mkdir(parents=True)
    (tmp_path / "s" / "2026-12-15" / "gsc_meta.json").write_text("{}")
    assert snapshot_dir(tmp_path, "s").name == "2026-12-22"
    assert snapshot_dir(tmp_path, "s", need="gsc_meta.json").name == "2026-12-15"
    assert "2026-12-22" in caplog.text


def test_snapshot_dir_errors(tmp_path):
    with pytest.raises(WorkbenchError):
        snapshot_dir(tmp_path, "s")
    (tmp_path / "s" / "2026-12-22").mkdir(parents=True)
    with pytest.raises(WorkbenchError):
        snapshot_dir(tmp_path, "s", date="2026-12-21")
    with pytest.raises(WorkbenchError):
        snapshot_dir(tmp_path, "s", need="gsc_meta.json")


def test_cli_reports_errors_with_exit_code_2(sample_root, capsys):
    args = ["--sites", str(sample_root / "sites.json"), "--data-dir", str(sample_root / "data")]
    assert main([*args, "wins", "no-such-site"]) == 2
    assert "unknown site" in capsys.readouterr().err
    assert main([*args, "sum", "example", "(unclosed"]) == 2


def test_gsc_command_without_key_fails_closed(sample_root, monkeypatch, capsys):
    monkeypatch.delenv("SEO_GSC_KEY", raising=False)
    args = ["--sites", str(sample_root / "sites.json"), "--data-dir", str(sample_root / "data")]
    assert main([*args, "gsc-sites"]) == 2
    assert "SEO_GSC_KEY" in capsys.readouterr().err
