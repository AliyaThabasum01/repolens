
"""
RepoLens - Python Recursion Analyzer

Detects direct and indirect recursion in Python functions.
Checks for simple signs of a possible stopping condition.

Static analysis only. Does not execute repository code.
"""

import ast
import sys
from pathlib import Path


class FunctionInfo:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.calls = set()
        self.has_conditional = False


class RecursionVisitor(ast.NodeVisitor):
    def __init__(self):
        self.functions = {}
        self.function_stack = []

    def visit_FunctionDef(self, node):
        name = node.name

        # Analyze each function independently.
        info = FunctionInfo(name, node.lineno)
        self.functions[name] = info

        self.function_stack.append(info)

        for statement in node.body:
            self.visit(statement)

        self.function_stack.pop()

    def visit_AsyncFunctionDef(self, node):
        self.visit_FunctionDef(node)

    def visit_Call(self, node):
        if self.function_stack:
            if isinstance(node.func, ast.Name):
                self.function_stack[-1].calls.add(node.func.id)

        self.generic_visit(node)

    def visit_If(self, node):
        if self.function_stack:
            self.function_stack[-1].has_conditional = True

        self.generic_visit(node)

    def visit_Match(self, node):
        if self.function_stack:
            self.function_stack[-1].has_conditional = True

        self.generic_visit(node)


def find_recursive_functions(functions):
    """Find direct and indirect recursion using strongly connected components."""

    graph = {
        name: {
            called for called in info.calls
            if called in functions
        }
        for name, info in functions.items()
    }

    index = 0
    stack = []
    on_stack = set()
    indexes = {}
    low_links = {}
    recursive_groups = []

    def strong_connect(name):
        nonlocal index

        indexes[name] = index
        low_links[name] = index
        index += 1

        stack.append(name)
        on_stack.add(name)

        for neighbor in graph[name]:
            if neighbor not in indexes:
                strong_connect(neighbor)
                low_links[name] = min(
                    low_links[name],
                    low_links[neighbor]
                )
            elif neighbor in on_stack:
                low_links[name] = min(
                    low_links[name],
                    indexes[neighbor]
                )

        if low_links[name] == indexes[name]:
            component = []

            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)

                if member == name:
                    break

            # A component is recursive if it has multiple functions
            # or a function calls itself.
            if len(component) > 1 or name in graph[name]:
                recursive_groups.append(component)

    for name in graph:
        if name not in indexes:
            strong_connect(name)

    return recursive_groups


def analyze_source(source_code, filename="<string>"):
    """Analyze one Python source file."""

    try:
        tree = ast.parse(source_code)
    except SyntaxError as error:
        return {
            "filename": filename,
            "status": "Syntax Error",
            "total_issues": 0,
            "recursive_functions": [],
            "findings": [],
            "error": str(error),
        }

    visitor = RecursionVisitor()
    visitor.visit(tree)

    groups = find_recursive_functions(visitor.functions)
    recursive_names = {
        name for group in groups for name in group
    }

    findings = []

    for group in groups:
        for name in group:
            info = visitor.functions[name]

            if len(group) == 1:
                recursion_type = "Direct recursion"
            else:
                recursion_type = "Indirect recursion"

            findings.append({
                "function": name,
                "line": info.line,
                "type": recursion_type,
                "group": group,
                "has_conditional": info.has_conditional,
                "issue": (
                    "No obvious conditional stopping condition detected."
                    if not info.has_conditional
                    else "Recursive function detected; review its stopping condition."
                ),
                "recommendation": (
                    "Check that every recursive execution can eventually stop."
                ),
            })

    return {
        "filename": filename,
        "status": "Analyzed",
        "total_recursive_functions": len(recursive_names),
        "total_issues": sum(
            1 for item in findings if not item["has_conditional"]
        ),
        "recursive_functions": sorted(recursive_names),
        "findings": findings,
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
        "analyzer": "Python Recursion Analyzer",
        "files_scanned": len(reports),
        "total_recursive_functions": sum(
            report.get("total_recursive_functions", 0)
            for report in reports
        ),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Display a readable analysis report."""

    print("\n=== RepoLens Recursion Analysis ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(
        "Recursive functions found:",
        report["total_recursive_functions"]
    )
    print("Potential issues:", report["total_issues"])

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No recursive functions detected.")
            continue

        for finding in file_report["findings"]:
            print(
                f"\n  Function: {finding['function']} "
                f"(Line {finding['line']})"
            )
            print(f"  Type: {finding['type']}")
            print(f"  Group: {', '.join(finding['group'])}")
            print(f"  Review: {finding['issue']}")
            print(f"  Recommendation: {finding['recommendation']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python recursion_analyzer.py <python_file>")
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
