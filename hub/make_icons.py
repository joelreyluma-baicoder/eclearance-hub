"""Draws the two PWA icons (a white check mark on green)."""
import os

from PIL import Image, ImageDraw

os.makedirs("hub/static/icons", exist_ok=True)
for size in (192, 512):
    img = Image.new("RGB", (size, size), "#1a7f37")
    d = ImageDraw.Draw(img)
    d.line([(size * 0.22, size * 0.52), (size * 0.42, size * 0.72), (size * 0.78, size * 0.3)],
           fill="white", width=size // 10, joint="curve")
    img.save(f"hub/static/icons/icon-{size}.png")
print("Icons created")