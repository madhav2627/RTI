import test from "node:test";
import assert from "node:assert/strict";
import { reviewVersions } from "../static/js/check-rules.mjs";

function version(number, edits = {}) {
  return {version_number: number, snapshot: {
    original_request: "Track delivery",
    requirements: [{requirement_code: "REQ-005", title: "Tracking", description: "Status updates",
      approval_status: "Approved", classification: "CONFIRMED", quote_verified: true,
      source_quote: "Track delivery", ...edits}],
    clarification_questions: [],
    deliverables: [{requirement_code: "REQ-005", description: "Tracking screen"},
      {requirement_code: "REQ-002", description: "Checkout"}]
  }};
}
test("GPS change stays flagged across subsequent saves without modifying history", () => {
  const history = [version(4, {description:"GPS"}), version(3, {description:"GPS"}), version(2)];
  const before = JSON.stringify(history);
  const [item] = reviewVersions(history);
  assert.match(item.reasons[0], /approval in v2/);
  assert.deepEqual(item.linked, ["Tracking screen"]);
  assert.equal(JSON.stringify(history), before);
});
test("saved pending status starts a fresh approval period", () => {
  assert.deepEqual(reviewVersions([version(3),version(2,{approval_status:"Pending Review"}),version(1,{description:"GPS"})]), []);
});
test("invalid quote, conflict and unanswered status are grouped", () => {
  const sample = version(1, {source_quote:"not present", conflict_flag:true});
  sample.snapshot.clarification_questions.push({requirement_code:"REQ-005",response:"Yes",status:"Asked"});
  assert.equal(reviewVersions([sample])[0].reasons.length, 3);
});
test("a changed pending requirement identifies only its own dependencies", () => {
  const [item] = reviewVersions([version(2,{approval_status:"Pending Review",description:"GPS"}),version(1)]);
  assert.equal(item.reasons.length,1);
  assert.deepEqual(item.linked,["Tracking screen"]);
});
