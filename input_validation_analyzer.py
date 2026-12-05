
"""
RepoLens - Python Input Validation Analyzer

Detects potentially unsafe handling of raw user input:
- Numeric conversions without visible exception handling
- Raw input passed to eval() or exec()
- Raw input used in file-opening operations

Static analysis only. Does not execute repository code.
"""

import ast
import sys
from pathlib import Path


NUMERIC_CONVERSIONS = {"int", "float"}
DANGEROUS_FUNCTIONS = {"eval", "exec"}
FILE_FUNCTIONS = {"open"}

INPUT_METHODS = {
    "input",
}

VALIDATION_METHODS = {
    "isdigit",
    "isnumeric",
    "isdecimal",
    "isalpha",
    "isalnum",
}


def get_name(node):
    """Return a readable name for an AST expression."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return ""


def contains_input(node):
    """Check whether an expression contains input()."""
    if node is None:
        return False

    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if get_name(child.func) in INPUT_METHODS:
                return True

    return False


class InputValidationVisitor(ast.NodeVisitor):
    def __init__(self):
        self.findings = []
        self.raw_input_variables = set()
        self.try_depth = 0
        self.validation_depth = 0

    def add_finding(self, node, severity, issue, recommendation):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "severity": severity,
            "issue": issue,
            "recommendation": recommendation,
        })

    def is_raw_input(self, node):
        """Check whether an expression contains unvalidated input."""
        if node is None:
            return False

        if isinstance(node, ast.Name):
            return node.id in self.raw_input_variables

        if isinstance(node, ast.Call):
            name = get_name(node.func)

            if name in INPUT_METHODS:
                return True

        return any(
            self.is_raw_input(child)
            for child in ast.iter_child_nodes(node)
            if isinstance(child, ast.expr)
        )

    def visit_Assign(self, node):
        is_raw = self.is_raw_input(node.value)

        # A successful numeric conversion changes the value's type,
        # but the conversion itself may still raise ValueError.
        if (
            isinstance(node.value, ast.Call)
            and get_name(node.value.func) in NUMERIC_CONVERSIONS
        ):
            is_raw = False

        for target in node.targets:
            if isinstance(target, ast.Name):
                if is_raw:
                    self.raw_input_variables.add(target.id)
                else:
                    self.raw_input_variables.discard(target.id)

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name):
            is_raw = self.is_raw_input(node.value)

            if (
                isinstance(node.value, ast.Call)
                and get_name(node.value.func) in NUMERIC_CONVERSIONS
            ):
                is_raw = False

            if is_raw:
                self.raw_input_variables.add(node.target.id)
            else:
                self.raw_input_variables.discard(node.target.id)

        self.generic_visit(node)

    def visit_Try(self, node):
        self.try_depth += 1
        self.generic_visit(node)
        self.try_depth -= 1

    def visit_If(self, node):
        # Recognize simple validation methods inside conditions.
        validation_found = any(
            isinstance(child, ast.Call)
            and get_name(child.func).split(".")[-1] in VALIDATION_METHODS
            for child in ast.walk(node.test)
        )

        if validation_found:
            self.validation_depth += 1
            for statement in node.body:
                self.visit(statement)
            self.validation_depth -= 1

            for statement in node.orelse:
                self.visit(statement)
        else:
            self.generic_visit(node)

    def visit_Call(self, node):
        function_name = get_name(node.func)
        short_name = function_name.split(".")[-1]

        # Numeric conversion of raw input can raise ValueError.
        if (
            short_name in NUMERIC_CONVERSIONS
            and node.args
            and self.is_raw_input(node.args[0])
            and self.try_depth == 0
        ):
            self.add_finding(
                node,
                "Medium",
                f"{short_name}() converts user input without visible try/except handling.",
                "Handle invalid input with try/except ValueError and show a useful message.",
            )

        # Raw input passed to eval or exec.
        if (
            short_name in DANGEROUS_FUNCTIONS
            and node.args
            and self.is_raw_input(node.args[0])
        ):
            self.add_finding(
                node,
                "High",
                f"Raw user input is passed to {short_name}().",
                "Avoid evaluating user-provided code. Use a safe parser or explicit allowed operations.",
            )

        # Raw input used directly as a file path.
        if (
            short_name in FILE_FUNCTIONS
            and node.args
            and self.is_raw_input(node.args[0])
        ):
            self.add_finding(
                node,
                "High",
                "Raw user input is used directly as a file path.",
                "Validate the filename and restrict file access to an approved directory.",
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

    visitor = InputValidationVisitor()
    visitor.visit(tree)

    return {
        "filename": filename,
        "status": "Analyzed",
        "total_issues": len(visitor.findings),
        "findings": visitor.findings,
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
        "analyzer": "Python Input Validation Analyzer",
        "files_scanned": len(reports),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Print a readable analysis report."""
    print("\n=== RepoLens Input Validation Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No configured input validation issues detected.")
            continue

        for finding in file_report["findings"]:
            print(
                f"  Line {finding['line']} | "
                f"{finding['severity']}"
            )
            print(f"  Issue: {finding['issue']}")
            print(f"  Fix: {finding['recommendation']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python input_validation_analyzer.py <python_file>")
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
