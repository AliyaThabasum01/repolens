
import ast
import io
import json
import tokenize
import unicodedata


BIDI_CONTROLS = {
    "\u061c", "\u200e", "\u200f",
    "\u202a", "\u202b", "\u202c",
    "\u202d", "\u202e",
    "\u2066", "\u2067", "\u2068", "\u2069",
}

INVISIBLE_CHARACTERS = {
    "\u200b",  # Zero-width space
    "\u200c",  # Zero-width non-joiner
    "\u200d",  # Zero-width joiner
    "\u2060",  # Word joiner
    "\u00ad",  # Soft hyphen
    "\u034f",  # Combining grapheme joiner
    "\u180e",  # Mongolian vowel separator
}


def get_script(char):
    """Return a rough script name based on Unicode character metadata."""
    if not char.isalpha():
        return None

    name = unicodedata.name(char, "")

    known_scripts = (
        "LATIN", "CYRILLIC", "GREEK", "ARMENIAN",
        "HEBREW", "ARABIC", "DEVANAGARI",
        "BENGALI", "GURMUKHI", "GUJARATI",
        "ORIYA", "TAMIL", "TELUGU", "KANNADA",
        "MALAYALAM", "THAI", "LAO", "GEORGIAN",
        "HIRAGANA", "KATAKANA", "HANGUL",
        "CJK", "ETHIOPIC", "MYANMAR",
    )

    for script in known_scripts:
        if script in name:
            return script

    return "OTHER"


def normalize_files(files):
    """
    Accept either:
    1. {"app.py": "source code"}
    2. [{"path": "app.py", "content": "source code"}]
    """
    normalized = {}

    if isinstance(files, dict):
        for path, content in files.items():
            if isinstance(content, str):
                normalized[str(path)] = content

    elif isinstance(files, list):
        for item in files:
            if (
                isinstance(item, dict)
                and isinstance(item.get("path"), str)
                and isinstance(item.get("content"), str)
            ):
                normalized[item["path"]] = item["content"]

    return normalized


def analyze_unicode_security(files):
    """Scan source files for suspicious Unicode characters and identifiers."""

    source_files = normalize_files(files)
    findings = []

    def add_finding(path, line, column, severity, issue, character, detail):
        findings.append({
            "file": path,
            "line": line,
            "column": column,
            "severity": severity,
            "issue": issue,
            "character": character,
            "codepoint": (
                f"U+{ord(character):04X}" if character else ""
            ),
            "unicode_name": (
                unicodedata.name(character, "UNKNOWN")
                if character else ""
            ),
            "detail": detail,
        })

    for path, source in source_files.items():
        lines = source.splitlines(keepends=True)

        if not lines:
            lines = [""]

        # Check individual characters.
        for line_number, line in enumerate(lines, start=1):
            for column, char in enumerate(line, start=1):
                category = unicodedata.category(char)

                if char in BIDI_CONTROLS:
                    add_finding(
                        path, line_number, column,
                        "CRITICAL", "Bidirectional control character",
                        char,
                        "This character can change the displayed order of text."
                    )

                elif char in INVISIBLE_CHARACTERS:
                    add_finding(
                        path, line_number, column,
                        "HIGH", "Invisible Unicode character",
                        char,
                        "This character may be difficult to notice in source code."
                    )

                elif category == "Cf":
                    # Allow a UTF-8 BOM only at the beginning of a file.
                    if not (char == "\ufeff" and line_number == 1 and column == 1):
                        add_finding(
                            path, line_number, column,
                            "MEDIUM", "Unicode formatting character",
                            char,
                            "A formatting character was found in the source."
                        )

                elif char.isspace() and char not in " \t\r\n":
                    add_finding(
                        path, line_number, column,
                        "MEDIUM", "Non-standard whitespace",
                        char,
                        "This whitespace may look like a normal space."
                    )

                normalized = unicodedata.normalize("NFKC", char)
                if normalized != char:
                    add_finding(
                        path, line_number, column,
                        "LOW", "Unicode normalization difference",
                        char,
                        f"NFKC normalization changes this character to {normalized!r}."
                    )

        # Tokenize Python identifiers to check mixed scripts.
        try:
            tokens = tokenize.generate_tokens(io.StringIO(source).readline)

            for token in tokens:
                if token.type != tokenize.NAME:
                    continue

                identifier = token.string
                scripts = {
                    get_script(char)
                    for char in identifier
                    if get_script(char) is not None
                }

                if len(scripts) > 1:
                    add_finding(
                        path,
                        token.start[0],
                        token.start[1] + 1,
                        "HIGH",
                        "Mixed-script identifier",
                        "",
                        f"Identifier {identifier!r} contains multiple scripts: "
                        f"{', '.join(sorted(scripts))}."
                    )

                normalized = unicodedata.normalize("NFKC", identifier)
                if normalized != identifier:
                    add_finding(
                        path,
                        token.start[0],
                        token.start[1] + 1,
                        "MEDIUM",
                        "Non-normalized identifier",
                        "",
                        f"Identifier {identifier!r} changes under NFKC "
                        f"normalization to {normalized!r}."
                    )

        except (tokenize.TokenError, IndentationError, SyntaxError):
            pass

    findings.sort(
        key=lambda item: (
            {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}.get(
                item["severity"], 4
            ),
            item["file"],
            item["line"],
            item["column"],
        )
    )

    counts = {
        level: sum(1 for item in findings if item["severity"] == level)
        for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
    }

    return {
        "files_scanned": len(source_files),
        "total_findings": len(findings),
        "severity_counts": counts,
        "findings": findings,
    }


def print_report(report):
    print("\n========== UNICODE SECURITY REPORT ==========")
    print("Files scanned:", report["files_scanned"])
    print("Total findings:", report["total_findings"])

    for severity, count in report["severity_counts"].items():
        print(f"{severity}: {count}")

    if not report["findings"]:
        print("\nNo suspicious Unicode patterns detected.")
        return

    print("\n---------- FINDINGS ----------")

    for item in report["findings"]:
        print(f"\n[{item['severity']}] {item['issue']}")
        print(f"File: {item['file']}")
        print(f"Location: Line {item['line']}, Column {item['column']}")

        if item["character"]:
            print(
                f"Character: {item['character']!r} "
                f"({item['codepoint']})"
            )
            print("Unicode name:", item["unicode_name"])

        print("Details:", item["detail"])


def export_json(report, output_file="unicode_security_report.json"):
    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print(f"\nJSON report saved to: {output_file}")


if __name__ == "__main__":
    sample_files = {
        "example.py": (
            "username = 'admin'\n"
            "password = 'test'\n"
            "message = 'hello\u200bworld'\n"
        )
    }

    report = analyze_unicode_security(sample_files)
    print_report(report)
    export_json(report)
