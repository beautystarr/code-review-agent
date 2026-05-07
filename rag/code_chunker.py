"""Tree-sitter based code chunker.

Splits a source file into function/class/method-level chunks suitable for
embedding. Anything that isn't recognised falls back to a single
module-level chunk.

Supported languages: Python, JavaScript, TypeScript, Go.
Files in unknown languages are skipped (return []).

The chunker is *purely* a parser — it does not read or write Milvus, does
not call any LLM, and never mutates the input.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import tree_sitter as ts
import tree_sitter_go as tsgo
import tree_sitter_javascript as tsjs
import tree_sitter_python as tspy
import tree_sitter_typescript as tsts

from rag.schemas import ChunkType, CodeChunk

# Map file suffix -> (language id, language object factory).
# Factories are deferred to first use so import-time cost is small.
_SUFFIX_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
}

# Per-language node types we treat as standalone chunks. Both top-level
# definitions and nested ones (methods inside classes) get extracted.
_CHUNK_NODES: dict[str, dict[str, ChunkType]] = {
    "python": {
        "function_definition": "function",
        "class_definition": "class",
    },
    "javascript": {
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
    },
    "typescript": {
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
        "interface_declaration": "class",  # treat as class-level surface
        "abstract_class_declaration": "class",
    },
    "tsx": {
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
        "interface_declaration": "class",
        "abstract_class_declaration": "class",
    },
    "go": {
        "function_declaration": "function",
        "method_declaration": "method",
    },
}


@dataclass(frozen=True)
class _LangBundle:
    name: str
    language: ts.Language


def _build_language(lang_id: str) -> ts.Language:
    if lang_id == "python":
        return ts.Language(tspy.language())
    if lang_id == "javascript":
        return ts.Language(tsjs.language())
    if lang_id == "typescript":
        return ts.Language(tsts.language_typescript())
    if lang_id == "tsx":
        return ts.Language(tsts.language_tsx())
    if lang_id == "go":
        return ts.Language(tsgo.language())
    raise ValueError(f"unsupported language id: {lang_id}")


class CodeChunker:
    """Stateful chunker — caches Language objects across calls."""

    def __init__(self) -> None:
        self._langs: dict[str, _LangBundle] = {}

    def detect_language(self, file_path: str) -> Optional[str]:
        """Return the language id for a file path, or None if unsupported."""
        suffix = Path(file_path).suffix.lower()
        return _SUFFIX_TO_LANG.get(suffix)

    def _bundle_for(self, lang_id: str) -> _LangBundle:
        bundle = self._langs.get(lang_id)
        if bundle is None:
            bundle = _LangBundle(name=lang_id, language=_build_language(lang_id))
            self._langs[lang_id] = bundle
        return bundle

    def chunk_text(
        self, file_path: str, source: str
    ) -> list[CodeChunk]:
        """Chunk ``source`` for ``file_path``.

        Returns an empty list when the file's language is not supported,
        so the caller can simply iterate and concatenate.
        """
        lang_id = self.detect_language(file_path)
        if lang_id is None:
            return []

        bundle = self._bundle_for(lang_id)
        parser = ts.Parser(bundle.language)
        tree = parser.parse(source.encode("utf-8"))
        chunk_types = _CHUNK_NODES[lang_id]

        source_bytes = source.encode("utf-8")
        chunks: list[CodeChunk] = []

        def visit(node: ts.Node) -> None:
            mapped = chunk_types.get(node.type)
            if mapped is not None:
                start_line = node.start_point.row + 1
                end_line = node.end_point.row + 1
                content = source_bytes[node.start_byte:node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                if content.strip():
                    symbol_names = _extract_symbol_names(node, source_bytes)
                    chunk_id = f"{file_path}:{start_line}-{end_line}"
                    chunks.append(
                        CodeChunk(
                            id=chunk_id,
                            file_path=file_path,
                            start_line=start_line,
                            end_line=end_line,
                            chunk_type=mapped,
                            symbol_names=symbol_names,
                            content=content,
                        )
                    )
                # Even when the node itself is a chunk, descend so we also
                # capture nested methods inside classes (etc.).
            for child in node.children:
                visit(child)

        visit(tree.root_node)

        if not chunks:
            # Fallback: keep the whole file as one module chunk so the
            # indexer never silently drops parseable-but-empty files
            # (e.g. a script with only top-level statements).
            stripped = source.strip()
            if stripped:
                end_line = max(1, source.count("\n") + 1)
                chunks.append(
                    CodeChunk(
                        id=f"{file_path}:1-{end_line}",
                        file_path=file_path,
                        start_line=1,
                        end_line=end_line,
                        chunk_type="module",
                        symbol_names=[],
                        content=source,
                    )
                )
        return chunks

    def chunk_file(self, file_path: Path, repo_root: Path) -> list[CodeChunk]:
        """Convenience wrapper: read file from disk and chunk it.

        ``file_path`` may be absolute or relative — the stored
        ``CodeChunk.file_path`` is always the path relative to ``repo_root``
        so chunks are portable across machines.
        """
        try:
            text = file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            return []
        try:
            rel = str(file_path.resolve().relative_to(repo_root.resolve()))
        except ValueError:
            rel = str(file_path)
        return self.chunk_text(rel, text)


def _extract_symbol_names(node: ts.Node, source_bytes: bytes) -> list[str]:
    """Pull the most useful identifier(s) for a chunk node.

    Strategy: walk immediate children for an `identifier` / `type_identifier`
    field named "name". Falls back to the first identifier-typed child.
    """
    seen: list[str] = []
    name_field = node.child_by_field_name("name")
    if name_field is not None:
        text = source_bytes[name_field.start_byte:name_field.end_byte].decode(
            "utf-8", errors="replace"
        ).strip()
        if text:
            seen.append(text)

    # Go method declarations expose their receiver via 'receiver' field —
    # surface it so the BM25 layer can find "(t *T) Method".
    if not seen:
        for child in node.children:
            if child.type in {"identifier", "type_identifier", "property_identifier"}:
                text = source_bytes[child.start_byte:child.end_byte].decode(
                    "utf-8", errors="replace"
                ).strip()
                if text:
                    seen.append(text)
                    break
    return seen
