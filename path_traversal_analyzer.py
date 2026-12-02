
"""
RepoLens - Python Path Traversal Analyzer
Detects possible unsafe use of user-controlled file paths.

Static analysis only. It does not execute repository code.
"""

import ast
from pathlib import Path


SOURCE_MARKERS = (
    "request.args",
    "request.form",
    "request.values",
    "request.json",
    "request.files",
    "input(",
    "sys.argv",
)

FILE_SINKS = {
    "open",
    "os.open",
    "send_file",
    "path.open",
    "read_text",
    "write_text",
    "read_bytes",
    "write_bytes",
    "unlink",
    "rmdir",
    "mkdir",
    "rename",
    "replace",
}

VALIDATION_MARKERS = (
    "resolve",
    "commonpath",
    "is_relative_to",
    "secure_filename",
)


def get_call_name(node):
    """Return a readable name for a function call."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return ""


class PathTraversalVisitor(ast.NodeVisitor):
    def __init__(self):
        self.tainted_names = set()
        self.findings = []
        self.validation_found = False

    def expression_is_tainted(self, node):
        """Check whether an expression contains user-controlled data."""
        if node is None:
            return False

        if isinstance(node, ast.Name):
            return node.id in self.tainted_names

        if isinstance(node, ast.Constant):
            return False

        if isinstance(node, ast.Call):
            call_name = get_call_name(node.func).lower()

            if any(marker in call_name for marker in SOURCE_MARKERS):
                return True

            return (
                self.expression_is_tainted(node.func)
                or any(
                    self.expression_is_tainted(arg)
                    for arg in node.args
                )
                or any(
                    self.expression_is_tainted(keyword.value)
                    for keyword in node.keywords
                )
            )

        if isinstance(node, ast.Attribute):
            full_name = get_call_name(node).lower()
            if any(marker in full_name for marker in SOURCE_MARKERS):
                return True
            return self.expression_is_tainted(node.value)

        if isinstance(node, (ast.BinOp, ast.JoinedStr, ast.FormattedValue)):
            return any(
                self.expression_is_tainted(child)
                for child in ast.iter_child_nodes(node)
            )

        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return any(
                self.expression_is_tainted(item)
                for item in node.elts
            )

        if isinstance(node, ast.Dict):
            return any(
                self.expression_is_tainted(item)
                for item in list(node.keys) + list(node.values)
                if item is not None
            )

        return any(
            self.expression_is_tainted(child)
            for child in ast.iter_child_nodes(node)
            if not isinstance(child, ast.expr_context)
        )

    def add_finding(self, node, call_name):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "call": call_name,
            "severity": "High",
            "issue": "User-controlled data may reach a file operation.",
            "recommendation": (
                "Resolve the path and verify it stays inside the "
                "allowed directory before accessing the file."
            ),
        })

    def visit_Assign(self, node):
        is_tainted = self.expression_is_tainted(node.value)

        for target in node.targets:
            if isinstance(target, ast.Name):
                if is_tainted:
                    self.tainted_names.add(target.id)
                else:
                    self.tainted_names.discard(target.id)

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name):
            if self.expression_is_tainted(node.value):
                self.tainted_names.add(node.target.id)
            else:
                self.tainted_names.discard(node.target.id)

        self.generic_visit(node)

    def visit_NamedExpr(self, node):
        if isinstance(node.target, ast.Name):
            if self.expression_is_tainted(node.value):
                self.tainted_names.add(node.target.id)

        self.generic_visit(node)

    def visit_Call(self, node):
        call_name = get_call_name(node.func).lower()

        if any(marker in call_name for marker in VALIDATION_MARKERS):
            self.validation_found = True

        is_file_sink = (
            call_name in FILE_SINKS
            or call_name.endswith(".open")
            or call_name.endswith(".read_text")
            or call_name.endswith(".write_text")
            or call_name.endswith(".read_bytes")
            or call_name.endswith(".write_bytes")
        )

        if is_file_sink:
            arguments = list(node.args) + [
                keyword.value for keyword in node.keywords
            ]

            if any(self.expression_is_tainted(arg) for arg in arguments):
                self.add_finding(node, call_name)

        self.generic_visit(node)


def analyze_source(source_code, filename="<string>"):
    """Analyze Python source code for possible path traversal."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError as error:
        return {
            "filename": filename,
            "status": "Syntax Error",
            "findings": [],
            "total_issues": 0,
            "validation_found": False,
            "error": str(error),
        }

    visitor = PathTraversalVisitor()
    visitor.visit(tree)

    return {
        "filename": filename,
        "status": "Analyzed",
        "findings": visitor.findings,
        "total_issues": len(visitor.findings),
        "validation_found": visitor.validation_found,
    }


def analyze_files(files):
    """
    Analyze a dictionary of {filename: source_code}.
    Returns a combined report.
    """
    reports = []

    for filename, source_code in files.items():
        if not filename.endswith(".py"):
            continue

        if not isinstance(source_code, str):
            continue

        reports.append(analyze_source(source_code, filename))

    total = sum(report["total_issues"] for report in reports)

    return {
        "analyzer": "Python Path Traversal Analyzer",
        "files_scanned": len(reports),
        "total_issues": total,
        "reports": reports,
    }


def print_report(report):
    """Print a readable report."""
    print("\n=== RepoLens Path Traversal Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No potential path traversal issue detected.")
            continue

        for finding in file_report["findings"]:
            print(
                f"  Line {finding['line']} | "
                f"{finding['severity']} | {finding['call']}"
            )
            print(f"  Issue: {finding['issue']}")
            print(f"  Fix: {finding['recommendation']}")

        if file_report["validation_found"]:
            print("  Note: A path-validation-related method was found.")
            print("  Manually verify that it protects this file operation.")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python path_traversal_analyzer.py <python_file>")
        raise SystemExit(1)

    file_path = Path(sys.argv[1])

    if not file_path.is_file():
        print("Error: File not found.")
        raise SystemExit(1)

    try:
        source = file_path.read_text(encoding="utf-8")
        result = analyze_files({file_path.name: source})
        print_report(result)
    except OSError as error:
        print(f"Could not read file: {error}")
