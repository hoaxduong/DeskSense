from __future__ import annotations

import random

from desksense.sim.model import LAMP_LUX, Room


def run(room: Room, minutes: float, *, people: int = 1, hour: float = 10.0) -> None:
    for _ in range(int(minutes * 6)):  # 10 s steps
        room.step(10.0, people=people, local_hour=hour)


def test_co2_rises_with_a_person_and_falls_with_the_window_open() -> None:
    room = Room()
    start = room.co2_ppm
    run(room, 60)
    assert room.co2_ppm > start + 300  # an hour of work in a closed 30 m³ room

    peak = room.co2_ppm
    room.set_actuators(window=True)
    run(room, 15)
    assert room.co2_ppm < peak - 300


def test_purifier_cleans_smoke_faster_than_leaks() -> None:
    idle, cleaning = Room(), Room()
    for room in (idle, cleaning):
        room.apply_scenario("smoky")
    cleaning.set_actuators(purifier=True)
    run(idle, 20)
    run(cleaning, 20)
    assert cleaning.pm25_ugm3 < 35 < idle.pm25_ugm3


def test_dark_scenario_and_lamp() -> None:
    room = Room()
    room.apply_scenario("dark")
    assert room.lux(12.0) < 300
    room.set_actuators(lamp=True)
    assert room.lux(12.0) >= LAMP_LUX
    assert Room().lux(22.0) == 0  # night, lamp off


def test_reset_and_validation() -> None:
    room = Room()
    room.apply_scenario("stuffy")
    room.set_actuators(window=True, purifier="yes", bogus=True)  # non-bool / unknown ignored
    assert room.actuators == {"window": True, "purifier": False, "lamp": False, "ac": False}
    assert room.apply_scenario("nope") is False
    assert room.apply_scenario("reset") is True
    assert room.co2_ppm == Room().co2_ppm
    assert room.actuators["window"] is False


def test_reading_looks_like_a_sensor() -> None:
    reading = Room().reading(10.0, random.Random(1))
    assert set(reading) == {"co2_ppm", "pm25_ugm3", "lux", "temp_c", "rh"}
    assert reading["co2_ppm"] >= 400
