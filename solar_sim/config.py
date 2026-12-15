"""Вхідні параметри симуляції: місце, станція, втрати, економіка."""

from dataclasses import dataclass, field


@dataclass
class Location:
    """Географічне розташування станції."""

    name: str = "Київ"
    latitude: float = 50.45
    longitude: float = 30.52
    altitude: float = 179.0  # м над рівнем моря
    tz: str = "Europe/Kyiv"


@dataclass
class PVSystem:
    """Параметри сонячних панелей та інвертора."""

    pdc0_kw: float = 10.0  # встановлена потужність панелей, кВт (STC)
    tilt: float = 35.0  # кут нахилу панелей, градуси
    azimuth: float = 180.0  # азимут (180 = південь)
    module_efficiency: float = 0.21  # ККД модуля при STC
    gamma_pdc: float = -0.0035  # температурний коефіцієнт потужності, 1/°C
    inverter_kw: float = 10.0  # номінальна потужність інвертора, кВт
    inverter_efficiency: float = 0.96  # номінальний ККД інвертора
    albedo: float = 0.2  # відбивна здатність поверхні


@dataclass
class Losses:
    """Частки втрат системи (0.02 = 2 %)."""

    soiling: float = 0.02  # забруднення
    shading: float = 0.01  # затінення
    mismatch: float = 0.02  # розбіжність характеристик модулів
    wiring_dc: float = 0.015  # втрати в DC-кабелях
    wiring_ac: float = 0.01  # втрати в AC-кабелях
    availability: float = 0.01  # простої
    degradation_per_year: float = 0.005  # річна деградація панелей


@dataclass
class Economics:
    """Економічні параметри для розрахунку окупності."""

    capex_per_kw: float = 32000.0  # вартість станції, грн за кВт
    opex_per_year: float = 4000.0  # річне обслуговування, грн
    tariff: float = 4.32  # тариф на електроенергію, грн/кВт·год
    tariff_growth: float = 0.05  # річне зростання тарифу
    discount_rate: float = 0.12  # ставка дисконтування
    lifetime_years: int = 25  # строк служби


@dataclass
class SimulationConfig:
    """Повний набір параметрів симуляції."""

    location: Location = field(default_factory=Location)
    system: PVSystem = field(default_factory=PVSystem)
    losses: Losses = field(default_factory=Losses)
    economics: Economics = field(default_factory=Economics)
