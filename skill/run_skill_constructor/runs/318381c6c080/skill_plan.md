# skill_plan.md

## 1. Requirement response summary

This plan responds to `requirement.md` and proposes a **new reusable Skill** under `skill/pdf_maker_skill/`, following `skill/skill_standard.md`.

Requested target:
- Build a new Skill named **pdf_maker_skill**;
- Support generating PDF from **plain text / Markdown / HTML / one or more images**;
- Support basic layout options: **page size, orientation, margins**;
- Support custom output filename;
- Return generated file path (relative path and/or accessible path);
- Include basic tests and complete downstream delivery for development, testing, code audit, and final report.

## 2. Reuse vs new-build analysis

### Existing skills checked
- Existing business Skill found: `skill/browser_automation/`
- It is a browser-oriented automation Skill and does **not** cover PDF generation as a reusable general-purpose document creation capability.

### Conclusion
- **Cannot be directly reused to satisfy this requirement.**
- **Need to create a new Skill**: `skill/pdf_maker_skill/`

## 3. Planned Skill positioning

### Skill directory name
- `pdf_maker_skill`

### use_manual planned fields
- `name`: `pdf_maker_skill`
- `description`: concise English description, e.g. `Generate PDF files from text, markdown, html, or images with basic page layout options.`
- User-facing default wording should stay primarily in English, while allowing Chinese content/examples in inputs and docs.

### Main user value
Provide a single reusable PDF generation entry for common content sources, with low deployment complexity and basic formatting controls.

## 4. Scope definition

### In scope
1. Plain text to PDF
2. Markdown to PDF
3. HTML to PDF
4. Single image or multiple images to one PDF
5. Page setup:
   - `page_size`: `A4` / `Letter`
   - `orientation`: `portrait` / `landscape`
   - `margin`: basic configurable margin(s)
6. Custom output filename
7. Return generated file location
8. Basic validation and friendly error messages
9. Basic test samples
10. A minimal Chinese example such as generating a PDF from a short Chinese text

### Out of scope for this version
To keep deployment simple and robust, the first implementation should **not** target advanced publishing features such as:
- complex CSS fidelity comparable to Chromium print engine,
- headers/footers with templates,
- tables of contents,
- embedded fonts package management beyond basic available-font fallback,
- password/encryption/signing,
- OCR/image text extraction,
- editable PDF forms.

These may be listed as known limitations or future enhancements.

## 5. Recommended implementation direction

### Priority: easy deployment in current environment
Prefer a Python-native solution with fewer external runtime dependencies.

### Recommended technical route
Development should prioritize a stack similar to:
- **ReportLab** for direct PDF generation from plain text and images;
- **Markdown** library to convert Markdown into HTML fragments if needed;
- HTML rendering should use a solution that is relatively easy to deploy in the current environment. Preferred strategy:
  1. First choice: a Python library path that does not strongly depend on a separately installed browser/service;
  2. If HTML-to-PDF full rendering fidelity is difficult, development may implement a **basic supported HTML subset** approach and clearly document limitations.

### Product guidance on implementation tradeoff
Because the requirement explicitly says “优先采用当前环境易部署方案”, product preference is:
- **stability and deployability first**,
- **full HTML/CSS fidelity second**.

Therefore, if needed, the developer may choose a practical compromise:
- support simple/common HTML content reliably,
- document unsupported advanced HTML/CSS features in final report.

## 6. Suggested interface design

Recommend exposing **one main tool entry** for Master to call, instead of many fragmented public tools.

### Planned public tool entry in `tool.py`
- `generate_pdf`

`tool.py` should remain a thin wrapper only: parameter parsing, calling `script/` implementation, returning structured result.

### Suggested input schema

```json
{
  "input_type": "text | markdown | html | images",
  "content": "string, required for text/markdown/html",
  "image_paths": ["string"],
  "output_filename": "string",
  "output_subdir": "string",
  "page_size": "A4 | Letter",
  "orientation": "portrait | landscape",
  "margin": 20,
  "margins": {
    "top": 20,
    "right": 20,
    "bottom": 20,
    "left": 20
  },
  "title": "string",
  "encoding": "utf-8"
}
```

### Input rules
- `input_type` required.
- For `text`, `markdown`, `html`: `content` is required and must not be empty after trim.
- For `images`: `image_paths` is required and must contain at least one valid existing path.
- `output_filename` optional; if omitted, implementation may auto-generate a safe filename.
- `margin` and `margins` should not conflict; if both provided, `margins` takes precedence.
- `page_size` default can be `A4`.
- `orientation` default can be `portrait`.

### Suggested output schema

```json
{
  "status": "success | error",
  "message": "string",
  "run_id": "string",
  "run_dir": "string",
  "relative_path": "string",
  "file_path": "string",
  "accessible_path": "string | null",
  "input_type": "string",
  "output_filename": "string"
}
```

### Error response expectations
Friendly, direct, actionable messages, for example:
- empty content,
- unsupported `input_type`,
- missing image list,
- image file not found,
- unsupported page option value,
- PDF generation failure with simplified reason.

## 7. Directory and module planning

Must follow the project standard: `tool.py` contains only thin entry logic and registration; all implementation goes under `script/`.

### Planned directory structure

```text
skill/pdf_maker_skill/
  use_manual.py
  tool.py
  config.jsonl              # optional if default config is needed
  requirements.txt          # optional but recommended if third-party deps are used
  script/
    __init__.py
    pdf_service.py
    validators.py
    layout_options.py
    render_text.py
    render_markdown.py
    render_html.py
    render_images.py
    file_manager.py
```

