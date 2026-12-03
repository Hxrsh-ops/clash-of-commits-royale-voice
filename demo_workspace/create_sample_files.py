"""
Creates realistic offline test fixtures in demo_workspace/ for PS-AI-01
(e.g., Physics/Lab_Report_Dec02.docx with a final data table, PDF invoice, and notes).
Run once to populate demo_workspace/Physics/.
"""

from pathlib import Path
from docx import Document

BASE = Path(__file__).resolve().parent
PHYSICS_DIR = BASE / "Physics"
PHYSICS_DIR.mkdir(parents=True, exist_ok=True)

doc = Document()
doc.add_heading("Physics Lab Report - Experiment 4: Simple Pendulum", level=1)
doc.add_paragraph("Date: December 2, 2026 | Student: Arjun & Clan")
doc.add_paragraph(
    "Objective: Determine acceleration due to gravity (g) by measuring the time period "
    "of oscillation for varying pendulum lengths."
)

doc.add_heading("Final Observation Table", level=2)
rows = [
    ["Trial", "Length L (m)", "Time for 20 Osc (s)", "Period T (s)", "Calculated g (m/s^2)"],
    ["1", "0.60", "31.10", "1.555", "9.79"],
    ["2", "0.80", "35.92", "1.796", "9.79"],
    ["3", "1.00", "40.14", "2.007", "9.80"],
    ["4", "1.20", "43.96", "2.198", "9.81"],
]
table = doc.add_table(rows=len(rows), cols=len(rows[0]))
table.style = "Table Grid"
for r_idx, row in enumerate(rows):
    for c_idx, val in enumerate(row):
        table.cell(r_idx, c_idx).text = val

doc.add_paragraph("Conclusion: Mean experimental g = 9.80 m/s^2.")
out_path = PHYSICS_DIR / "Lab_Report_Dec02.docx"
doc.save(out_path)
print(f"Created fixture: {out_path}")
