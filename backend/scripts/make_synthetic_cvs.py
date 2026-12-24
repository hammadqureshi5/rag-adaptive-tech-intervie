"""Generate the three SYNTHETIC demo CVs. No real person is described.

Contact details use reserved ranges: example.com and Ofcom's fictional 020 7946 0xxx numbers.
"""
from __future__ import annotations

from pathlib import Path

import docx
import pymupdf

OUT = Path(__file__).resolve().parents[2] / "data" / "synthetic_cvs"

CVS = {
    "candidate_a_junior_backend.docx": """Candidate A
SYNTHETIC CV - NOT A REAL PERSON
Email: candidate.a@example.com | Phone: +44 20 7946 0101 | github.com/example-candidate-a
Address: 1 Example Street, Sampletown
Date of birth: 01/01/2001
Gender: Female

Summary
Computer science graduate who has built small web services.

Skills
- Python: intermediate, 2 years. Built an inventory service with Flask for a university project.
- SQL: beginner. Wrote queries and simple reports for the inventory database.
- REST API: intermediate, 1 year. Designed endpoints for stock levels and orders.
- Git: intermediate, 2 years. Used feature branches and pull requests in a team of four.
- HTML: beginner. Made simple pages for the inventory service.

Projects
Inventory Service: a stock tracking application used by a student society.

Education
BSc Computer Science, 2020 - 2023
""",
    "candidate_b_mid_frontend.pdf": """Candidate B
SYNTHETIC CV - NOT A REAL PERSON
Email: candidate.b@example.com | Phone: +44 20 7946 0102 | www.example.com/candidate-b
Address: 2 Example Avenue, Sampletown

Summary
Frontend developer with four years of experience in web applications.

Skills
- React: advanced, 4 years. Led the rebuild of a booking interface with hooks and context.
- TypeScript: intermediate, 3 years. Migrated a JavaScript codebase step by step.
- CSS: advanced, 4 years. Built a responsive component library with grid and flexbox.
- Unit Testing: beginner. Added component tests to the booking interface.
- Node.js: intermediate, 2 years. Wrote a small backend that serves the booking interface.

Experience
Frontend Developer at Example Company, 03/2020 - 06/2024
""",
    "candidate_c_senior_data.docx": """Candidate C
SYNTHETIC CV - NOT A REAL PERSON
Email: candidate.c@example.com | Mobile: 020 7946 0103 | linkedin.com/in/example-candidate-c
Address: 3 Example Road, Sampletown
Age: 38

Summary
Data engineer with nine years of experience in batch processing.

Skills
- Python: advanced, 9 years. Maintained a shared library for ingestion jobs.
- SQL: advanced, 9 years. Tuned reporting queries on tables with billions of rows.
- Apache Spark: advanced, 5 years. Processed clickstream data and fixed skewed joins.
- Apache Airflow: intermediate, 3 years. Scheduled around sixty daily pipelines.
- Docker: intermediate, 4 years. Packaged ingestion jobs for deployment.
- Scala: beginner. Read and patched older Spark jobs.

Experience
Data Engineer at Example Analytics, 2015 - 2024
""",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in CVS.items():
        path = OUT / name
        if path.suffix == ".docx":
            document = docx.Document()
            for line in text.splitlines():
                document.add_paragraph(line)
            document.save(path)
        else:
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text((50, 60), text.splitlines(), fontsize=9)
                pdf.save(path)
        print("wrote", path.name)


if __name__ == "__main__":
    main()
