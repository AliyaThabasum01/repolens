
"""
RepoLens - Python Resource Management Analyzer

Detects common resource-management risks:
- File handles opened without a context manager
- Database connections without visible cleanup
- Network responses without visible cleanup
- Lock acquisition without visible release

Static analysis only. Does not execute repository code.
"""

import ast
import sys
from pathlib import Path


RESOURCE_CREATORS = {
    "open",
    "connect",
    "urlopen",
    "create_connection",
}

CLEANUP_METHODS = {
    "close",
    "release",
    "disconnect",
}

RESOURCE_KEYWORDS = (
    "file",
    "connection",
    "conn",
    "cursor",
    "response",
    "socket",
    "lock",
)


def get_name(node):
    """Return a dotted function or variable name."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return ""


class ResourceVisitor(ast.NodeVisitor):
    def __init__(self):
        self.findings = []
        self.with_resources = set()
        self.current_function = None

    def add_finding(self, node, resource, issue, recommendation):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "resource": resource,
            "issue": issue,
            "recommendation": recommendation,
        })

    def visit_FunctionDef(self, node):
        previous = self.current_function
        self.current_function = node.name

        for statement in node.body:
            self.visit(statement)

        self.current_function = previous

    def visit_AsyncFunctionDef(self, node):
        self.visit_FunctionDef(node)

    def visit_With(self, node):
        for item in node.items:
            expression = item.context_expr
            if isinstance(item.optional_vars, ast.Name):
                self.with_resources.add(item.optional_vars.id)

            if isinstance(expression, ast.Call):
                if get_name(expression.func).split(".")[-1] in RESOURCE_CREATORS:
                    if isinstance(item.optional_vars, ast.Name):
                        self.with_resources.add(item.optional_vars.id)

        self.generic_visit(node)

    def visit_AsyncWith(self, node):
        self.visit_With(node)

    def visit_Assign(self, node):
        if isinstance(node.value, ast.Call):
            creator = get_name(node.value.func).split(".")[-1]

            if creator in RESOURCE_CREATORS:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        if target.id not in self.with_resources:
                            self.add_finding(
                                node,
                                target.id,
                                f"Resource created using {creator}() outside a context manager.",
                                "Use a context manager or ensure cleanup in a finally block.",
                            )

        self.generic_visit(node)

    def visit_Call(self, node):
        call_name = get_name(node.func)
        method = call_name.split(".")[-1]

        if method in CLEANUP_METHODS:
            parent = node.func.value if isinstance(node.func, ast.Attribute) else None

            if isinstance(parent, ast.Name):
                self.with_resources.add(parent.id)

        if method == "acquire":
            parent = node.func.value if isinstance(node.func, ast.Attribute) else None

            if isinstance(parent, ast.Name):
                self.add_finding(
                    node,
                    parent.id,
                    "Lock acquired; verify that release is guaranteed.",
                    "Use a lock context manager such as 'with lock:'.",
                )

        self.generic_visit(node)


def analyze_source(source_code, filename="<string>"):
    """Analyze one Python source file."""

    try:
        tree = ast.parse(source_code)
    except SyntaxError as error:
        return {
            "filename": filename,
            "status": "Syntax Error",
            "total_issues": 0,
            "findings": [],
            "error": str(error),
        }

    visitor = ResourceVisitor()
    visitor.visit(tree)

    # Keep only unique findings.
    unique = []
    seen = set()

    for finding in visitor.findings:
        key = (
            finding["line"],
            finding["resource"],
            finding["issue"],
        )

        if key not in seen:
            seen.add(key)
            unique.append(finding)

    return {
        "filename": filename,
        "status": "Analyzed",
        "total_issues": len(unique),
        "findings": unique,
    }


def analyze_files(files):
    """Analyze a dictionary of {filename: source_code}."""

    reports = []

    for filename, source_code in files.items():
        if not filename.endswith(".py"):
            continue

        if not isinstance(source_code, str):
            continue

        reports.append(analyze_source(source_code, filename))

    return {
        "analyzer": "Python Resource Management Analyzer",
        "files_scanned": len(reports),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Print a readable report."""

    print("\n=== RepoLens Resource Management Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No configured resource issues detected.")
            continue

        for finding in file_report["findings"]:
            print(
                f"\n  Line {finding['line']} | "
                f"Resource: {finding['resource']}"
            )
            print(f"  Issue: {finding['issue']}")
            print(f"  Fix: {finding['recommendation']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python resource_analyzer.py <python_file>")
        raise SystemExit(1)

    file_path = Path(sys.argv[1])

    if not file_path.is_file():
        print("Error: File not found.")
        raise SystemExit(1)

    try:
        source = file_path.read_text(encoding="utf-8")
        report = analyze_files({file_path.name: source})
        print_report(report)
    except OSError as error:
        print(f"Could not read file: {error}")
        raise SystemExit(1)
