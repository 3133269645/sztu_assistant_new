name = "pdf_maker_skill"
description = "Generate PDF files from text, markdown, html, or images with basic page layout options."


def return_prompt() -> str:
    return (
        "You are using the pdf_maker_skill. "
        "Use the generate_pdf tool to create PDF files from text, markdown, html, or images. "
        "Provide input_type and the matching content fields. "
        "Supported page_size: A4, Letter. Supported orientation: portrait, landscape. "
        "For images, provide one or more existing image_paths. "
        "The tool returns structured status, run_id, run_dir, file paths, and final_report_path."
    )
