"""Метеодані: типовий рік (TMY) з PVGIS, кліматичні норми або модель ясного неба."""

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


# Орієнтовні багаторічні середньомісячні значення для Києва:
# сумарна горизонтальна інсоляція, кВт·год/м² за місяць, і температура повітря, °C.
# Округлені оцінки за кліматичними довідниками та PVGIS; для точних розрахунків
# використовуйте джерело "pvgis".
KYIV_MONTHLY_GHI = [28, 45, 88, 122, 160, 165, 168, 148, 100, 60, 29, 21]
KYIV_MONTHLY_TEMP = [-3.5, -2.8, 2.0, 9.5, 15.5, 19.0, 21.0, 20.0, 14.5, 8.0, 2.0, -1.8]


def climate_year(
    location: Location,
    monthly_ghi=KYIV_MONTHLY_GHI,
    monthly_temp=KYIV_MONTHLY_TEMP,
    year: int = 2023,
    seed: int = 42,
) -> pd.DataFrame:
    """Погодинний рік, відкалібрований під середньомісячні кліматичні норми.

    1. Модель ясного неба дає форму добового ходу радіації.
    2. Для кожного дня випадково обирається хмарність (фіксований seed,
       тож результат відтворюваний), потім суми масштабуються так, щоб
       місячна інсоляція збіглася з нормою.
    3. Розклад GHI на пряму (DNI) та розсіяну (DHI) складові за моделлю Ербса.
    4. Температура: місячна норма + добовий хід + день-у-день коливання.
    """
    rng = np.random.default_rng(seed)
    times = pd.date_range(f"{year}-01-01", f"{year}-12-31 23:00", freq="h", tz=location.tz)
    site = pvlib.location.Location(
        location.latitude, location.longitude, location.tz, location.altitude
    )
    cs = site.get_clearsky(times, model="ineichen")
    solpos = site.get_solarposition(times)

    days = times.normalize()
    unique_days = days.unique()
    day_clearness = pd.Series(rng.beta(2.2, 1.6, len(unique_days)), index=unique_days)
    ghi = cs["ghi"] * day_clearness.reindex(days).to_numpy()

    month = times.month
    for m in range(1, 13):
        mask = month == m
        total = ghi[mask].sum() / 1000
        if total > 0:
            ghi[mask] *= monthly_ghi[m - 1] / total
    ghi = np.minimum(ghi, cs["ghi"] * 1.05)

    split = pvlib.irradiance.erbs(ghi, solpos["zenith"], times)
    dni = split["dni"].fillna(0).clip(lower=0)
    dhi = split["dhi"].fillna(0).clip(lower=0)

    daily_noise = pd.Series(rng.normal(0, 3.0, len(unique_days)), index=unique_days)
    hour = times.hour.to_numpy()
    temp_air = (
        np.asarray(monthly_temp)[month - 1]
        + 4.5 * np.sin(2 * np.pi * (hour - 9) / 24)
        + daily_noise.reindex(days).to_numpy()
    )
    return pd.DataFrame(
        {"ghi": ghi, "dni": dni, "dhi": dhi, "temp_air": temp_air, "wind_speed": 2.5},
        index=times,
    )


def get_weather(location: Location, source: str = "climate") -> pd.DataFrame:
    """Повертає метеодані з обраного джерела: 'pvgis', 'climate' або 'clearsky'."""
    if source == "pvgis":
        return load_pvgis_tmy(location)
    if source == "climate":
        return climate_year(location)
    if source == "clearsky":
        return clearsky_year(location)
    raise ValueError(f"Невідоме джерело метеоданих: {source}")
