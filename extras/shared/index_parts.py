# >>> index_parts v1 >>>  (source: extras/shared/index_parts.py | python3 extras/embed.py sync)
_INDEX_PART = re.compile(r"`(INDEX/[^`\s]+\.md)`")


def index_part_refs(main):
    """One hop, using the forward-slash references emitted by the splitter."""
    return sorted({rel for rel in _INDEX_PART.findall(main)
                   if "\\" not in rel and ".." not in rel.split("/")})
# <<< index_parts v1 <<<
