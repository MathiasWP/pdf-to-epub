"""Generate a small original PDF with known content for regression checks."""
from pathlib import Path
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


def make_sample(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    chart = Image.new("RGB", (600, 280), "white")
    draw = ImageDraw.Draw(chart)
    for index, height in enumerate((70, 125, 185, 225)):
        x = 60 + index * 130
        draw.rectangle((x, 250 - height, x + 75, 250), fill=(40, 105, 140))
    draw.line((40, 250, 570, 250), fill="black", width=3)
    pdf = canvas.Canvas(str(path), pagesize=(432, 648))
    pdf.setTitle("A Small Book About Reading")
    pdf.setAuthor("PDF to EPUB demo")
    chapters = [
        ("Chapter One: A Fresh Page", [
            "A good book adapts to its reader. The words should flow naturally",
            "when the font grows larger or the screen becomes smaller.",
            "",
            "This paragraph contains a marker: blue lantern by the harbour.",
            "It must survive the conversion without changing its meaning.",
        ]),
        ("Chapter Two: Room to Read", [
            "The second chapter begins on a separate page in the source PDF.",
            "In the EPUB, the reader chooses the font size and page shape.",
            "",
            "The final marker is: every chapter has a place.",
            "Norwegian letters also belong in the book: æ, ø and å.",
        ]),
    ]
    for index, (heading, lines) in enumerate(chapters):
        pdf.bookmarkPage(f"chapter-{index + 1}")
        pdf.addOutlineEntry(heading, f"chapter-{index + 1}", 0)
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(36, 588, heading)
        text = pdf.beginText(36, 546)
        text.setFont("Helvetica", 11)
        text.setLeading(17)
        for line in lines:
            text.textLine(line)
        pdf.drawText(text)
        if index == 0:
            pdf.drawImage(ImageReader(chart), 56, 220, width=320, height=150)
            pdf.setFont("Helvetica", 10)
            pdf.drawString(56, 200, "Figure 1. Four bars increase from left to right.")
        pdf.showPage()
    pdf.save()
    return path


if __name__ == "__main__":
    print(make_sample(Path(__file__).with_name("sample.pdf")))
