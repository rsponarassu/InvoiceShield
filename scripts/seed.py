"""Seed InvoiceShield DB with synthetic orgs, users, buyer history, and anomaly model."""

import json

import typer

from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.services.seed import reset_demo_state, seed_database

cli = typer.Typer(help="Seed InvoiceShield synthetic data and train the anomaly detector.")


@cli.command()
def main(
    reset: bool = typer.Option(False, "--reset", help="Clear existing demo data before seeding"),
) -> None:
    """Initialize DB, optionally reset, and seed synthetic entities + ML model."""
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        if reset:
            reset_demo_state(db, settings)
        result = seed_database(db, settings)
    typer.echo(json.dumps(result, indent=2))


if __name__ == "__main__":
    cli()
