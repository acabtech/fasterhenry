// Behavioral smoke test for a fasterhenry_wasm.wasm binary, run under Node's
// WASI (`node scripts/check-wasm.mjs [path-to-wasm]`).
//
// site.yml does not byte-compare a rebuilt wasm against the committed one
// (the Rust toolchain floats on stable), so this checks *behavior* instead:
// 1. a tiny self-contained deck solves with finite impedances, and
// 2. a 1e308 A excitation is rejected with status "error" (this fails on a
//    stale wasm built before finite-value guards were added).
import { WASI } from "node:wasi";
import { mkdtempSync, readFileSync, openSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const wasmPath = process.argv[2] || "site/assets/wasm/fasterhenry_wasm.wasm";
const wasmBytes = readFileSync(wasmPath);

const DECK = `* tiny one-port bar
.units um
.default sigma=5.8e1 nwinc=2 nhinc=2
n1 x=0 y=0 z=0
n2 x=50 y=0 z=0
e1 n1 n2 w=0.068 h=0.045
.external n1 n2 line
.freq fmin=1e8 fmax=1e8 ndec=1
.end
`;

async function runWasm(requestObject) {
  const dir = mkdtempSync(join(tmpdir(), "fh-wasm-check-"));
  try {
    const inPath = join(dir, "in.json");
    const outPath = join(dir, "out.json");
    const errPath = join(dir, "err.txt");
    writeFileSync(inPath, JSON.stringify(requestObject));
    const wasm = await WebAssembly.compile(wasmBytes);
    const wasi = new WASI({
      version: "preview1",
      returnOnExit: true,
      stdin: openSync(inPath, "r"),
      stdout: openSync(outPath, "w"),
      stderr: openSync(errPath, "w"),
    });
    const inst = await WebAssembly.instantiate(wasm, wasi.getImportObject());
    const code = wasi.start(inst);
    if (code !== 0) {
      throw new Error(`wasm exited with ${code}; stderr: ${readFileSync(errPath, "utf8")}`);
    }
    return JSON.parse(readFileSync(outPath, "utf8"));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const ok = await runWasm({ deck: DECK });
const entry = ok.by_frequency?.[0]?.z_ohm?.[0]?.[0];
if (ok.status !== "ok" || !Array.isArray(entry) || !Number.isFinite(entry[0]) || !Number.isFinite(entry[1])) {
  console.error("expected status 'ok' with finite z_ohm, got:", JSON.stringify(ok).slice(0, 500));
  process.exit(1);
}

for (const amps of [1e308, 1e150]) {
  const overflow = await runWasm({ deck: DECK, excitation: [[amps]] });
  if (overflow.status !== "error") {
    console.error(`expected ${amps} A excitation to return status 'error', got:`, overflow.status);
    process.exit(1);
  }
}
console.log("wasm behavioral check OK (finite solve ok, 1e308 and 1e150 A excitations rejected)");
