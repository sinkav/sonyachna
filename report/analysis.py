"""Розрахунки й додаткові графіки для звіту поверх симулятора solar_sim."""

from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from solar_sim import economics, generation, losses, plots, weather  # noqa: E402
from solar_sim.config import SimulationConfig  # noqa: E402

MONTHS = plots.MONTHS
MONTHS_FULL = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень",
               "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
    "font.size": 12,
    "axes.spines.top": False,
    "axes.spines.right": False,
})
BLUE, ORANGE, GREEN, GREY = "#2a6fb0", "#e08a1e", "#3a9a5b", "#7a7a7a"


def irr(cashflows: list[float]) -> float:
    """Внутрішня норма доходності методом бісекції."""
    lo, hi = -0.9, 1.0
    npv = lambda r: sum(cf / (1 + r) ** t for t, cf in enumerate(cashflows))  # noqa: E731
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(mid) > 0:
            lo = mid
        else:
            hi = mid
    return mid


def simulate_all(source: str):
    cfg = SimulationConfig()
    meteo = weather.get_weather(cfg.location, source)
    sim = generation.simulate(meteo, cfg.location, cfg.system)
    sim, loss_kwh = losses.apply_losses(sim, cfg.losses)
    balance = losses.energy_balance(sim)
    econ = economics.evaluate(balance["Корисна генерація"], cfg.system.pdc0_kw,
                              cfg.economics, cfg.losses)
    return cfg, meteo, sim, loss_kwh, balance, econ


def net_energy(cfg, meteo, **system_changes) -> float:
    system = replace(cfg.system, **system_changes)
    sim = generation.simulate(meteo, cfg.location, system)
    sim, _ = losses.apply_losses(sim, cfg.losses)
    return sim["p_net"].sum()


