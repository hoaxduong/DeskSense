"""A small, physically plausible model of one room, used by the virtual sensor.

Mass balance per gas/particle in a well-mixed room of `volume_m3`:

    dC/dt = sources/volume + ach * (outdoor - C) - clean * C

with air changes per hour (ach) from leaks or an open window, and the purifier's clean-air
delivery rate (CADR) as `clean`. Light is daylight through the window (by local hour) plus
the desk lamp. Values are the same kind of numbers a real SCD41/PMS5003/BH1750 node sends.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field

OUTDOOR_CO2_PPM = 420.0
CO2_PER_PERSON_LPS = 0.005  # seated office work, litres of CO2 per second
LEAK_ACH = 0.5  # closed room
WINDOW_ACH = 6.0  # window open
PURIFIER_CADR_M3H = 250.0
LAMP_LUX = 450.0
DAYLIGHT_PEAK_LUX = 650.0  # at the desk, overcast-ish noon, window closed

ACTUATORS = ("window", "purifier", "lamp", "ac")
SCENARIOS = ("reset", "stuffy", "smoky", "dark", "hot")
AC_SETPOINT_C = 25.0


@dataclass
class Room:
    volume_m3: float = 30.0
    co2_ppm: float = 650.0
    pm25_ugm3: float = 8.0
    temp_c: float = 27.0
    outdoor_temp_c: float = 29.0
    rh: float = 60.0
    outdoor_pm25_ugm3: float = 10.0
    daylight: float = 1.0  # 0..1, cloudy/blinds scenario
    actuators: dict[str, bool] = field(default_factory=lambda: dict.fromkeys(ACTUATORS, False))
    scenario: str = "reset"

    def set_actuators(self, **values: object) -> bool:
        """Apply `window=True` etc.; unknown names and non-bool values are ignored."""
        changed = False
        for name, value in values.items():
            if name in ACTUATORS and isinstance(value, bool) and self.actuators[name] != value:
                self.actuators[name] = value
                changed = True
        return changed

    def apply_scenario(self, name: str) -> bool:
        """Jump to a demo situation. Returns False for an unknown name."""
        if name not in SCENARIOS:
            return False
        if name == "reset":
            fresh = Room(volume_m3=self.volume_m3)
            self.__dict__.update({k: v for k, v in fresh.__dict__.items() if k != "volume_m3"})
        elif name == "stuffy":  # long meeting with the window shut
            self.co2_ppm = max(self.co2_ppm, 1350.0)
            self.actuators["window"] = False
        elif name == "smoky":  # outdoor smog / burning nearby
            self.outdoor_pm25_ugm3 = 75.0
            self.pm25_ugm3 = max(self.pm25_ugm3, 60.0)
            self.actuators["purifier"] = False
        elif name == "dark":  # heavy clouds / blinds down
            self.daylight = 0.15
            self.actuators["lamp"] = False
        elif name == "hot":  # heatwave afternoon
            self.outdoor_temp_c = 37.0
            self.temp_c = max(self.temp_c, 33.0)
            self.actuators["ac"] = False
        self.scenario = name
        return True

    def lux(self, local_hour: float) -> float:
        # Daylight between 06:00 and 18:00, peaking at noon.
        in_day = 6.0 <= local_hour <= 18.0
        sun = max(0.0, math.sin(math.pi * (local_hour - 6.0) / 12.0)) if in_day else 0.0
        day = DAYLIGHT_PEAK_LUX * sun * self.daylight * (1.15 if self.actuators["window"] else 1.0)
        return day + (LAMP_LUX if self.actuators["lamp"] else 0.0)

    def step(self, dt_s: float, *, people: int, local_hour: float) -> None:
        """Advance the room by `dt_s` simulated seconds."""
        ach = (WINDOW_ACH if self.actuators["window"] else LEAK_ACH) / 3600.0  # per second
        clean = PURIFIER_CADR_M3H / self.volume_m3 / 3600.0 if self.actuators["purifier"] else 0

        co2_source = people * CO2_PER_PERSON_LPS * 1000.0 / self.volume_m3  # ppm per second
        self.co2_ppm += dt_s * (co2_source + ach * (OUTDOOR_CO2_PPM - self.co2_ppm))

        dpm = ach * (self.outdoor_pm25_ugm3 - self.pm25_ugm3) - clean * self.pm25_ugm3
        self.pm25_ugm3 = max(0.0, self.pm25_ugm3 + dt_s * dpm)

        # Temperature drifts toward the outdoor value (closer with the window open) plus body
        # heat; the air conditioner pulls it down to its setpoint much faster.
        if self.actuators["ac"]:
            target_t, tau = AC_SETPOINT_C, 300.0
        elif self.actuators["window"]:
            target_t, tau = self.outdoor_temp_c + 0.3 * people, 900.0
        else:
            target_t, tau = self.outdoor_temp_c - 2.5 + 0.8 * people, 1800.0
        self.temp_c += dt_s / tau * (target_t - self.temp_c)
        self.rh += dt_s / 1800.0 * (62.0 - self.rh)

    def reading(self, local_hour: float, rng: random.Random | None = None) -> dict[str, float]:
        """Telemetry as a sensor node would report it (rounded, with a little noise)."""
        rng = rng or random.Random()

        def noisy(value: float, sd: float) -> float:
            return value + rng.gauss(0.0, sd)

        return {
            "co2_ppm": round(max(400.0, noisy(self.co2_ppm, 6.0))),
            "pm25_ugm3": round(max(0.0, noisy(self.pm25_ugm3, 0.4)), 1),
            "lux": round(max(0.0, noisy(self.lux(local_hour), 4.0))),
            "temp_c": round(noisy(self.temp_c, 0.05), 1),
            "rh": round(noisy(self.rh, 0.3)),
        }

    def snapshot(self) -> dict[str, object]:
        return asdict(self)
