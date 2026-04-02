from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
SKILL_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from tool import generate_pdf  # noqa: E402
from script.test_assets import create_demo_images  # noqa: E402


BASE_DIR = Path(__file__).resolve().parent
ASSET_DIR = BASE_DIR / "generated_assets"


def _read_pdf_page_count(pdf_path: Path) -> int:
    content = pdf_path.read_bytes()
    matches = re.findall(rb"/Type\s*/Page\b", content)
    return len(matches)


def main() -> None:
    image_paths = [str(path) for path in create_demo_images(ASSET_DIR)]
    cases = [
        {
            "name": "text_cn",
            "kwargs": {
                "input_type": "text",
                "content": "你好，世界。\n这是一个最小中文 PDF 示例。",
                "output_filename": "text_cn_example.pdf",
                "title": "Chinese Text Example",
            },
        },
        {
            "name": "markdown_basic",
            "kwargs": {
                "input_type": "markdown",
                "content": "# Title\n\n- item 1\n- 项目 2\n\n**Bold text**",
                "output_filename": "markdown_example.pdf",
                "page_size": "Letter",
            },
        },
        {
            "name": "html_basic",
            "kwargs": {
                "input_type": "html",
                "content": "<h1>HTML Demo</h1><p>Paragraph with <b>bold</b> text.</p><ul><li>One</li><li>Two</li></ul>",
                "output_filename": "html_example.pdf",
                "orientation": "landscape",
            },
        },
        {
            "name": "images_merge",
            "kwargs": {
                "input_type": "images",
                "image_paths": image_paths,
                "output_filename": "images_example.pdf",
            },
            "assertion": "page_count_matches_images",
        },
        {
            "name": "invalid_empty",
            "kwargs": {
                "input_type": "text",
                "content": "   ",
            },
        },
    ]

    results = []
    for case in cases:
        result = generate_pdf(**case["kwargs"])
        record = {"name": case["name"], "result": result}
        if case.get("assertion") == "page_count_matches_images" and result.get("status") == "success":
            pdf_path = SKILL_DIR / result["relative_path"]
            page_count = _read_pdf_page_count(pdf_path)
            record["page_count"] = page_count
            record["expected_page_count"] = len(image_paths)
            record["page_count_ok"] = page_count == len(image_paths)
        results.append(record)

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
