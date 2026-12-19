"""Tool groups shared by the scheduler and document engine."""

OFFICE = {
    "word-to-pdf": ("word/document.xml", ".docx"),
    "excel-to-pdf": ("xl/workbook.xml", ".xlsx"),
    "powerpoint-to-pdf": ("ppt/presentation.xml", ".pptx"),
}
OVERLAYS = {"edit-pdf", "add-watermark", "page-numbers", "sign-pdf"}
CHAIN = {
    "merge-pdf",
    "compress-pdf",
    "remove-pages",
    "extract-pages",
    "organize-pdf",
    "rotate-pdf",
    "add-watermark",
    "page-numbers",
    "protect-pdf",
    "crop-pdf",
    "repair-pdf",
}
AI = {
    "ai-pdf-summarizer",
    "ai-pdf-translator",
    "ai-chat-with-pdf",
    "ai-data-extraction",
    "ai-smart-split",
    "ai-smart-redaction",
}
