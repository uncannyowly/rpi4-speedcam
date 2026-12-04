from speedcam.__main__ import main
from speedcam.store import COLUMNS


def test_main_refuses_a_log_with_unknown_columns(tmp_path, capsys):
	data = tmp_path / "data"
	data.mkdir()
	(data / "detections.csv").write_text(",".join(COLUMNS + ["note"]) + "\n", encoding="utf-8")
	args = ["--data", str(data), "--config", str(tmp_path / "config.json"), "--secrets", str(tmp_path / "secrets.json")]
	assert main(args) == 1
	assert "columns this version doesn't know" in capsys.readouterr().err
