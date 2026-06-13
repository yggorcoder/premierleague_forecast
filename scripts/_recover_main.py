"""Reconstrói main.py a partir do transcript JSONL."""
from __future__ import annotations

import json
import re
from pathlib import Path

TRANSCRIPT = Path(
    r"C:\Users\yggor\.cursor\projects\c-dev-futebol-proj\agent-transcripts"
    r"\238dc6cc-63ed-42db-8635-8eff02798899\238dc6cc-63ed-42db-8635-8eff02798899.jsonl"
)
OUT = Path(__file__).resolve().parents[1] / "main.py"

content: str | None = None
failed: list[str] = []

with TRANSCRIPT.open(encoding="utf-8") as f:
    for line in f:
        if "main.py" not in line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        blocks = obj.get("message", {}).get("content", [])
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            name = block.get("name")
            inp = block.get("input")
            if not isinstance(inp, dict):
                continue
            path = inp.get("path", "")
            if not str(path).endswith("main.py"):
                continue
            if name == "Write":
                content = inp.get("contents")
            elif name == "StrReplace" and content is not None:
                old = inp.get("old_string", "")
                new = inp.get("new_string", "")
                if old in content:
                    content = content.replace(old, new, 1)
                else:
                    failed.append(f"StrReplace miss: {old[:60]!r}")
            elif name == "ApplyPatch" and content is not None:
                patch = inp if isinstance(inp, str) else inp.get("input", "")
                if not isinstance(patch, str):
                    continue
                for m in re.finditer(
                    r"\*\*\* Update File:.*?main\.py\n@@\n(.*?)(?=\n\*\*\* End Patch|\Z)",
                    patch,
                    re.S,
                ):
                    body = m.group(1)
                    for hunk in re.split(r"\n@@\n", body):
                        old_lines: list[str] = []
                        new_lines: list[str] = []
                        for ln in hunk.splitlines():
                            if ln.startswith("-") and not ln.startswith("---"):
                                old_lines.append(ln[1:])
                            elif ln.startswith("+") and not ln.startswith("+++"):
                                new_lines.append(ln[1:])
                        if old_lines:
                            old_s = "\n".join(old_lines)
                            new_s = "\n".join(new_lines)
                            if old_s in content:
                                content = content.replace(old_s, new_s, 1)
                            else:
                                failed.append(f"Patch miss: {old_s[:60]!r}")

if not content:
    raise SystemExit("Não foi possível recuperar main.py do transcript")

OUT.write_text(content, encoding="utf-8")
print(f"Recuperado: {len(content)} chars, {content.count(chr(10))} linhas")
print(f"Patches falhos: {len(failed)}")
