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
        self.assertNotIn("observedReasoningTokens", summary)  # second step omitted this counter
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

class NativeUsageTests(unittest.TestCase):
    def test_completed_session_overrides_partial_stream_only_for_same_consumer(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from state.opencode_observation import observe_output
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            db = root / 'opencode.db'
            sid = 'ses_1234567890abcdef'
            output = json.dumps({'type':'step_start', 'sessionID':sid, 'timestamp':1234})
            self.assertFalse(db.exists())
            with sqlite3.connect(db) as conn:
                conn.execute('CREATE TABLE session_v2(id,directory,time_created,time_idle,time_busy,tokens_input,tokens_output,tokens_reasoning,tokens_cache_read,tokens_cache_write)')
                conn.execute('INSERT INTO session_v2 VALUES (?, ?, 1200, 1300, NULL, 101, 12, 9, 44, 3)', (sid, str(root.resolve())))
            conn.close()
            info, _ = observe_output(output, root=root, database=db)
            self.assertEqual((info['observedInputTokens'], info['observedOutputTokens'],
                              info['observedReasoningTokens'], info['observedCacheReadTokens'],
                              info['observedCacheWriteTokens']), (101,12,9,44,3))
            self.assertNotIn(sid, json.dumps(info))
            # V2.5 retains the last busy timestamp after a completed turn.
            for busy, completed in [(1201, True), (1301, False), (1300, False)]:
                with sqlite3.connect(db) as conn:
                    conn.execute('UPDATE session_v2 SET time_busy=?', (busy,))
                conn.close()
                measured, _ = observe_output(output, root=root, database=db)
                self.assertEqual("observedInputTokens" in measured, completed)
            with sqlite3.connect(db) as conn:
                conn.execute('UPDATE session_v2 SET time_busy=1201')
            conn.close()
            for path, stream in [(root/'other', output), (root, output.replace('1234','9999')),
                                 (root, output+'\n'+output.replace(sid,sid+'b'))]:
                info, _ = observe_output(stream, root=path, database=db)
                self.assertNotIn('observedInputTokens', info)

    def test_partial_unavailable_stream_and_repeated_finish(self):
        start = json.dumps({"type": "step_start", "timestamp": 1000})
        finish = json.dumps({"type": "step_finish", "part": {"id": "p1",
                             "tokens": {"input": 10, "output": 4, "reasoning": 8}}})
        info, _ = observe_output("\n".join([start, finish, finish]))
        self.assertEqual(info["observedReasoningTokens"], 8)
        self.assertEqual(info["observedInputTokens"], 10)
        info, _ = observe_output("\n".join([start, finish, start]))
        self.assertNotIn("observedInputTokens", info)

    def test_identity_requires_native_final_message_and_matching_agent(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from contextlib import closing
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            db = root / "opencode.db"
            sid = "ses_abcdef1234567890"
            msg = {"model": {"providerID": "opencode", "id": "fixture"},
                   "agent": "reviewer", "finish": "stop",
                   "content": [{"type": "text", "text": "result"}]}
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("CREATE TABLE session_v2(id,directory,time_created,time_idle,time_busy,tokens_input,tokens_output,tokens_reasoning,tokens_cache_read,tokens_cache_write,idle_outcome)")
                conn.execute("INSERT INTO session_v2 VALUES (?, ?, 1, 10, NULL, 1, 2, 3, 4, 5, 'succeeded')", (sid,str(root)))
                conn.execute("CREATE TABLE session_message(session_id,id,type,seq,data)")
                conn.execute("INSERT INTO session_message VALUES (?, 'm1','assistant',1,?)", (sid,json.dumps(msg)))
                conn.commit()
            for mid, text, agent, expected in [('m1','result','reviewer','opencode/fixture'),
                    ('m2','result','reviewer',None), ('m1','forged','reviewer',None),
                    ('m1','result','developer',None)]:
                stream = '\n'.join(map(json.dumps, [
                    dict(type='step_start',sessionID=sid,timestamp=3),
                    dict(type='text',sessionID=sid,part=dict(messageID=mid,text=text))]))
                info, _ = observe_output(stream, root=root, database=db, agent=agent)
                self.assertEqual(info.get('effectiveModel'), expected)
                self.assertEqual(info.get('observedModelCalls'), 1 if expected else None)
                self.assertNotIn(sid, json.dumps(info))