### Module responsibilities
- `script/pdf_service.py`
  - main orchestration
  - route by `input_type`
  - coordinate validation, layout normalization, output path creation, and final result building
- `script/validators.py`
  - validate input payload
  - verify content non-empty
  - verify image paths exist
  - validate page size/orientation/margin parameters
- `script/layout_options.py`
  - map `A4/Letter`, portrait/landscape, normalize margin settings
- `script/render_text.py`
  - plain text to PDF implementation
- `script/render_markdown.py`
  - markdown preprocessing / conversion, then render to PDF
- `script/render_html.py`
  - HTML rendering path for supported implementation approach
- `script/render_images.py`
  - merge one or more images into a PDF
- `script/file_manager.py`
  - output directory creation
  - safe filename handling
  - relative path formatting

## 8. Public tool design details

### `tool.py` planned content
- `SKILL_ID = "pdf_maker_skill"`
- OpenAI-style `tool_description` / `TOOLS` with one function: `generate_pdf`
- `FUNCTION_REGISTRY = {"generate_pdf": generate_pdf}`
- thin function `generate_pdf(...)` which delegates into `script.pdf_service`

### Why single-entry design
- Easier for Master orchestration
- Cleaner long-term compatibility
- The `input_type` field naturally covers multiple content sources
- Reduces public API fragmentation

## 9. Validation and compatibility requirements

### Friendly validation
Development should implement user-friendly checks for:
- blank string inputs,
- unsupported input type,
- invalid page size,
- invalid orientation,
- malformed margins,
- missing or non-existent image paths,
- unsafe output filename handling if needed.

### Chinese compatibility
Because the requirement says “尽量兼容中文内容”, development should:
- choose rendering/font strategy that can display common Chinese text as much as current environment allows;
- if Chinese font availability depends on local environment, document this clearly in test report and final report.

Product note: Chinese compatibility is a **high-priority expectation**, but exact rendering quality may still depend on installed fonts. This should be explicitly tested and documented.

## 10. Output path planning

The result must include generated file location information.

Recommended behavior:
- save outputs under a predictable subdirectory inside this Skill, for example `skill/pdf_maker_skill/artifacts/` or another implementation-safe path under the Skill scope;
- return at minimum:
  - `relative_path`
  - absolute/internal `file_path`
- if the framework has a directly accessible URL/path convention, also return `accessible_path`; otherwise return `null` and explain.

## 11. Example requirement

The requirement asks that, if feasible, provide a minimal example: generate a PDF from a short Chinese text.

Plan for development/testing docs:
- include one minimal invocation example such as:
  - `input_type = "text"`
  - `content = "你好，这是一段用于生成 PDF 的中文测试文本。"`
  - `output_filename = "hello_cn.pdf"`

This can appear in examples/tests/report, without overcomplicating public API.

## 12. Testing plan and acceptance points

### Basic test samples required
At minimum, downstream development/testing should cover:
1. text to PDF success
2. markdown to PDF success
3. html to PDF success (for supported subset/implementation path)
4. single image to PDF success
5. multiple images to PDF success
6. invalid empty content failure
7. invalid unsupported `input_type` failure
8. missing image path failure
9. custom page options applied without error
10. Chinese text sample generation

### Acceptance criteria
This requirement should be considered accepted when:
- a new Skill exists at `skill/pdf_maker_skill/`;
- it contains `use_manual.py`, `tool.py`, and `script/` per standard;
- public tool can generate PDF for all four requested source types;
- layout options are accepted and validated;
- custom filename works;
- result returns path fields and required status info;
- basic error handling is friendly;
- tests show expected pass/fail behavior;
- final report summarizes capability scope, interface, implementation, test results, and known limitations.

## 13. Dependency planning

If third-party libraries are needed, development should create `requirements.txt` in the Skill directory and install using the same Python interpreter as Web/Master, per project standard.

Product recommendation:
- keep dependencies minimal;
- prefer mature and portable libraries;
- avoid requiring heavyweight external desktop/browser services unless absolutely necessary.

## 14. Default assumptions

To reduce back-and-forth, this plan adopts the following defaults unless implementation constraints force an adjustment:
- default `page_size` = `A4`
- default `orientation` = `portrait`
- default margin = uniform margin if only one numeric margin is provided
- output filename is auto-generated when absent
- HTML support can be implemented with practical limitations if necessary, but must be documented clearly
- `accessible_path` may be nullable if no stable serving route exists in current environment

## 15. Handoff notes to developer

1. Strictly follow `skill/skill_standard.md`.
2. Do not place business logic in `tool.py`; keep implementation in `script/`.
3. Prefer one public function `generate_pdf`.
4. Optimize for deployability, not perfect browser-grade HTML rendering.
5. Add minimal examples/tests and verify Chinese text path.
6. Final outputs should be compatible with later reporting needs, including `run_id`, `run_dir`, `final_report_path`, and `status` in the overall run-level reporting chain.

## 16. Expected deliverables across the full pipeline

Downstream stages should produce and/or confirm:
- Skill implementation under `skill/pdf_maker_skill/`
- test evidence in acceptance-related report(s)
- code audit conclusion in `code_audit_report.md`
- final summary in `final_skill_report.md`

This product plan is ready for development handoff.
