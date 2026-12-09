from pathlib import Path

import speedcam
from speedcam.__main__ import main, start_cars
from speedcam.store import COLUMNS


def test_main_refuses_a_log_with_unknown_columns(tmp_path, capsys):
	data = tmp_path / "data"
	data.mkdir()
	(data / "detections.csv").write_text(",".join(COLUMNS + ["note"]) + "\n", encoding="utf-8")
	args = ["--data", str(data), "--config", str(tmp_path / "config.json"), "--secrets", str(tmp_path / "secrets.json")]
	assert main(args) == 1
	assert "columns this version doesn't know" in capsys.readouterr().err


def test_the_service_uses_one_blas_thread():
	src = (Path(speedcam.__file__).parent / "__main__.py").read_text()
	first_local_import = src.index("\nfrom .")
	assert -1 < src.find('setdefault("OPENBLAS_NUM_THREADS", "1")') < first_local_import
	assert -1 < src.find('setdefault("OMP_NUM_THREADS", "1")') < first_local_import


def test_a_repeat_cars_problem_never_stops_the_camera(tmp_path, capsys):
	def broken(rt, data_dir):
		raise OSError("disk gone")
	assert start_cars(object(), tmp_path, factory=broken) is None
	assert "Repeat cars are off (disk gone)." in capsys.readouterr().err


def test_repeat_cars_that_cant_read_their_file_still_say_why(tmp_path, capsys):
	from speedcam.config import Config
	from speedcam.runtime import Runtime
	from speedcam.store import DetectionStore
	(tmp_path / "data" / "cars").mkdir(parents=True)
	(tmp_path / "data" / "cars" / "cars.json").write_text("{oops")
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	cars = start_cars(rt, tmp_path / "data")
	assert cars is not None and not cars.available and "can't be read" in capsys.readouterr().err
	cars.stop()
