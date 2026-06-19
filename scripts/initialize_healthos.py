from __future__ import annotations

from lyra_api.config import get_settings
from lyra_api.healthos.database import healthos_database_url, initialize_healthos_database


def main() -> None:
    settings = get_settings()
    initialize_healthos_database(settings)
    print(f"Initialized LYRA HealthOS schema at {healthos_database_url(settings)}")


if __name__ == "__main__":
    main()

