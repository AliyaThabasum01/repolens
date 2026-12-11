
import ast
import json


def is_test_function(node):
    return (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )


def analyze_test_quality(source, filename="test_app.py"):
    findings = []
    tests_found = 0

    def add_finding(node, severity, issue, detail):
        findings.append({
            "file": filename,
            "line": node.lineno,
            "severity": severity,
            "issue": issue,
            "detail": detail,
        })

    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return {
            "file": filename,
            "tests_found": 0,
            "total_findings": 1,
            "findings": [{
                "file": filename,
                "line": error.lineno or 0,
                "severity": "HIGH",
                "issue": "Syntax error",
                "detail": error.msg,
            }],
        }

    for node in ast.walk(tree):
        if not is_test_function(node):
            continue

        tests_found += 1

        test_name = node.name
        statements = node.body

        # Count assertions inside the test, including nested blocks.
        assertions = [
            child for child in ast.walk(node)
            if isinstance(child, ast.Assert)
        ]

        # Detect unittest-style assertion methods.
        unittest_assertions = [
            child for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr.startswith("assert")
        ]

        total_assertions = len(assertions) + len(unittest_assertions)

        # Detect pytest skip markers.
        decorators = [
            ast.unparse(decorator)
            for decorator in node.decorator_list
        ]

        is_skipped = any(
            "skip" in decorator.lower()
            for decorator in decorators
        )

        if is_skipped:
            add_finding(
                node,
                "MEDIUM",
                "Skipped test",
                f"{test_name} appears to be skipped."
            )

        # Detect tests without assertions.
        if total_assertions == 0 and not is_skipped:
            add_finding(
                node,
                "HIGH",
                "Test without assertions",
                f"{test_name} contains no recognized assertions."
            )

        # Detect functions containing only pass.
        meaningful_statements = [
            statement for statement in statements
            if not isinstance(statement, (ast.Expr, ast.Pass))
            or not (
                isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Constant)
                and isinstance(statement.value.value, str)
            )
        ]

        if (
            len(meaningful_statements) == 1
            and isinstance(meaningful_statements[0], ast.Pass)
        ):
            add_finding(
                node,
                "HIGH",
                "Empty test",
                f"{test_name} contains only pass."
            )

        # Detect unusually long tests.
        end_line = getattr(node, "end_lineno", node.lineno)
        function_length = end_line - node.lineno + 1

        if function_length > 50:
            add_finding(
                node,
                "MEDIUM",
                "Long test function",
                f"{test_name} has approximately {function_length} lines."
            )

        # Detect excessive assertions.
        if total_assertions > 15:
            add_finding(
                node,
                "LOW",
                "Too many assertions",
                f"{test_name} contains {total_assertions} assertions. "
                "Consider splitting it into smaller tests."
            )

    # Detect test classes with no test methods.
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        if not node.name.startswith("Test"):
            continue

        methods = [
            child for child in node.body
            if is_test_function(child)
        ]

        if not methods:
            add_finding(
                node,
                "MEDIUM",
                "Empty test class",
                f"Class {node.name} contains no test methods."
            )

    severity_counts = {
        level: sum(
            1 for finding in findings
            if finding["severity"] == level
        )
        for level in ("HIGH", "MEDIUM", "LOW")
    }

    findings.sort(
        key=lambda item: (
            {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(
                item["severity"], 3
            ),
            item["line"],
        )
    )

    return {
        "file": filename,
        "tests_found": tests_found,
        "total_findings": len(findings),
        "severity_counts": severity_counts,
        "findings": findings,
    }


def print_report(report):
    print("\n========== TEST QUALITY REPORT ==========")
    print("File:", report["file"])
    print("Tests found:", report["tests_found"])
    print("Total findings:", report["total_findings"])

    for severity, count in report.get("severity_counts", {}).items():
        print(f"{severity}: {count}")

    if not report["findings"]:
        print("\nNo test quality issues detected.")
        return

    for finding in report["findings"]:
        print(f"\n[{finding['severity']}] {finding['issue']}")
        print("Line:", finding["line"])
        print("Details:", finding["detail"])


def export_json(report, output_file="test_quality_report.json"):
    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print(f"\nJSON report saved to: {output_file}")


if __name__ == "__main__":
    sample_code = '''
def test_addition():
    result = 2 + 3
    assert result == 5

def test_login():
    pass

def test_without_check():
    result = 10 * 2

class TestEmpty:
    pass
'''

    report = analyze_test_quality(sample_code)
    print_report(report)
    export_json(report)
