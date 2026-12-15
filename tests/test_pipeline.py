from solar_sim import economics, generation, losses, weather
from solar_sim.__main__ import run
from solar_sim.config import SimulationConfig


def _simulate():
    cfg = SimulationConfig()
    meteo = weather.climate_year(cfg.location)
    sim = generation.simulate(meteo, cfg.location, cfg.system)
    return cfg, *losses.apply_losses(sim, cfg.losses)


def test_generation_is_physical():
    cfg, sim, _ = _simulate()
    assert len(sim) == 8760
    assert (sim["p_ac"] >= 0).all()
    assert sim["p_ac"].max() <= cfg.system.inverter_kw + 1e-6
    # Вночі генерації немає
    assert sim.between_time("00:00", "03:00")["p_ac"].sum() == 0
    # Влітку виробляємо більше, ніж узимку
    monthly = sim["p_net"].groupby(sim.index.month).sum()
    assert monthly[6] > monthly[12]


def test_losses_reduce_energy():
    _, sim, breakdown = _simulate()
    assert sim["p_net"].sum() < sim["p_ac"].sum() < sim["p_dc"].sum()
    assert abs(sim["p_ac"].sum() - sim["p_net"].sum() - breakdown.sum()) < 1e-6


def test_economics_payback():
    cfg, sim, _ = _simulate()
    res = economics.evaluate(sim["p_net"].sum(), cfg.system.pdc0_kw, cfg.economics, cfg.losses)
    assert res.capex == cfg.economics.capex_per_kw * cfg.system.pdc0_kw
    assert 0 < res.simple_payback_years < cfg.economics.lifetime_years
    assert len(res.cashflow) == cfg.economics.lifetime_years


def test_climate_matches_monthly_norms():
    cfg = SimulationConfig()
    meteo = weather.climate_year(cfg.location)
    monthly = meteo["ghi"].groupby(meteo.index.month).sum() / 1000
    for m, norm in enumerate(weather.KYIV_MONTHLY_GHI, start=1):
        assert abs(monthly[m] - norm) / norm < 0.1
    assert (meteo["dhi"] <= meteo["ghi"] + 1).all()


def test_specific_yield_realistic_for_kyiv():
    cfg, sim, _ = _simulate()
    specific = sim["p_net"].sum() / cfg.system.pdc0_kw
    assert 950 < specific < 1350


def test_run_writes_outputs(tmp_path):
    run("climate", tmp_path)
    for name in ["hourly.csv", "cashflow.csv", "monthly.csv", "losses.csv", "summary.json",
                 "daily_profiles.png",
                 "monthly_energy.png", "losses.png", "payback.png"]:
        assert (tmp_path / name).exists()
