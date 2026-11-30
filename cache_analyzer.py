
import ast
import json
from pathlib import Path


class CacheAnalyzer(ast.NodeVisitor):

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

    def get_cache_decorator(self, decorator):
        if isinstance(decorator, ast.Call):
            function = decorator.func
        else:
            function = decorator

        if isinstance(function, ast.Name):
            return function.id

        if isinstance(function, ast.Attribute):
            return function.attr

        return None

    def visit_FunctionDef(self, node):
        for decorator in node.decorator_list:

            cache_type = self.get_cache_decorator(decorator)

            if cache_type == "cache":
                self.add_finding(
                    node,
                    "MEDIUM",
                    "@cache has no size limit. "
                    "Review whether cached data can grow indefinitely."
                )

            elif cache_type == "lru_cache":

                if isinstance(decorator, ast.Call):
                    maxsize = None

                    for keyword in decorator.keywords:
                        if keyword.arg == "maxsize":
                            if isinstance(keyword.value, ast.Constant):
                                maxsize = keyword.value.value

                    if maxsize is None:
                        self.add_finding(
                            node,
                            "MEDIUM",
                            "lru_cache has no explicit maxsize. "
                            "Its default maximum is 128 unless set to None."
                        )

                    elif maxsize == 0:
                        self.add_finding(
                            node,
                            "LOW",
                            "lru_cache(maxsize=0) disables caching."
                        )

                    elif maxsize is None:
                        self.add_finding(
                            node,
                            "MEDIUM",
                            "Unlimited cache size may increase memory usage."
                        )

                    elif isinstance(maxsize, int) and maxsize == 1:
                        self.add_finding(
                            node,
                            "INFO",
                            "Cache size is only 1. "
                            "Review whether this size is appropriate."
                        )

                else:
                    self.add_finding(
                        node,
                        "INFO",
                        "lru_cache decorator detected with default settings."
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

    analyzer = CacheAnalyzer(file_path)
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

        print("\n===== CACHE ANALYSIS REPORT =====")
        print(json.dumps(report, indent=4))

        with open(
            "cache_analysis_report.json",
            "w",
            encoding="utf-8"
        ) as output:
            json.dump(report, output, indent=4)

        print("\nReport saved successfully!")

    except ValueError as error:
        print("Error:", error)
