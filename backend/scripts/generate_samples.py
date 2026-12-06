import argparse
from pathlib import Path

from app.services.synthetic_samples import DOCUMENTS, generate_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate fictional InvoiceShield sample PDFs.")
    parser.add_argument("--output-dir", type=Path, default=Path("samples/generated"))
    args = parser.parse_args()
    for document_type in DOCUMENTS:
        destination = args.output_dir / f"{document_type}_synthetic.pdf"
        generate_pdf(destination, DOCUMENTS[document_type])
        print(f"Generated synthetic sample: {destination}")


if __name__ == "__main__":
    main()
