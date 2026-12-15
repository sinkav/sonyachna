"""Метеодані: типовий рік (TMY) з PVGIS або синтетичні дані ясного неба."""

from pathlib import Path

import numpy as np
import pandas as pd
import pvlib

from .config import Location

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

COLUMNS = ["ghi", "dni", "dhi", "temp_air", "wind_speed"]


def _cache_path(location: Location) -> Path:
    return DATA_DIR / f"pvgis_tmy_{location.latitude:.2f}_{location.longitude:.2f}.csv"


def load_pvgis_tmy(location: Location, use_cache: bool = True) -> pd.DataFrame:
    """Завантажує погодинний типовий метеорологічний рік з PVGIS.

    Повертає DataFrame з колонками ghi, dni, dhi (Вт/м²), temp_air (°C),
    wind_speed (м/с) та індексом у часовому поясі станції.
    """
    path = _cache_path(location)
    if use_cache and path.exists():
        data = pd.read_csv(path, index_col=0, parse_dates=True)
        return data.tz_convert(location.tz) if data.index.tz else data

    data, _meta = pvlib.iotools.get_pvgis_tmy(
        location.latitude, location.longitude, map_variables=True
    )
    data = data[COLUMNS].tz_convert(location.tz)
    # PVGIS віддає місяці з різних років: зводимо до одного року
    data.index = data.index.map(lambda t: t.replace(year=2023))
    data = data.sort_index()

    path.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(path)
    return data


def clearsky_year(location: Location, year: int = 2023, cloudiness: float = 0.35) -> pd.DataFrame:
    """Синтетичні дані без мережі: модель ясного неба з поправкою на хмарність.

    Корисно для тестів і чорнових розрахунків, коли PVGIS недоступний.
    """
    times = pd.date_range(f"{year}-01-01", f"{year}-12-31 23:00", freq="h", tz=location.tz)
    site = pvlib.location.Location(
        location.latitude, location.longitude, location.tz, location.altitude
    )
    cs = site.get_clearsky(times, model="ineichen")
    factor = 1.0 - cloudiness
    day_of_year = times.dayofyear.to_numpy()
    hour = times.hour.to_numpy()
    # Проста сезонна та добова модель температури
    temp_air = 8.0 - 13.0 * np.cos(2 * np.pi * (day_of_year - 15) / 365) \
        + 4.0 * np.sin(2 * np.pi * (hour - 9) / 24)
    return pd.DataFrame(
        {
            "ghi": cs["ghi"] * factor,
            "dni": cs["dni"] * factor,
            "dhi": cs["dhi"] * (1 + cloudiness * 0.5),
            "temp_air": temp_air,
            "wind_speed": 2.0,
        },
        index=times,
    )


def get_weather(location: Location, source: str = "pvgis") -> pd.DataFrame:
    """Повертає метеодані з обраного джерела: 'pvgis' або 'clearsky'."""
    if source == "pvgis":
        return load_pvgis_tmy(location)
    if source == "clearsky":
        return clearsky_year(location)
    raise ValueError(f"Невідоме джерело метеоданих: {source}")
