import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { join } from "node:path";
import { existsSync } from "node:fs";

const execute = promisify(execFile);

export default async ({ directory }) => ({
  "experimental.session.compacting": async (_input, output) => {
    const script = join(directory, ".agent-managed/agent-engineering-framework/state/lifecycle.py");
    if (!existsSync(script)) throw new Error("Framework lifecycle runtime missing; sync installation before compaction");
    const { stdout: status } = await execute("python3", [script, "enabled"], { cwd: directory, timeout: 15000 });
    if (JSON.parse(status).result === "DISABLED") return;
    const { stdout: version } = await execute("opencode", ["--version"], { timeout: 5000 });
    if (!version.trim().startsWith("1.")) {
      throw new Error("Framework compaction hook requires OpenCode V1; use explicit lifecycle checkpoints on this runtime");
    }
    const { stdout } = await execute("python3", [script, "before-compact"], {
      cwd: directory,
      timeout: 15000,
      maxBuffer: 16384,
    });
    const result = JSON.parse(stdout);
    if (result.result === "DISABLED") return;
    if (result.result !== "CHECKPOINTED") throw new Error("Framework checkpoint failed before compaction");
    output.context.push(
      `Framework checkpoint: ${result.state}. Resume from canonical task state, not session history.`,
      ...result.references.map((path) => `Canonical artifact: ${path}`),
    );
  },
});
