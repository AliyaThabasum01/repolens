
import ast
import json
from pathlib import Path


class ThreadSafetyAnalyzer(ast.NodeVisitor):

    def __init__(self, file_path):
        self.file_path = str(file_path)
        self.findings = []
        self.global_names = set()
        self.thread_targets = set()

    def add_finding(self, node, severity, issue):
        self.findings.append({
            "file": self.file_path,
            "line": node.lineno,
            "severity": severity,
            "issue": issue
        })

    def visit_Module(self, node):
        # Identify module-level mutable variables.
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value

                if isinstance(value, (ast.List, ast.Dict, ast.Set)):
                    targets = (
                        statement.targets
                        if isinstance(statement, ast.Assign)
                        else [statement.target]
                    )

                    for target in targets:
                        if isinstance(target, ast.Name):
                            self.global_names.add(target.id)

        self.generic_visit(node)

    def visit_Call(self, node):
        function_name = ""

        if isinstance(node.func, ast.Attribute):
            function_name = node.func.attr

        elif isinstance(node.func, ast.Name):
            function_name = node.func.id

        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "Thread"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "threading"
        ):
            self.add_finding(
                node,
                "INFO",
                "Thread creation detected. Review shared-state access."
            )

            for keyword in node.keywords:
                if keyword.arg == "target":
                    if isinstance(keyword.value, ast.Name):
                        self.thread_targets.add(
                            keyword.value.id
                        )

        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        # Find functions modifying global mutable objects.
        modified_globals = set()

        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if (
                    isinstance(child.func, ast.Attribute)
                    and child.func.attr in {
                        "append", "extend", "update",
                        "add", "remove", "pop"
                    }
                    and isinstance(child.func.value, ast.Name)
                    and child.func.value.id in self.global_names
                ):
                    modified_globals.add(
                        child.func.value.id
                    )

        for name in modified_globals:
            self.add_finding(
                node,
                "MEDIUM",
                f"Function modifies global mutable variable '{name}'. "
                "Review synchronization requirements."
            )

        if node.name in self.thread_targets:
            self.add_finding(
                node,
                "INFO",
                f"Function '{node.name}' is used as a thread target. "
                "Review shared-state operations."
            )

        self.generic_visit(node)

    def visit_ClassDef(self, node):
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value

                if isinstance(value, (ast.List, ast.Dict, ast.Set)):
                    self.add_finding(
                        statement,
                        "MEDIUM",
                        "Mutable class-level attribute detected. "
                        "Multiple instances may share this object."
                    )

        self.generic_visit(node)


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

    analyzer = ThreadSafetyAnalyzer(file_path)
    analyzer.visit(tree)

    return analyzer.findings


def analyze_directory(directory):
    root = Path(directory)

    if not root.exists() or not root.is_dir():
        raise ValueError("Please enter a valid directory.")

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

        print("\n===== THREAD SAFETY ANALYSIS =====")
        print(json.dumps(report, indent=4))

        with open(
            "thread_safety_report.json",
            "w",
            encoding="utf-8"
        ) as output:
            json.dump(report, output, indent=4)

        print("\nReport saved successfully!")

    except ValueError as error:
        print("Error:", error)
