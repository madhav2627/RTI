const changed = (a, b) => ["title", "description", "classification"].some(key => a[key] !== b[key]);

// History is returned newest first. Keep warnings through unrelated saves,
// ending an approval period only when a saved status actually changes.
export function reviewVersions(versions) {
  if (!versions.length) throw new Error("History unavailable");
  const current = versions[0].snapshot;
  const prior = versions.slice(1).map(({ snapshot }) =>
    new Map(snapshot.requirements.map(row => [row.requirement_code, row]))
  );
  const findings = [];
  for (const row of current.requirements) {
    if (row.approval_status === "Rejected") continue;
    const code = row.requirement_code;
    const reasons = [];
    const previous = prior[0]?.get(code);
    let approvalBase = row;
    let approvedVersion = versions[0].version_number;
    if (row.approval_status === "Approved") {
      for (const [index, snapshot] of prior.entries()) {
        const earlier = snapshot.get(code);
        if (earlier?.approval_status !== "Approved") break;
        approvalBase = earlier;
        approvedVersion = versions[index + 1].version_number;
      }
    }
    const stale = changed(row, approvalBase);
    if (stale) reasons.push("Scope changed since approval in v" + approvedVersion + ". Confirm the revised scope with the approver.");
    if (row.classification === "CONFIRMED" && (!row.quote_verified || !row.source_quote ||
        !current.original_request.includes(row.source_quote))) {
      reasons.push("Marked confirmed without an exact source quote. Check the client message or request confirmation.");
    }
    if (row.conflict_flag) reasons.push("This requirement has a conflict flag. Confirm what the client meant.");
    const answers = current.clarification_questions.filter(q =>
      q.requirement_code === code && q.response?.trim() && ["Asked", "Open"].includes(q.status)
    );
    if (answers.length) reasons.push("A reply is recorded but its question is still open or marked asked. Check its status.");
    const linked = (stale || (previous && changed(previous, row)))
      ? current.deliverables.filter(d => d.requirement_code === code).map(d => d.description)
      : [];
    if (linked.length) reasons.push("Scope changed. Check the linked deliverables below.");
    if (reasons.length) findings.push({ code, title: row.title, reasons, linked });
  }
  return findings;
}
