"""Графіки: добові та місячні криві генерації, втрати, окупність."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

MONTHS = ["Січ", "Лют", "Бер", "Кві", "Тра", "Чер", "Лип", "Сер", "Вер", "Жов", "Лис", "Гру"]


def daily_profiles(sim: pd.DataFrame, path: Path) -> Path:
    """Середня добова крива генерації для кожного місяця."""
    profile = sim["p_net"].groupby([sim.index.month, sim.index.hour]).mean().unstack(0)
    fig, ax = plt.subplots(figsize=(10, 5))
    cmap = plt.get_cmap("viridis", 12)
    for m in profile.columns:
        ax.plot(profile.index, profile[m], color=cmap(m - 1), label=MONTHS[m - 1])
    ax.set_xlabel("Година доби")
    ax.set_ylabel("Потужність, кВт")
    ax.set_title("Середня добова крива генерації по місяцях")
    ax.set_xticks(range(0, 24, 2))
    ax.grid(alpha=0.3)
    ax.legend(ncol=6, fontsize=8)
    return _save(fig, path)


def monthly_energy(sim: pd.DataFrame, path: Path) -> Path:
    """Місячна генерація: до втрат (AC) та корисна."""
    monthly = sim[["p_ac", "p_net"]].groupby(sim.index.month).sum()
    fig, ax = plt.subplots(figsize=(10, 5))
    x = range(1, 13)
    ax.bar([i - 0.2 for i in x], monthly["p_ac"], width=0.4, label="Після інвертора")
    ax.bar([i + 0.2 for i in x], monthly["p_net"], width=0.4, label="Корисна (після втрат)")
    ax.set_xticks(list(x), MONTHS)
    ax.set_ylabel("Енергія, кВт·год")
    ax.set_title("Місячна генерація")
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    return _save(fig, path)


def losses_breakdown(breakdown: pd.Series, path: Path) -> Path:
    """Річні втрати енергії за видами."""
    fig, ax = plt.subplots(figsize=(8, 4))
    breakdown.sort_values().plot.barh(ax=ax)
    ax.set_xlabel("Втрати, кВт·год/рік")
    ax.set_title("Розподіл системних втрат")
    ax.grid(axis="x", alpha=0.3)
    return _save(fig, path)


def payback(cashflow: pd.DataFrame, path: Path) -> Path:
    """Накопичений грошовий потік: простий та дисконтований."""
    start = cashflow["накопичено, грн"].iloc[0] - cashflow["грошовий потік, грн"].iloc[0]
    years = [0, *cashflow.index]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(years, [start / 1000, *(cashflow["накопичено, грн"] / 1000)], label="Простий")
    ax.plot(years, [start / 1000, *(cashflow["накопичено (дисконт.), грн"] / 1000)],
            label="Дисконтований")
    ax.axhline(0, color="black", lw=0.8)
    ax.set_xlabel("Рік експлуатації")
    ax.set_ylabel("Накопичений потік, тис. грн")
    ax.set_title("Окупність станції")
    ax.grid(alpha=0.3)
    ax.legend()
    return _save(fig, path)


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path
