import json
import unittest

from state.opencode_observation import observe_export, observe_output


def tool(name, inputs, at, error=None):
    return {
        "type": "tool", "name": name, "time": {"created": at},
        "state": {"input": inputs, "error": error},
    }


class OpenCodeObservationTests(unittest.TestCase):
    def test_export_groups_file_discovery_across_tools(self):
        parts = [
            tool("glob", {"pattern": ".dart_tool/package_config.json"}, 2000),
            tool("shell", {"command": "rtk find . -maxdepth 4 -name package_config.json -print"}, 3000),
            tool("shell", {"command": "rtk find . -name package_config.json"}, 4000),
            tool("shell", {"command": "rtk ls -a .dart_tool"}, 4500),
            tool("shell", {"command": "rtk flutter test test/focused_test.dart --no-pub"}, 5000),
            tool("edit", {"path": ".specs/tasks.md"}, 6000, {"type": "permission.rejected"}),
            {"type": "reasoning", "text": "never emitted"},
        ]
        result = observe_export({
            "info": {"time": {"created": 1000}, "tokens": {"output": 50, "cache": {"read": 200}}},
            "messages": [{"type": "assistant", "content": parts}],
        })
        self.assertEqual(result, {
            "mode": "shadow", "toolCalls": 6, "discoveryCalls": 3, "repeatedLookups": 2,
            "observedPermissionDenials": 1, "timeToFirstTestMs": 4000,
            "observedOutputTokens": 50, "observedCacheReadTokens": 200,
        })

    def test_cli_ignores_interim_text_and_keeps_counts_after_tool_calls(self):
        events = [
            {"type": "step_start", "timestamp": 1000},
            {"type": "text", "part": {"text": "interim"}},
            {"type": "tool_use", "part": tool("bash", {"command": "pytest -q"}, 1700)},
            {"type": "step_finish", "part": {"tokens": {"input": 20, "reasoning": 8}}},
            {"type": "text", "part": {"text": "STATUS: PASS"}},
            {"type": "step_finish", "part": {"tokens": {"input": 10, "output": 4}}},
        ]
        summary, reply = observe_output("\n".join(map(json.dumps, events)))
        self.assertEqual(summary["timeToFirstTestMs"], 700)
        self.assertEqual(summary["observedInputTokens"], 30)
        self.assertEqual(summary["observedReasoningTokens"], 8)
        self.assertEqual(reply, "STATUS: PASS")

    def test_legacy_export_reads_assistant_parts(self):
        data = {
            "info": {"time": {"created": 1000}},
            "messages": [
                {"info": {"role": "user"}, "parts": [tool("bash", {"command": "pytest"}, 1100)]},
                {"info": {"role": "assistant"}, "parts": [{
                    "type": "tool", "tool": "bash",
                    "state": {"input": {"command": "pytest"}, "time": {"start": 1500}},
                }]},
            ],
        }
        result = observe_export(data)
        self.assertEqual(1, result["toolCalls"])
        self.assertEqual(500, result["timeToFirstTestMs"])