def compute(source: str, fig_dir: Path) -> dict:
    fig_dir.mkdir(parents=True, exist_ok=True)
    cfg, meteo, sim, loss_kwh, balance, econ = simulate_all(source)
    s, e = cfg.system, cfg.economics

    # Графіки самого симулятора
    plots.daily_profiles(sim, fig_dir / "daily_profiles.png")
    plots.monthly_energy(sim, fig_dir / "monthly_energy.png")
    plots.losses_breakdown(loss_kwh, fig_dir / "losses.png")
    plots.payback(econ.cashflow, fig_dir / "payback.png")

    month = sim.index.month
    monthly = pd.DataFrame({
        "ghi": meteo["ghi"].groupby(month).sum() / 1000,
        "poa": sim["poa"].groupby(month).sum() / 1000,
        "t_air": meteo["temp_air"].groupby(month).mean(),
        "t_cell": sim["temp_cell"].where(sim["poa"] > 0).groupby(month).mean(),
        "dc": sim["p_dc"].groupby(month).sum(),
        "ac": sim["p_ac"].groupby(month).sum(),
        "net": sim["p_net"].groupby(month).sum(),
    })
    # ККД, зважений за інсоляцією (ефективний ККД за місяць)
    w = sim["efficiency"].fillna(0) * sim["poa"]
    monthly["eff"] = w.groupby(month).sum() / sim["poa"].groupby(month).sum() * 100
    monthly["days"] = sim["p_net"].groupby(month).size() / 24
    monthly["per_day"] = monthly["net"] / monthly["days"]

    H_poa = sim["poa"].sum() / 1000
    H_ghi = meteo["ghi"].sum() / 1000
    E_dc, E_ac, E_net = balance["DC"], balance["AC (після інвертора)"], balance["Корисна генерація"]
    E_ideal = H_poa * s.pdc0_kw  # без температурних та інших втрат
    area = s.pdc0_kw / s.module_efficiency  # м² при 1 кВт/м²
    eff_weighted = float(w.sum() / sim["poa"].sum())
    E_inv_loss = E_dc - E_ac

    # Енергетичний баланс (каскад)
    steps = [
        ("Ідеальна генерація\n(STC, без втрат)", E_ideal),
        ("Температура\nмодулів", E_dc - E_ideal),
        ("Інвертор", -E_inv_loss),
        ("Системні\nвтрати", -(E_ac - E_net)),
        ("Корисна\nгенерація", E_net),
    ]
    _waterfall(steps, fig_dir / "waterfall.png")
    _structure(fig_dir / "structure.png")
    _insolation(monthly, fig_dir / "insolation.png")

    # Характерні доби: найсонячніша доба червня і грудня
    daily_poa = sim["poa"].resample("D").sum()
    june = daily_poa[daily_poa.index.month == 6].idxmax()
    dec = daily_poa[daily_poa.index.month == 12].idxmax()
    june_cloudy = daily_poa[daily_poa.index.month == 6].idxmin()
    _days(sim, [(june, "Ясна доба червня", ORANGE), (june_cloudy, "Хмарна доба червня", GREY),
                (dec, "Ясна доба грудня", BLUE)], fig_dir / "days.png")
    day_stats = {}
    for key, d in [("june", june), ("dec", dec), ("junecl", june_cloudy)]:
        sl = sim.loc[d.strftime("%Y-%m-%d")]
        day_stats[key] = {
            "date": d.strftime("%d.%m"), "energy": sl["p_net"].sum(), "peak": sl["p_ac"].max(),
            "poa": sl["poa"].sum() / 1000, "tmax": sl["temp_cell"].max(),
            "sunrise": int(sl.index[sl["p_ac"] > 0][0].hour),
            "sunset": int(sl.index[sl["p_ac"] > 0][-1].hour),
        }

    _eff_temp(sim, meteo, s, fig_dir / "eff_temp.png")

    # Чутливість: кут нахилу та азимут
    tilts = list(range(0, 75, 5))
    tilt_energy = [net_energy(cfg, meteo, tilt=float(t)) for t in tilts]
    azimuths = [90, 135, 180, 225, 270]
    az_energy = [net_energy(cfg, meteo, azimuth=float(a)) for a in azimuths]
    _tilt(tilts, tilt_energy, s.tilt, fig_dir / "tilt.png")
    best_tilt = tilts[int(np.argmax(tilt_energy))]

    # Чутливість економіки
    econ_sens = []
    for label, changes in [
        ("Базовий сценарій", {}),
        ("Тариф 3,50 грн/кВт·год", {"tariff": 3.5}),
        ("Тариф 6,00 грн/кВт·год", {"tariff": 6.0}),
        ("Капвитрати −20 %", {"capex_per_kw": e.capex_per_kw * 0.8}),
        ("Капвитрати +20 %", {"capex_per_kw": e.capex_per_kw * 1.2}),
        ("Без зростання тарифу", {"tariff_growth": 0.0}),
        ("Ставка дисконтування 8 %", {"discount_rate": 0.08}),
    ]:
        r = economics.evaluate(E_net, s.pdc0_kw, replace(e, **changes), cfg.losses)
        econ_sens.append((label, r))
    # Частка власного споживання (решта енергії продається за 50 % тарифу)
    selfc = []
    for share in [1.0, 0.7, 0.5]:
        eff_tariff = e.tariff * (share + (1 - share) * 0.5)
        r = economics.evaluate(E_net, s.pdc0_kw, replace(e, tariff=eff_tariff), cfg.losses)
        selfc.append((share, r))

    cf = econ.cashflow
    flows = [-econ.capex] + list(cf["грошовий потік, грн"])
    total_energy = cf["енергія, кВт·год"].sum()

    return {
        "cfg": cfg, "meteo": meteo, "sim": sim, "loss_kwh": loss_kwh, "balance": balance,
        "econ": econ, "monthly": monthly, "H_poa": H_poa, "H_ghi": H_ghi, "E_dc": E_dc,
        "E_ac": E_ac, "E_net": E_net, "E_ideal": E_ideal, "area": area,
        "eff_weighted": eff_weighted, "E_inv_loss": E_inv_loss, "day_stats": day_stats,
        "tilts": tilts, "tilt_energy": tilt_energy, "best_tilt": best_tilt,
        "azimuths": azimuths, "az_energy": az_energy, "econ_sens": econ_sens, "selfc": selfc,
        "irr": irr(flows), "total_energy": total_energy,
        "total_cash": cf["грошовий потік, грн"].sum(),
        "peak_ac": sim["p_ac"].max(), "tcell_max": sim["temp_cell"].max(),
        "clip_hours": int((sim["p_ac"] >= s.inverter_kw - 1e-6).sum()),
    }


# ---------------- графіки ----------------

def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def _structure(path):
    blocks = [
        ("Вхідні параметри\n(config.py)", "місце, станція, втрати, економіка"),
        ("Метеодані (weather.py)", "GHI, DNI, DHI, температура, вітер"),
        ("Положення Сонця та інсоляція\nна площину панелей (POA)", "модель Хея–Девіса"),
        ("Температура модуля", "модель Файмана"),
        ("Потужність DC та ККД модуля", "PVWatts, температурний коефіцієнт"),
        ("Інвертор (AC)", "PVWatts, обмеження потужності"),
        ("Системні втрати (losses.py)", "забруднення, затінення, кабелі, простої"),
        ("Економіка (economics.py)", "окупність, NPV, LCOE"),
        ("Результати (plots.py)", "графіки PNG, таблиці CSV, summary.json"),
    ]
    fig, ax = plt.subplots(figsize=(7.5, 9.5))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, len(blocks) * 1.1)
    ax.axis("off")
    for i, (title, note) in enumerate(blocks):
        y = (len(blocks) - 1 - i) * 1.1 + 0.15
        color = "#dbe8f5" if i not in (0, 1) else "#f6e3c8"
        ax.add_patch(plt.Rectangle((0.6, y), 5.4, 0.8, fc=color, ec="#333", lw=1))
        ax.text(3.3, y + 0.4, title, ha="center", va="center", fontsize=11)
        ax.text(6.25, y + 0.4, note, ha="left", va="center", fontsize=10, color="#444")
        if i < len(blocks) - 1:
            ax.annotate("", xy=(3.3, y - 0.28), xytext=(3.3, y),
                        arrowprops=dict(arrowstyle="-|>", color="#333", lw=1))
    _save(fig, path)


