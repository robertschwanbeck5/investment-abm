"""Run the economy without the dashboard and print the collected data."""

from __future__ import annotations

from model import Economy


def main(steps: int = 100, seed: int = 42) -> None:
    """Run the economy and print the economy-wide data for the last five steps.

    Args:
        steps: Number of steps to run.
        seed: Random seed.
    """
    economy = Economy(seed=seed)
    for _ in range(steps):
        economy.step()
    print(economy.datacollector.get_model_vars_dataframe().tail().to_string())


if __name__ == "__main__":
    main()
