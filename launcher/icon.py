"""Build the launcher's vector-style workflow glyph at Windows icon sizes."""
from pathlib import Path
from PIL import Image, ImageDraw

image = Image.new("RGBA", (1024, 1024))
pen = ImageDraw.Draw(image)
pen.rounded_rectangle((28, 28, 996, 996), radius=234, fill="#12203C")
pen.rounded_rectangle((72, 72, 952, 952), radius=197, outline="#2D4568", width=9)
pen.line([(254, 350), (520, 350), (520, 674), (765, 674)], fill="#71ECD1", width=68)
for x, y in [(254, 350), (520, 350)]:
    pen.ellipse((x-107, y-107, x+107, y+107), fill="#71ECD1")
    pen.ellipse((x-49, y-49, x+49, y+49), fill="#12203C")
pen.polygon([(694, 518), (694, 830), (914, 674)], fill="#FFFFFF")
sizes = [(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
image.save(Path(__file__).with_name("runner.ico"), sizes=sizes)
