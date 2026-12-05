import { readFileSync, writeFileSync } from "node:fs";
import { client, finalized, outcome } from "./common.mjs";

const file = new URL("../deployment.json", import.meta.url);
const record = JSON.parse(readFileSync(file, "utf8"));
const address = process.env.CONTRACT_ADDRESS?.trim() || record.contractAddress;
if (!address) throw new Error("Deploy first (npm run deploy) or set CONTRACT_ADDRESS");

// The two demo files must be served from two different domains.
const repo = process.env.DEMO_REPO?.trim(); // e.g. "yourname/claim-parity"
if (!repo) throw new Error("DEMO_REPO is required, e.g. yourname/claim-parity (public repo, branch main)");
const claimsUrl = `https://raw.githubusercontent.com/${repo}/main/demo/claims-page.txt`;
const termsUrl = `https://cdn.jsdelivr.net/gh/${repo}@main/demo/terms.txt`;
const id = `northwind-${Date.now().toString(36)}`;

async function write(label, functionName, args, intelligent = false) {
  const fees = await client.estimateTransactionFees({
    leaderTimeunitsAllocation: intelligent ? 700n : 180n,
    validatorTimeunitsAllocation: intelligent ? 900n : 360n,
  });
  const hash = await client.writeContract({ address, functionName, args, fees });
  console.log(`${label}_TX=${hash}`);
  const tx = await finalized(hash);
  const { execution, consensus } = outcome(tx);
  if (execution !== "FINISHED_WITH_RETURN" || consensus === "MAJORITY_DISAGREE") {
    throw new Error(`${label} failed: ${execution} / ${consensus}`);
  }
  return hash;
}

const openTx = await write("OPEN", "open_pair", [
  id,
  "Northwind Cloud",
  ["ENCRYPTS_AT_REST", "ENCRYPTS_IN_TRANSIT", "NO_DATA_SALE", "THIRD_PARTY_AUDIT", "UPTIME_GUARANTEE"],
  ["UPTIME_GUARANTEE"],
  claimsUrl,
  termsUrl,
]);
const checkTx = await write("CHECK", "check_pair", [id], true);

const view = await client.readContract({ address, functionName: "get_parity", args: [id], jsonSafeReturn: true });
const pair = await client.readContract({ address, functionName: "get_pair", args: [id], jsonSafeReturn: true });
const status = Object.fromEntries((pair.checks?.[0]?.parity ?? []).map((p) => [p.topic, p.status]));
console.log(JSON.stringify({ id, view, status }, null, 2));

const ok =
  view.status === "CONTRADICTION" &&
  view.consistent === false &&
  view.contradictions.length === 1 && view.contradictions[0] === "NO_DATA_SALE" &&
  status.ENCRYPTS_IN_TRANSIT === "CONSISTENT" &&
  status.ENCRYPTS_AT_REST === "ONLY_IN_CLAIMS" &&
  status.THIRD_PARTY_AUDIT === "ONLY_IN_CLAIMS" &&
  status.UPTIME_GUARANTEE === "ONLY_IN_TERMS";
if (!ok) throw new Error("Live parity result differs from the expected demo outcome");

record.liveValidation = {
  pairId: id,
  openTransaction: openTx,
  checkTransaction: checkTx,
  status: view.status,
  contradictions: view.contradictions,
  gaps: view.gaps,
  receipt: view.receipt,
};
writeFileSync(file, JSON.stringify(record, null, 2) + "\n");
