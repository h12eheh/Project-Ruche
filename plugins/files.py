"""Read and write files inside the workspace folder only (it cannot escape it)."""


def _safe(root, rel):
    root = root.resolve()
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise ValueError("path escapes the workspace")
    return p


def register(api):
    root = api.workspace

    def list_dir(path="."):
        p = _safe(root, path)
        if not p.is_dir():
            return f"{path} is not a directory"
        items = sorted(p.iterdir())[:200]
        return "\n".join(f"{i.name}{'/' if i.is_dir() else ''}" for i in items) or "(empty)"

    def read_file(path):
        p = _safe(root, path)
        return p.read_text(encoding="utf-8", errors="replace")

    def write_file(path, content):
        p = _safe(root, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} chars to {path}"

    api.tool("list_dir", list_dir, "read", "List files in a workspace folder.", 'path="."')
    api.tool("read_file", read_file, "read", "Read a text file from the workspace.", "path")
    api.tool("write_file", write_file, "write", "Create or overwrite a file in the workspace.", "path, content")
