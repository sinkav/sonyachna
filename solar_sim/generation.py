"""Модель генерації: інсоляція на площину панелей, температура, потужність DC/AC."""

import pandas as pd
import pvlib

from .config import Location, PVSystem


def plane_of_array(weather: pd.DataFrame, location: Location, system: PVSystem) -> pd.DataFrame:
    """Інсоляція на нахилену площину панелей (POA), Вт/м²."""
    solpos = pvlib.solarposition.get_solarposition(
        weather.index, location.latitude, location.longitude, location.altitude
    )
    dni_extra = pvlib.irradiance.get_extra_radiation(weather.index)
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=system.tilt,
        surface_azimuth=system.azimuth,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        dni=weather["dni"],
        ghi=weather["ghi"],
        dhi=weather["dhi"],
        dni_extra=dni_extra,
        albedo=system.albedo,
        model="haydavies",
    )
    return poa.fillna(0.0)


def simulate(weather: pd.DataFrame, location: Location, system: PVSystem) -> pd.DataFrame:
    """Погодинна симуляція станції без системних втрат (їх враховує losses.py).

    Повертає DataFrame з колонками:
    poa (Вт/м²), temp_cell (°C), p_dc (кВт), p_ac (кВт), efficiency (ККД модуля).
    """
    poa = plane_of_array(weather, location, system)
    temp_cell = pvlib.temperature.faiman(
        poa["poa_global"], weather["temp_air"], weather["wind_speed"]
    )
    p_dc_w = pvlib.pvsystem.pvwatts_dc(
        poa["poa_global"], temp_cell, system.pdc0_kw * 1000, system.gamma_pdc
    )
    p_ac_w = pvlib.inverter.pvwatts(
        p_dc_w, system.inverter_kw * 1000 / system.inverter_efficiency,
        eta_inv_nom=system.inverter_efficiency,
    ).clip(lower=0)

    # Фактичний ККД модуля з урахуванням нагріву
    temp_factor = 1 + system.gamma_pdc * (temp_cell - 25.0)
    efficiency = (system.module_efficiency * temp_factor).where(poa["poa_global"] > 0)

    return pd.DataFrame(
        {
            "poa": poa["poa_global"],
            "temp_cell": temp_cell,
            "p_dc": p_dc_w / 1000,
            "p_ac": p_ac_w / 1000,
            "efficiency": efficiency,
        },
        index=weather.index,
    )
