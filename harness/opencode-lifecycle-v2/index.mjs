import { Plugin } from "@opencode/plugin";
import { execFile } from "node:child_process";
import { join } from "node:path";
import { promisify } from "node:util";

const run = promisify(execFile);

export default Plugin.define({
  id: "framework-lifecycle",
  async setup(ctx) {
    const cwd = ctx.location.directory;
    const script = join(cwd, ".agent-managed/agent-engineering-framework/state/lifecycle.py");
    await ctx.session.hook("compaction", async (event) => {
      const { stdout } = await run("python3", [script, "before-compact"], {
        cwd, timeout: 15000, maxBuffer: 16384,
      });
      const result = JSON.parse(stdout);
      if (result.result === "DISABLED") return;
      if (result.result !== "CHECKPOINTED") throw new Error("Framework checkpoint failed");
      event.system.push({ type: "text", text: `Resume from ${result.state}. Canonical artifacts: ${result.references.join(", ")}` });
    });
  },
});
