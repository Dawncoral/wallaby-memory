# >>> document_fields v1 >>>  (source: extras/shared/document_fields.py | python3 extras/embed.py sync)
# Shared by writers and history readers. Only regular, single files qualify.
_DOC_TYPES = frozenset((".md", ".mdx", ".markdown", ".rst", ".txt", ".html", ".pdf", ".docx", ".pptx", ".xlsx", ".pages"))
_DOC_SOURCES = ("reported", "reported_env", "host_env", "mcp_meta")
_DOC_EVENT = "doc_generation"
_MODEL_FIELDS = ("model", "model_source", "reasoning_effort", "effort_source")


def generation_fields(model, source, effort):
    return dict(model=model, model_source=source, reasoning_effort=effort, effort_source=source if effort else None)
# <<< document_fields v1 <<<
