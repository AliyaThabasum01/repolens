
"""
RepoLens - Python Platform Compatibility Analyzer

Detects potential cross-platform compatibility problems:
- OS-specific imports
- Hardcoded Windows/Linux paths
- OS-specific shell commands
- Potentially unavailable platform modules
- Use of platform-dependent APIs

Static analysis only. Does not execute repository code.
"""

import ast
import sys
from pathlib import Path


PLATFORM_MODULES = {
    "winsound": "Windows-specific module",
    "winreg": "Windows-specific registry module",
    "msvcrt": "Windows-specific runtime module",
    "pwd": "Unix-specific user information module",
    "grp": "Unix-specific group information module",
    "fcntl": "Unix-specific file control module",
    "termios": "Unix-specific terminal module",
}

PLATFORM_COMMANDS = {
    "cls": "Windows command",
    "dir": "Windows command",
    "copy": "Windows command",
    "del": "Windows command",
    "rm": "Unix command",
    "ls": "Unix command",
    "chmod": "Unix command",
}

WINDOWS_PATH_MARKERS = (
    "C:\\\\",
    "D:\\\\",
    "C:/",
    "D:/",
)

UNIX_PATH_MARKERS = (
    "/home/",
    "/usr/",
    "/var/",
    "/etc/",
    "/opt/",
)


class PlatformVisitor(ast.NodeVisitor):
    def __init__(self):
        self.findings = []
        self.imports = set()

    def add_finding(self, node, severity, issue, recommendation):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "severity": severity,
            "issue": issue,
            "recommendation": recommendation,
        })

    def visit_Import(self, node):
        for alias in node.names:
            module = alias.name.split(".")[0]
            self.imports.add(module)

            if module in PLATFORM_MODULES:
                self.add_finding(
                    node,
                    "Medium",
                    f"{module}: {PLATFORM_MODULES[module]}.",
                    "Use a cross-platform alternative or guard this import "
                    "with an operating-system check.",
                )

        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        module = (node.module or "").split(".")[0]
        self.imports.add(module)

        if module in PLATFORM_MODULES:
            self.add_finding(
                node,
                "Medium",
                f"{module}: {PLATFORM_MODULES[module]}.",
                "Use a cross-platform alternative or guard this import "
                "with an operating-system check.",
            )

        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            value = node.value

            if any(marker in value for marker in WINDOWS_PATH_MARKERS):
                self.add_finding(
                    node,
                    "Medium",
                    "Possible hardcoded Windows absolute path.",
                    "Use pathlib.Path or os.path to construct paths.",
                )

            elif any(marker in value for marker in UNIX_PATH_MARKERS):
                self.add_finding(
                    node,
                    "Medium",
                    "Possible hardcoded Unix absolute path.",
                    "Use pathlib.Path or configurable paths.",
                )

        self.generic_visit(node)

    def visit_Call(self, node):
        function_name = self.get_call_name(node.func)

        if function_name in {"os.system", "subprocess.run",
                             "subprocess.call", "subprocess.Popen"}:
            if node.args and isinstance(node.args[0], ast.Constant):
                command = node.args[0].value

                if isinstance(command, str):
                    first_word = command.strip().split()[0] if command.strip() else ""

                    if first_word in PLATFORM_COMMANDS:
                        self.add_finding(
                            node,
                            "Medium",
                            f"Possible platform-specific command: {first_word}.",
                            "Use Python standard-library functions instead "
                            "of operating-system shell commands.",
                        )

        self.generic_visit(node)

    @staticmethod
    def get_call_name(node):
        if isinstance(node, ast.Name):
            return node.id

        if isinstance(node, ast.Attribute):
            parent = PlatformVisitor.get_call_name(node.value)
            return f"{parent}.{node.attr}" if parent else node.attr

        return ""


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

    visitor = PlatformVisitor()
    visitor.visit(tree)

    # Remove duplicate findings.
    unique = []
    seen = set()

    for finding in visitor.findings:
        key = (
            finding["line"],
            finding["issue"],
        )

        if key not in seen:
            seen.add(key)
            unique.append(finding)

    return {
        "filename": filename,
        "status": "Analyzed",
        "total_issues": len(unique),
        "imports": sorted(visitor.imports),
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
        "analyzer": "Python Platform Compatibility Analyzer",
        "files_scanned": len(reports),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Display a readable analysis report."""

    print("\n=== RepoLens Platform Compatibility Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No configured platform issues detected.")
            continue

        for finding in file_report["findings"]:
            print(
                f"\n  Line {finding['line']} | "
                f"{finding['severity']}"
            )
            print(f"  Issue: {finding['issue']}")
            print(f"  Fix: {finding['recommendation']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            "Usage: python platform_compatibility_analyzer.py "
            "<python_file>"
        )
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
