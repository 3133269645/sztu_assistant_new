from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def create_demo_images(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, color in enumerate(["#DDEEFF", "#FFE4CC"], start=1):
        path = output_dir / f"demo_{index}.png"
        image = Image.new("RGB", (800, 600), color)
        draw = ImageDraw.Draw(image)
        draw.text((40, 40), f"Demo image {index}", fill="#222222")
        image.save(path)
        paths.append(path)
    return paths
