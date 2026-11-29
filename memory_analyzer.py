
import ast
import json
from pathlib import Path


MUTABLE_TYPES = (ast.List, ast.Dict, ast.Set)


def is_mutable(node):
    if isinstance(node, MUTABLE_TYPES):
        return True

    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            return node.func.id in {"list", "dict", "set"}

    return False


class MemoryAnalyzer(ast.NodeVisitor):

    def __init__(self, file_path):
        self.file_path = str(file_path)
        self.findings = []

    def add_finding(self, node, severity, issue):
        self.findings.append({
            "file": self.file_path,
            "line": node.lineno,
            "severity": severity,
            "issue": issue
        })

    def visit_FunctionDef(self, node):
        arguments = (
            node.args.posonlyargs
            + node.args.args
            + node.args.kwonlyargs
        )

        defaults = (
            [None] * (
                len(arguments) - len(node.args.defaults)
            )
            + node.args.defaults
        )

        for argument, default in zip(arguments, defaults):
            if default is not None and is_mutable(default):
                self.add_finding(
                    node,
                    "HIGH",
                    f"Mutable default argument detected: "
                    f"{argument.arg}. Use None or a factory instead."
                )

        for argument, default in zip(
            node.args.kwonlyargs,
            node.args.kw_defaults
        ):
            if default is not None and is_mutable(default):
                self.add_finding(
                    node,
                    "HIGH",
                    f"Mutable keyword-only default detected: "
                    f"{argument.arg}."
                )

        self.generic_visit(node)

    def visit_ClassDef(self, node):
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value

                if value is not None and is_mutable(value):
                    self.add_finding(
                        statement,
                        "MEDIUM",
                        "Mutable class-level attribute detected. "
                        "Instances may share this object."
                    )

        self.generic_visit(node)

    def visit_Module(self, node):
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value

                if value is not None and is_mutable(value):
                    self.add_finding(
                        statement,
                        "LOW",
                        "Global mutable variable detected. "
                        "Review shared-state usage."
                    )

        self.generic_visit(node)

    def visit_For(self, node):
        self.check_loop_growth(node)
        self.generic_visit(node)

    def visit_While(self, node):
        self.check_loop_growth(node)
        self.generic_visit(node)

    def check_loop_growth(self, node):
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue

            if (
                isinstance(child.func, ast.Attribute)
                and child.func.attr == "append"
            ):
                self.add_finding(
                    child,
                    "INFO",
                    "List append detected inside a loop. "
                    "Review whether the collection can grow indefinitely."
                )


def analyze_file(file_path):
    try:
        source = Path(file_path).read_text(
            encoding="utf-8"
        )

        tree = ast.parse(source)

    except (OSError, UnicodeError, SyntaxError) as error:
        return [{
            "file": str(file_path),
            "line": 0,
            "severity": "ERROR",
            "issue": f"Unable to analyze file: {error}"
        }]

    analyzer = MemoryAnalyzer(file_path)
    analyzer.visit(tree)

    return analyzer.findings


def analyze_directory(directory):
    root = Path(directory)

    if not root.exists() or not root.is_dir():
        raise ValueError("Please provide a valid directory.")

    findings = []

    excluded = {
        ".git",
        ".venv",
        "venv",
        "__pycache__"
    }

    for path in root.rglob("*.py"):
        if any(part in excluded for part in path.parts):
            continue

        findings.extend(analyze_file(path))

    return findings


def generate_report(findings):
    return {
        "total_findings": len(findings),
        "high_risk": sum(
            item["severity"] == "HIGH"
            for item in findings
        ),
        "medium_risk": sum(
            item["severity"] == "MEDIUM"
            for item in findings
        ),
        "low_risk": sum(
            item["severity"] == "LOW"
            for item in findings
        ),
        "informational": sum(
            item["severity"] == "INFO"
            for item in findings
        ),
        "errors": sum(
            item["severity"] == "ERROR"
            for item in findings
        ),
        "findings": findings
    }


if __name__ == "__main__":
    folder = input(
        "Enter Python project folder path: "
    ).strip()

    try:
        findings = analyze_directory(folder)
        report = generate_report(findings)

        print("\n===== MEMORY ANALYSIS REPORT =====")
        print(json.dumps(report, indent=4))

        with open(
            "memory_analysis_report.json",
            "w",
            encoding="utf-8"
        ) as output:
            json.dump(report, output, indent=4)

        print("\nReport saved successfully!")

    except ValueError as error:
        print("Error:", error)
