
"""
RepoLens - Python Cryptography Analyzer

Detects potentially weak cryptographic practices:
- MD5 and SHA1 usage
- Fast hashes used in password-related code
- Insecure random number generation for sensitive values
- DES, ARC4 and AES ECB mode usage

Static analysis only. It does not execute repository code.
"""

import ast
import sys
from pathlib import Path


WEAK_HASHES = {"md5", "sha1"}
FAST_HASHES = {"md5", "sha1", "sha224", "sha256", "sha384", "sha512"}
WEAK_CIPHERS = {"des", "3des", "tripledes", "arc4", "rc4"}

SENSITIVE_WORDS = {
    "password", "passwd", "pwd", "token", "secret",
    "key", "otp", "session", "reset", "auth",
}

SECURE_RANDOM_FUNCTIONS = {
    "choice", "choices", "randint", "randrange",
    "random", "getrandbits", "uniform",
}


def get_name(node):
    """Return the dotted name of an AST expression."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    if isinstance(node, ast.Call):
        return get_name(node.func)

    return ""


def names_in(node):
    """Collect variable names used inside an expression."""
    if node is None:
        return set()

    return {
        child.id.lower()
        for child in ast.walk(node)
        if isinstance(child, ast.Name)
    }


def is_sensitive_name(name):
    name = name.lower()
    parts = name.replace("-", "_").split("_")
    return any(
        word in SENSITIVE_WORDS or word.rstrip("s") in SENSITIVE_WORDS
        for word in parts
    )


class CryptographyVisitor(ast.NodeVisitor):
    def __init__(self):
        self.findings = []
        self.hashlib_aliases = {"hashlib"}
        self.random_aliases = {"random"}
        self.hash_function_aliases = {}
        self.random_function_aliases = {}
        self.crypto_aliases = set()
        self.sensitive_assignments = {}

    def add_finding(self, node, severity, issue, recommendation):
        self.findings.append({
            "line": getattr(node, "lineno", 0),
            "severity": severity,
            "issue": issue,
            "recommendation": recommendation,
        })

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name == "hashlib":
                self.hashlib_aliases.add(alias.asname or "hashlib")

            elif alias.name == "random":
                self.random_aliases.add(alias.asname or "random")

            elif alias.name.startswith("Crypto") or alias.name.startswith("cryptography"):
                self.crypto_aliases.add(alias.asname or alias.name.split(".")[0])

        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        module = node.module or ""

        for alias in node.names:
            local_name = alias.asname or alias.name

            if module == "hashlib" and alias.name in FAST_HASHES:
                self.hash_function_aliases[local_name] = alias.name

            elif module == "random" and alias.name in SECURE_RANDOM_FUNCTIONS:
                self.random_function_aliases[local_name] = alias.name

        self.generic_visit(node)

    def visit_Assign(self, node):
        value_names = names_in(node.value)

        for target in node.targets:
            if isinstance(target, ast.Name):
                self.sensitive_assignments[target.id] = (
                    is_sensitive_name(target.id)
                    or any(is_sensitive_name(name) for name in value_names)
                )

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name):
            value_names = names_in(node.value)
            self.sensitive_assignments[node.target.id] = (
                is_sensitive_name(node.target.id)
                or any(is_sensitive_name(name) for name in value_names)
            )

        self.generic_visit(node)

    def is_sensitive_expression(self, node):
        if node is None:
            return False

        for name in names_in(node):
            if is_sensitive_name(name):
                return True
            if self.sensitive_assignments.get(name, False):
                return True

        return False

    def is_hash_call(self, name):
        parts = name.split(".")
        if not parts:
            return None

        function = parts[-1].lower()

        if function in self.hash_function_aliases:
            return self.hash_function_aliases[function]

        if function not in FAST_HASHES:
            return None

        if len(parts) == 1:
            return None

        if parts[-2] in self.hashlib_aliases:
            return function

        return None

    def is_random_call(self, name):
        parts = name.split(".")
        if not parts:
            return False

        function = parts[-1]

        if function in self.random_function_aliases:
            return True

        return (
            len(parts) >= 2
            and parts[-2] in self.random_aliases
            and function in SECURE_RANDOM_FUNCTIONS
        )

    def check_cipher(self, node, call_name):
        lower_name = call_name.lower()

        if any(
            cipher in lower_name.split(".")
            for cipher in WEAK_CIPHERS
        ):
            self.add_finding(
                node,
                "High",
                f"Potentially weak cipher detected: {call_name}.",
                "Use a modern authenticated encryption algorithm such as AES-GCM.",
            )

        if "mode_ecb" in lower_name or lower_name.endswith(".ecb"):
            self.add_finding(
                node,
                "High",
                "AES ECB mode may expose patterns in encrypted data.",
                "Prefer an authenticated encryption mode such as AES-GCM.",
            )

    def visit_Call(self, node):
        call_name = get_name(node.func)
        lower_name = call_name.lower()

        hash_name = self.is_hash_call(call_name)

        if hash_name in WEAK_HASHES:
            self.add_finding(
                node,
                "Medium",
                f"{hash_name.upper()} is unsuitable for security-sensitive hashing.",
                "Use a modern hash for integrity checks, or a password-specific "
                "hashing algorithm for passwords.",
            )

        elif hash_name in FAST_HASHES and self.is_sensitive_expression(node):
            self.add_finding(
                node,
                "High",
                f"Fast hash {hash_name.upper()} may be used for password or secret data.",
                "For passwords, use Argon2id, scrypt, or PBKDF2 with a unique salt "
                "and appropriate work factor.",
            )

        if self.is_random_call(call_name):
            parent_sensitive = False

            # Check whether this random call is assigned to a sensitive variable.
            for parent in ast.walk(node):
                if isinstance(parent, ast.Assign):
                    parent_sensitive = any(
                        isinstance(target, ast.Name)
                        and is_sensitive_name(target.id)
                        for target in parent.targets
                    )
                    if parent_sensitive:
                        break

                if isinstance(parent, ast.AnnAssign):
                    parent_sensitive = (
                        isinstance(parent.target, ast.Name)
                        and is_sensitive_name(parent.target.id)
                    )
                    if parent_sensitive:
                        break

            if parent_sensitive or self.is_sensitive_expression(node):
                self.add_finding(
                    node,
                    "High",
                    "The random module may be generating a security-sensitive value.",
                    "Use the secrets module for passwords, tokens, OTPs and security keys.",
                )

        self.check_cipher(node, call_name)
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

    visitor = CryptographyVisitor()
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
        "analyzer": "Python Cryptography Analyzer",
        "files_scanned": len(reports),
        "total_issues": sum(
            report["total_issues"] for report in reports
        ),
        "reports": reports,
    }


def print_report(report):
    """Display a readable analysis report."""
    print("\n=== RepoLens Cryptography Report ===")
    print(f"Files scanned: {report['files_scanned']}")
    print(f"Potential issues: {report['total_issues']}")

    for file_report in report["reports"]:
        print(f"\nFile: {file_report['filename']}")

        if file_report["status"] == "Syntax Error":
            print(f"  Syntax error: {file_report['error']}")
            continue

        if not file_report["findings"]:
            print("  No configured cryptography issues detected.")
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
        print("Usage: python cryptography_analyzer.py <python_file>")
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
