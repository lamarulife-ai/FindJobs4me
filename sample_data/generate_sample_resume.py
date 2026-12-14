"""Generates a realistic sample PDF resume for instant 1-click testing in FindJobs4me."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas


def create_sample_resume(output_path: Path | None = None) -> Path:
    target = output_path or (Path(__file__).resolve().parent / "sample_resume_alex_rivera.pdf")
    target.parent.mkdir(parents=True, exist_ok=True)

    c = canvas.Canvas(str(target), pagesize=LETTER)
    width, height = LETTER
    y = height - 0.75 * inch
    left = 0.75 * inch

    def line(text: str, font: str = "Helvetica", size: int = 10, gap: int = 15) -> None:
        nonlocal y
        c.setFont(font, size)
        c.drawString(left, y, text)
        y -= gap

    line("Aarav Sharma", "Helvetica-Bold", 18, 20)
    line("Senior Python Backend Engineer", "Helvetica-Bold", 12, 16)
    line(
        "aarav.sharma.dev@example.com | +91 98765 43210 | Patna, Bihar, India | "
        "linkedin.com/in/aaravsharmadev | github.com/aaravsharmadev",
        "Helvetica",
        9,
        22,
    )

    line("PROFESSIONAL SUMMARY", "Helvetica-Bold", 11, 15)
    line(
        "Senior Python Backend Engineer with 6 years of experience building high-throughput APIs, "
        "distributed microservices, and AI/LLM data pipelines.",
        "Helvetica",
        10,
        14,
    )
    line(
        "Proven track record scaling FastAPI, PostgreSQL, Docker, Kubernetes, and AWS workloads.",
        "Helvetica",
        10,
        20,
    )

    line("TECHNICAL SKILLS", "Helvetica-Bold", 11, 15)
    line(
        "Languages & Backend: Python, TypeScript, Go, SQL, FastAPI, Django, REST APIs, GraphQL, gRPC",
        "Helvetica",
        10,
        14,
    )
    line(
        "Cloud & Data: AWS, Docker, Kubernetes, Terraform, PostgreSQL, Redis, Kafka, CI/CD, GitHub Actions",
        "Helvetica",
        10,
        14,
    )
    line(
        "Testing & AI: Pytest, Playwright, LLMs, RAG, LangChain, Linux, Git, Microservices",
        "Helvetica",
        10,
        20,
    )

    line("WORK EXPERIENCE", "Helvetica-Bold", 11, 15)
    line("Senior Python Backend Engineer | CloudScale Systems | 2023 - Present", "Helvetica-Bold", 10, 14)
    line(
        "- Architected async FastAPI and PostgreSQL microservices handling 45,000 requests/sec on AWS EKS.",
        "Helvetica",
        10,
        14,
    )
    line(
        "- Built event-driven job ingestion pipelines with Redis, Kafka, Docker, and GitHub Actions CI/CD.",
        "Helvetica",
        10,
        18,
    )

    line("Software Engineer | FinPulse Technologies | 2020 - 2023", "Helvetica-Bold", 10, 14)
    line(
        "- Developed Python and Django REST APIs integrated with React dashboards and automated Pytest/Playwright suites.",
        "Helvetica",
        10,
        20,
    )

    line("EDUCATION", "Helvetica-Bold", 11, 15)
    line("B.S. in Computer Science | University of Texas at Austin | 2020", "Helvetica", 10, 15)

    c.save()
    return target


if __name__ == "__main__":
    out = create_sample_resume()
    print(f"Created sample resume: {out}")
