#!/usr/bin/env python3
"""Filter only fixable gate findings, with scoped and expiring reviewed exceptions."""

import argparse
import copy
import datetime
import json
from pathlib import Path

POLICY = Path(__file__).resolve().parents[1] / ".trivy-exceptions.json"


def gate_report(report, exceptions, today=None):
    today = today or datetime.date.today()
    if report.get("SchemaVersion") != 2 or not isinstance(report.get("Results", []), list):
        raise ValueError("Invalid Trivy JSON report")
    active = []
    for item in exceptions:
        fields = {"id", "package", "version", "target", "reason", "owner", "expires"}
        if set(item) != fields or not all(isinstance(v, str) and v for v in item.values()):
            raise ValueError(
                "Exceptions require exact id/package/version/target, reason, owner and expires"
            )
        if datetime.date.fromisoformat(item["expires"]) >= today:
            active.append(item)
    result = copy.deepcopy(report)
    for target in result.get("Results", []):
        kept = []
        for finding in target.get("Vulnerabilities") or []:
            fixable = finding.get("Status") == "fixed" or (
                finding.get("Status") is None and bool(finding.get("FixedVersion"))
            )
            excluded = any(
                finding.get("VulnerabilityID") == item["id"]
                and finding.get("PkgName") == item["package"]
                and finding.get("InstalledVersion") == item["version"]
                and target.get("Target") == item["target"]
                for item in active
            )
            if fixable and not excluded:
                kept.append(finding)
        if "Vulnerabilities" in target:
            target["Vulnerabilities"] = kept
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    filtered = gate_report(json.loads(args.report.read_text()), json.loads(POLICY.read_text()))
    args.output.write_text(json.dumps(filtered) + "\n")
