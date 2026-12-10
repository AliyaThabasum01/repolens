
import ast
import json
from collections import Counter, defaultdict


def get_expression_name(node):
    """Get a readable name for a Python expression."""
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_expression_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    if isinstance(node, ast.Call):
        return get_expression_name(node.func)

    return None


def get_keyword(call, keyword_name):
    for keyword in call.keywords:
        if keyword.arg == keyword_name:
            return keyword.value
    return None


def get_string_value(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def analyze_cli_code(source, filename="app.py"):
    """Analyze argparse command-line argument definitions."""

    findings = []

    def add_finding(line, severity, issue, detail):
        findings.append({
            "file": filename,
            "line": line,
            "severity": severity,
            "issue": issue,
            "detail": detail,
        })

    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return {
            "file": filename,
            "arguments_found": 0,
            "total_findings": 1,
            "severity_counts": {"HIGH": 1},
            "findings": [{
                "file": filename,
                "line": error.lineno or 0,
                "severity": "HIGH",
                "issue": "Python syntax error",
                "detail": error.msg,
            }],
        }

    parser_options = defaultdict(list)
    parser_destinations = defaultdict(list)
    arguments_found = 0

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        if not (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            continue

        parser_name = get_expression_name(node.func.value) or "unknown_parser"

        option_names = [
            get_string_value(argument)
            for argument in node.args
        ]
        option_names = [name for name in option_names if name is not None]

        if not option_names:
            continue

        arguments_found += 1

        line = node.lineno
        is_optional = any(name.startswith("-") for name in option_names)

        # Check missing help text for optional arguments.
        help_value = get_keyword(node, "help")

        if is_optional and help_value is None:
            add_finding(
                line,
                "MEDIUM",
                "Missing help description",
                f"Optional argument {option_names} has no help description."
            )

        # Check duplicate option strings.
        for option in option_names:
            if not option.startswith("-"):
                continue

            previous = parser_options[parser_name][:]
            if previous and option in previous:
                add_finding(
                    line,
                    "HIGH",
                    "Duplicate option string",
                    f"Option {option!r} is defined more than once "
                    f"for parser {parser_name!r}."
                )

            parser_options[parser_name].append(option)

        # Check the common type=bool mistake.
        type_value = get_keyword(node, "type")

        if (
            isinstance(type_value, ast.Name)
            and type_value.id == "bool"
        ):
            add_finding(
                line,
                "HIGH",
                "Potential type=bool mistake",
                "argparse type=bool does not parse textual false values "
                "as False. Use action='store_true' or a custom converter."
            )

        # Check duplicate destination names.
        dest_value = get_keyword(node, "dest")
        destination = get_string_value(dest_value)

        if destination is None:
            if is_optional:
                long_options = [
                    name for name in option_names
                    if name.startswith("--")
                ]
                if long_options:
                    destination = long_options[0].lstrip("-").replace("-", "_")
                else:
                    destination = option_names[-1].lstrip("-").replace("-", "_")
            else:
                destination = option_names[0]

        previous_destinations = parser_destinations[parser_name][:]

        if destination in previous_destinations:
            add_finding(
                line,
                "MEDIUM",
                "Duplicate destination name",
                f"Destination {destination!r} is assigned more than once "
                f"for parser {parser_name!r}."
            )

        parser_destinations[parser_name].append(destination)

        # Check empty help descriptions.
        if isinstance(help_value, ast.Constant) and help_value.value == "":
            add_finding(
                line,
                "LOW",
                "Empty help description",
                f"Argument {option_names} has an empty help description."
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
            {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(item["severity"], 3),
            item["line"],
        )
    )

    return {
        "file": filename,
        "arguments_found": arguments_found,
        "total_findings": len(findings),
        "severity_counts": severity_counts,
        "findings": findings,
    }


def print_report(report):
    print("\n========== CLI ANALYSIS REPORT ==========")
    print("File:", report["file"])
    print("Arguments found:", report["arguments_found"])
    print("Total findings:", report["total_findings"])

    for severity, count in report["severity_counts"].items():
        print(f"{severity}: {count}")

    if not report["findings"]:
        print("\nNo CLI issues detected.")
        return

    print("\n---------- FINDINGS ----------")

    for finding in report["findings"]:
        print(f"\n[{finding['severity']}] {finding['issue']}")
        print("Line:", finding["line"])
        print("Details:", finding["detail"])


def export_json(report, output_file="cli_analysis_report.json"):
    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print(f"\nJSON report saved to: {output_file}")


if __name__ == "__main__":
    sample_code = '''
import argparse

parser = argparse.ArgumentParser()

parser.add_argument("--name")
parser.add_argument("--name", help="Enter your name")
parser.add_argument("--active", type=bool, help="Enable feature")
parser.add_argument("--age", help="Enter your age")

args = parser.parse_args()
'''

    report = analyze_cli_code(sample_code, "example.py")
    print_report(report)
    export_json(report)