def _insolation(monthly, path):
    fig, ax = plt.subplots(figsize=(10, 5))
    x = np.arange(1, 13)
    ax.bar(x - 0.2, monthly["ghi"], 0.4, color=GREY, label="На горизонтальну поверхню (GHI)")
    ax.bar(x + 0.2, monthly["poa"], 0.4, color=ORANGE, label="На площину панелей (POA), нахил 35°")
    ax.set_xticks(x, MONTHS)
    ax.set_ylabel("Інсоляція, кВт·год/м²")
    ax.grid(axis="y", alpha=0.3)
    ax2 = ax.twinx()
    ax2.plot(x, monthly["t_air"], color=BLUE, marker="o", label="Температура повітря")
    ax2.set_ylabel("Температура, °C")
    ax2.spines["right"].set_visible(True)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=10)
    _save(fig, path)


def _days(sim, days, path):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.5))
    for d, label, color in days:
        sl = sim.loc[d.strftime("%Y-%m-%d")]
        hours = sl.index.hour
        a1.plot(hours, sl["poa"], color=color, marker=".", label=f"{label} ({d:%d.%m})")
        a2.plot(hours, sl["p_net"], color=color, marker=".", label=f"{label} ({d:%d.%m})")
    a1.set_ylabel("Інсоляція на панелі, Вт/м²")
    a2.set_ylabel("Корисна потужність, кВт")
    for a, t in [(a1, "а) інсоляція POA"), (a2, "б) потужність станції")]:
        a.set_xlabel("Година доби")
        a.set_xticks(range(0, 24, 3))
        a.set_title(t, fontsize=12)
        a.grid(alpha=0.3)
    a1.legend(fontsize=9)
    _save(fig, path)


def _eff_temp(sim, meteo, system, path):
    mask = sim["poa"] > 50
    day = sim[mask]
    fig, ax = plt.subplots(figsize=(9, 4.8))
    sc = ax.scatter(day["poa"], day["efficiency"] * 100, c=meteo.loc[mask, "temp_air"], s=5,
                    cmap="coolwarm", alpha=0.8)
    ax.axhline(system.module_efficiency * 100, color=GREY, lw=1, ls="--",
               label="ККД при STC")
    ax.set_xlabel("Інсоляція на площину панелей, Вт/м²")
    ax.set_ylabel("ККД модуля, %")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right")
    cb = fig.colorbar(sc, ax=ax)
    cb.set_label("Температура повітря, °C")
    _save(fig, path)


def _waterfall(steps, path):
    fig, ax = plt.subplots(figsize=(10, 5))
    level = 0.0
    for i, (label, val) in enumerate(steps):
        if i == 0 or i == len(steps) - 1:
            ax.bar(i, val, color=BLUE if i == 0 else GREEN, width=0.6)
            ax.text(i, val + 150, f"{val:,.0f}".replace(",", " "), ha="center", fontsize=11)
            level = val
        else:
            bottom = level + min(val, 0)
            ax.bar(i, abs(val), bottom=bottom, color="#c0392b" if val < 0 else GREEN, width=0.6)
            ax.text(i, level + max(val, 0) + 150, f"{val:+,.0f}".replace(",", " "),
                    ha="center", fontsize=11)
            level += val
    ax.set_xticks(range(len(steps)), [s[0] for s in steps], fontsize=10)
    ax.set_ylabel("Енергія, кВт·год/рік")
    ax.set_ylim(0, steps[0][1] * 1.12)
    ax.grid(axis="y", alpha=0.3)
    _save(fig, path)


def _tilt(tilts, energy, base, path):
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(tilts, np.array(energy) / 1000, color=BLUE, marker="o")
    ax.axvline(base, color=ORANGE, ls="--", label=f"Прийнятий кут {base:.0f}°")
    ax.set_xlabel("Кут нахилу панелей, °")
    ax.set_ylabel("Корисна генерація, МВт·год/рік")
    ax.grid(alpha=0.3)
    ax.legend()
    _save(fig, path)
