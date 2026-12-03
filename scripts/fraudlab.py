"""Run InvoiceShield synthetic Fraud Lab evaluation from the command line."""

import json

import typer

from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.services.fraudlab import run_fraud_lab
from app.services.seed import seed_database

cli = typer.Typer(help="Run InvoiceShield Fraud Lab against synthetic attack scenarios.")


@cli.command()
def main() -> None:
    """Seed baseline if needed, run Fraud Lab, and print JSON summary."""
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        seed_database(db, settings)
        run = run_fraud_lab(db, settings=settings)
    typer.echo(json.dumps({"run_id": run.id, "summary": run.summary}, indent=2))


if __name__ == "__main__":
    cli()
