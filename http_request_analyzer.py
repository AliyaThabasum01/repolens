
"""
RepoLens - Python HTTP Request Analyzer
Checks outgoing HTTP requests for common security and reliability issues.

Static analysis only. It does not send network requests or execute code.
"""

import ast
import sys
from pathlib import Path


HTTP_METHODS = {
    "get", "post", "put", "patch", "delete",
    "head", "options", "request", "urlopen",
}

HTTP_LIBRARIES = {
    "requests", "httpx", "aiohttp",
}

USER_INPUT_MARKERS = (
    "input",
    "request.args",
    "request.form",
    "request.values",
    "request.json",
    "request.query_params",
    "sys.argv",
)

URL_KEYWORDS = {"url", "uri"}


def get_name(node):
    """Convert an AST name or attribute into dotted text."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    if isinstance(node, ast.Call):
        return get_name(node.func)

    return ""


class HTTPRequestVisitor(ast.NodeVisitor):
    def __init__(self):
        self.findings = []
        self.tainted_names = set()
        self.constant_urls = {}

    def is_user_input(self, node):
        """Check for simple, directly identifiable user-input sources."""
        if node is None:
            return False

        if isinstance(node, ast.Call):
            name = get_name(node.func).lower()
            if any(marker in name for marker in USER_INPUT_MARKERS):
                return True

        if isinstance(node, ast.Attribute):
            name = get_name(node).lower()
            if any(marker in name for marker in USER_INPUT_MARKERS):
                return True

        return any(
            self.is_user_input(child)
            for child in ast.iter_child_nodes(node)
            if isinstance(child, ast.expr)
        )

    def is_tainted(self, node):
        if node is None:
            return False

        if isinstance(node, ast.Name):
            return node.id in self.tainted_names

        if self.is_user_input(node):
            return True

        return any(
            self.is_tainted(child)
            for child in ast.iter_child_nodes(node)
            if isinstance(child, ast.expr)
        )

    def get_url_argument(self, node):
        """Get the likely URL argument from a request call."""
        for keyword in node.keywords:
            if keyword.arg in URL_KEYWORDS:
                return keyword.value

        if node.args:
            return node.args[0]

        return None

    def is_http_call(self, node):
        """Recognize common requests, httpx, aiohttp and urllib calls."""
        name = get_name(node.func).lower()
        parts = name.split(".")
        method = parts[-1] if parts else ""

        if name.startswith("urllib.request.urlopen"):
            return True

        if any(
            name.startswith(library + ".")
            for library in HTTP_LIBRARIES
        ):
            return method in HTTP_METHODS

        # Support common session/client patterns such as
        # session.get(...) and client.post(...).
        if method in HTTP_METHODS and len(parts) > 1:
            return parts[-2] in {"session", "client", "async_client"}

        return False

    def add_issue(self, node, severity, issue, recommendation):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "severity": severity,
            "issue": issue,
            "recommendation": recommendation,
        })

    def visit_Assign(self, node):
        value = node.value
        tainted = self.is_tainted(value)

        constant_url = None
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            constant_url = value.value
        elif isinstance(value, ast.Name):
            constant_url = self.constant_urls.get(value.id)

        for target in node.targets:
            if isinstance(target, ast.Name):
                if tainted:
                    self.tainted_names.add(target.id)
                    self.constant_urls.pop(target.id, None)
                else:
                    self.tainted_names.discard(target.id)
                    if constant_url is not None:
                        self.constant_urls[target.id] = constant_url
                    else:
                        self.constant_urls.pop(target.id, None)

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name):
            name = node.target.id

            if self.is_tainted(node.value):
                self.tainted_names.add(name)
                self.constant_urls.pop(name, None)
            else:
                self.tainted_names.discard(name)

                if (
                    isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    self.constant_urls[name] = node.value.value
                else:
                    self.constant_urls.pop(name, None)

        self.generic_visit(node)

    def visit_Call(self, node):
        if not self.is_http_call(node):
            self.generic_visit(node)
            return

        call_name = get_name(node.func)
        keywords = {item.arg: item.value for item in node.keywords}
        url_node = self.get_url_argument(node)

        # Check for a plain HTTP URL.
        url_value = None

        if isinstance(url_node, ast.Constant) and isinstance(url_node.value, str):
            url_value = url_node.value
        elif isinstance(url_node, ast.Name):
            url_value = self.constant_urls.get(url_node.id)

        if url_value and url_value.lower().startswith("http://"):
            self.add_issue(
                node,
                "High",
                "Request uses an unencrypted HTTP URL.",
                "Use HTTPS when the destination supports it.",
            )

        # Check for URLs originating from simple user-input sources.
        if self.is_tainted(url_node):
            self.add_issue(
                node,
                "Medium",
                "Request URL may come from user-controlled input.",
                "Validate the URL and restrict allowed hosts and schemes.",
            )

        # Check SSL certificate verification.
        verify = keywords.get("verify")

        if isinstance(verify, ast.Constant) and verify.value is False:
            self.add_issue(
                node,
                "High",
                "SSL certificate verification is disabled.",
                "Remove verify=False and use normal certificate verification.",
            )

        # Check for an explicit timeout.
        if "timeout" not in keywords:
            self.add_issue(
                node,
                "Medium",
                "HTTP request has no explicit timeout.",
                "Set a reasonable timeout to avoid waiting indefinitely.",
            )

        self.generic_visit(node)


def analyze_source(source_code, filename="<string>"):
    """Analyze one Python source string."""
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

    visitor = HTTPRequestVisitor()
    visitor.visit(tree)

    return {
        "filename": filename,
        "status": "Analyzed",
        "total_issues": len(visitor.findings),
        "findings": visitor.findings,
    }


def analyze_files(files):
    """Analyze a dictionary containing {filename: source_code}."""
    reports = []

    for filename, source_code in files.items():
        if not filename.endswith(".py"):
            continue

        if not isinstance(source_code, str):
            continue

        reports.append(analyze_source(source_code, filename))

    return {
        "analyzer": "Python HTTP Request Analyzer",
        "files_scanned": len(reports),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Print a readable analysis report."""
    print("\n=== RepoLens HTTP Request Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No issues detected by the configured checks.")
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
        print("Usage: python http_request_analyzer.py <python_file>")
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
