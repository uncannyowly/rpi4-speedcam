import pytest

from speedcam.carbook import CarBook, CarBookError, CarConflict


def test_first_tick_makes_a_named_car_with_the_searched_pass(tmp_path):
	b = CarBook(tmp_path / "cars" / "cars.json")
	car = b.tick("snaps/d/b.jpg", name="  blue   FJ ", query="snaps/d/a.jpg")
	assert car.name == "blue FJ" and car.passes == ("snaps/d/a.jpg", "snaps/d/b.jpg")
	assert CarBook(tmp_path / "cars" / "cars.json").car_of("snaps/d/a.jpg").id == car.id


def test_a_pass_belongs_to_one_car(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	b.tick("a", name="blue FJ")
	truck = b.tick("b", name="red truck")
	with pytest.raises(CarConflict):
		b.tick("a", car_id=truck.id)
	b.untick("a")
	assert b.tick("a", car_id=truck.id).passes == ("b", "a")


def test_untick_only_removes_the_label(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="blue FJ")
	assert b.untick("a").id == fj.id and b.cars() == [] and b.get(fj.id).name == "blue FJ"


def test_flag_answers_are_kept(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="blue FJ")
	b.dismiss("x", fj.id)
	fj = b.tick("x", car_id=fj.id, via_flag=True)
	assert fj.flag_yes == ("x",) and fj.dismissed == ()
	with pytest.raises(CarBookError):
		b.dismiss("a", fj.id)


def test_names_are_trimmed_and_capped(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	for bad in ("", "   ", "x" * 41, "y" * 200):
		with pytest.raises(CarBookError):
			b.tick("a", name=bad)
	assert b.tick("a", name="<b>FJ</b>").name == "<b>FJ</b>"  # kept as text; the page shows it with textContent


def test_a_damaged_file_is_never_overwritten(tmp_path):
	p = tmp_path / "cars.json"
	p.write_text("{oops")
	with pytest.raises(CarBookError):
		CarBook(p)
	assert p.read_text() == "{oops"


def test_names_are_unique_ignoring_case(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="Blue FJ")
	assert b.tick("b", name="blue fj").id == fj.id  # typing a known name adds to that car
	truck = b.tick("c", name="red truck")
	with pytest.raises(CarConflict):
		b.rename(truck.id, "BLUE FJ")


def test_version_counts_changes(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	b.tick("a", name="FJ")
	b.rename(b.car_of("a").id, "blue FJ")
	assert b.version == 2


def test_flag_answers_are_logged_in_order(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="blue FJ")
	truck = b.tick("b", name="red truck")
	b.tick("c", car_id=fj.id, via_flag=True)
	b.dismiss("d", truck.id)
	b.tick("e", car_id=truck.id)  # a plain tick isn't a flag answer
	assert CarBook(tmp_path / "cars.json").flag_log() == [True, False]
