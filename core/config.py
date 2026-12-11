import os
import sys
import tomllib

DEFAULT_CONFIG = """\
# Plik konfiguracyjny aplikacji OrientReplay.
# Po zmianie zapisz plik i uruchom aplikację ponownie.
# Aby przywrócić ustawienia domyślne, usuń ten plik – zostanie utworzony od nowa.
# Kolory: nazwy angielskie (np. "red") lub zapis szesnastkowy (np. "#ff0000").

# Jednostka prędkości w legendzie i na wykresach: "km/h" albo "min/km" (tempo)
speed_unit = "km/h"

# Odstęp między punktami trasy [s], powyżej którego zapis uznawany jest za przerwę
max_gap_s = 10

# Szerokość okna czasowego [s], na którym wyznaczana jest prędkość
speed_window_s = 5

# Kolory kolejnych wczytywanych zawodników
runner_colors = ["red", "blue", "magenta", "cyan", "darkorange", "black", "darkgreen", "saddlebrown"]

# Strefy prędkości, od najwolniejszej. Liczbę stref można zmieniać.
# max_kmh – górna granica strefy w km/h (ostatnia strefa: inf, czyli bez ograniczenia)
[[speed_zones]]
name = "marsz"
max_kmh = 4
color = "#00ff00"

[[speed_zones]]
name = "trucht"
max_kmh = 8
color = "#ffff00"

[[speed_zones]]
name = "bieg"
max_kmh = 12
color = "#ffa500"

[[speed_zones]]
name = "szybki bieg"
max_kmh = 16
color = "#ff0000"

[[speed_zones]]
name = "sprint"
max_kmh = inf
color = "#a020f0"
"""


def config_path():
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "config.toml")


def _parse(data):
    zones = [(float(z["max_kmh"]), str(z["color"]), str(z["name"])) for z in data["speed_zones"]]
    if not zones or any(a[0] >= b[0] for a, b in zip(zones, zones[1:])):
        raise ValueError("granice max_kmh stref prędkości muszą rosnąć")
    if data["speed_unit"] not in ("km/h", "min/km"):
        raise ValueError('speed_unit musi mieć wartość "km/h" albo "min/km"')
    return {
        "speed_unit": data["speed_unit"],
        "max_gap_s": float(data["max_gap_s"]),
        "speed_window_s": float(data["speed_window_s"]),
        "runner_colors": [str(c) for c in data["runner_colors"]],
        "speed_zones": zones,
    }


def load_config():
    path = config_path()
    try:
        if not os.path.isfile(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(DEFAULT_CONFIG)
        with open(path, "rb") as f:
            return _parse(tomllib.load(f)), None
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as error:
        reason = f"brak ustawienia {error}" if isinstance(error, KeyError) else error
        return _parse(tomllib.loads(DEFAULT_CONFIG)), f"{path}\n{reason}"


CONFIG, CONFIG_ERROR = load_config()