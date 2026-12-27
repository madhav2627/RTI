"""Trace explicit requirement references across both sides of a revision."""
import re
from collections import defaultdict

REFERENCE = re.compile(r"\bREQ-\d+\b", re.I)
SCHEDULE = re.compile(r"\b(deadlines?|timelines?|launch|milestones?|due|delivery date|weeks?|days?|months?|sprints?|release|\d{4}-\d\d-\d\d)\b", re.I)


def trace_changes(before, after, changed):
    if not changed:
        return []
    downstream = defaultdict(set)
    records = []
    for project in (before, after):
        for group, fields in (
            ("requirements", ("title", "description")),
            ("deliverables", ("description", "dependency_note")),
        ):
            for item in project[group]:
                code = item["requirement_code"]
                text = " ".join(item[field] for field in fields)
                refs = set(REFERENCE.findall(text.upper()))
                if code:
                    for ref in refs:
                        downstream[ref].add(code)
                records.append((code, refs, text, group, item))
    affected = set(changed)
    queue = list(sorted(changed))
    report = ["Changed scope · " + ", ".join(sorted(changed))]
    for source in queue:
        for code in sorted(downstream[source] - affected):
            report.append(f"Related requirement · {code} references {source}")
            affected.add(code)
            queue.append(code)
    for code, refs, text, group, item in records:
        if code not in affected and not refs.intersection(affected):
            continue
        if group == "deliverables":
            report.append(f"Deliverable · {code} {item['description']}")
            if item["dependency_note"]:
                report.append("Dependency · " + item["dependency_note"])
        for ref in sorted(refs - affected):
            report.append(f"Check dependency · {code} references {ref}")
        if SCHEDULE.search(text):
            report.append(f"Schedule risk · {code} {text.strip()}")
    if not any(line.startswith("Schedule risk") for line in report):
        report.append("Timeline · Recheck estimates for " + ", ".join(sorted(affected)) + ". No explicit schedule found in linked items.")
    return list(dict.fromkeys(report))


def dependency_graph(project):
    """Describe current dependencies separately from the historical change report."""
    saved = project.get("result_json", {})
    changed = set(saved.get("changed_codes", []))
    if "changed_codes" not in saved:
        for line in saved.get("impact", []):
            if line.startswith("Changed scope ·"):
                changed.update(REFERENCE.findall(line))
    nodes = {}
    for req in project["requirements"]:
        code = req["requirement_code"]
        nodes[code] = {
            "title": req["title"], "changed": code in changed,
            "status": req["approval_status"], "parents": [], "children": [],
            "tasks": [], "issues": [], "warnings": [], "schedule": [],
        }
        node = nodes[code]
        if req["conflict_flag"]:
            node["issues"].append("Conflicting scope")
        if req["clarification_status"] == "Pending Clarification":
            node["warnings"].append("Clarification pending")
        if node["changed"] and node["status"] == "Pending Review":
            node["warnings"].append("Changed scope needs review")

    for group, fields in (("requirements", ("title", "description")),
                          ("deliverables", ("description", "dependency_note"))):
        for item in project[group]:
            code = item["requirement_code"]
            text = " ".join(item[key] for key in fields)
            refs = set(REFERENCE.findall(text.upper())) - {code}
            targets = [code] if code in nodes else sorted(refs.intersection(nodes))
            for target in targets:
                node = nodes[target]
                if group == "deliverables":
                    node["tasks"].append(item["description"])
                    if not item["completed"] and (item["status"].startswith("Blocked")
                                                  or re.search(r"\bblocked\b", text, re.I)):
                        node["issues"].append("Blocked work · " + item["description"])
                if SCHEDULE.search(text):
                    node["schedule"].append(text.strip())
                    node["warnings"].append("Schedule mentioned")
                if not code:
                    continue
                for ref in sorted(refs):
                    if ref not in nodes:
                        node["warnings"].append("Unresolved reference " + ref)
                    elif ref not in node["parents"]:
                        node["parents"].append(ref)
                        nodes[ref]["children"].append(code)
                        if nodes[ref]["status"] == "Rejected":
                            node["issues"].append("Depends on rejected " + ref)

    for code, node in nodes.items():
        # Only mark participants in a cycle, not every downstream consumer.
        seen = set()
        stack = node["children"].copy()
        while stack:
            current = stack.pop()
            if current == code:
                node["issues"].append("Circular dependency")
                break
            if current not in seen:
                seen.add(current)
                stack.extend(nodes[current]["children"])
        if node["children"]:
            node["warnings"].append("Other requirements depend on this")
        node["risk"] = "High" if node["issues"] else "Medium" if node["warnings"] else "Low"
        node["reasons"] = list(dict.fromkeys(node.pop("issues") + node.pop("warnings")))
    return nodes
