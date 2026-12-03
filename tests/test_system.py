from speedcam import system


def test_parse_throttled_now_and_since_boot():
	t = system.parse_throttled("throttled=0x50005")
	assert t["now"] == ["under-voltage", "throttled"]
	assert t["since_boot"] == ["under-voltage", "throttled"]
	assert t["raw"] == "0x50005"


def test_parse_throttled_clean():
	assert system.parse_throttled("throttled=0x0") == {"raw": "0x0", "now": [], "since_boot": []}


def test_parse_value():
	assert system.parse_value("volt=0.8500V") == 0.85
	assert system.parse_value("frequency(48)=600117184") == 600117184
	assert system.parse_value("garbage") is None


def test_read_wifi(tmp_path):
	p = tmp_path / "wireless"
	p.write_text(
		"Inter-| sta-|   Quality        |   Discarded packets\n"
		" face | tus | link level noise |  nwid  crypt   frag\n"
		" wlan0: 0000   53.  -57.  -256        0      0      0   4737      0        0\n"
	)
	assert system.read_wifi(p) == {"iface": "wlan0", "quality": 53, "signal_dbm": -57}


def fake_vcgencmd(throttled):
	answers = {
		"get_throttled": f"throttled={throttled}",
		"measure_volts": "volt=0.8500V",
		"measure_clock": "frequency(48)=600117184",
	}
	return lambda *args: answers.get(args[0], "")


def write_temp(tmp_path, millic):
	p = tmp_path / "temp"
	p.write_text(f"{millic}\n")
	return p


def test_health_problem_when_under_voltage_now(tmp_path):
	h = system.health(vcgencmd=fake_vcgencmd("0x50005"), temp_path=write_temp(tmp_path, 74984))
	assert h["status"] == "problem"
	assert h["temp_c"] == 75.0
	assert h["arm_mhz"] == 600
	assert h["core_volts"] == 0.85
	assert h["power"] == "under-voltage now"


def test_health_warning_when_only_since_boot(tmp_path):
	h = system.health(vcgencmd=fake_vcgencmd("0x50000"), temp_path=write_temp(tmp_path, 55000))
	assert h["status"] == "warning"
	assert h["power"] == "under-voltage since boot"


def test_health_ok(tmp_path):
	h = system.health(vcgencmd=fake_vcgencmd("0x0"), temp_path=write_temp(tmp_path, 52000))
	assert h["status"] == "ok"
	assert h["power"] == "ok"


def test_health_hot_is_a_problem(tmp_path):
	assert system.health(vcgencmd=fake_vcgencmd("0x0"), temp_path=write_temp(tmp_path, 81000))["status"] == "problem"


def test_read_timezone(tmp_path):
	p = tmp_path / "timezone"
	p.write_text("America/Chicago\n")
	assert system.read_timezone(p, tmp_path / "no-localtime") == "America/Chicago"


def test_health_reports_timezone(tmp_path):
	tz = tmp_path / "timezone"
	tz.write_text("Etc/UTC\n")
	h = system.health(vcgencmd=fake_vcgencmd("0x0"), temp_path=write_temp(tmp_path, 50000), tz_path=tz,
		localtime_path=tmp_path / "no-localtime")
	assert h["timezone"] == "Etc/UTC"


def test_read_timezone_prefers_localtime_link(tmp_path):
	# timedatectl set-timezone moves the /etc/localtime link but leaves /etc/timezone stale
	zone = tmp_path / "usr/share/zoneinfo/America/Chicago"
	zone.parent.mkdir(parents=True)
	zone.write_bytes(b"TZif")
	link = tmp_path / "localtime"
	link.symlink_to(zone)
	stale = tmp_path / "timezone"
	stale.write_text("Europe/London\n")
	assert system.read_timezone(stale, link) == "America/Chicago"
