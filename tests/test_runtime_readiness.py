from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "state"))

from runtime_readiness import (  # noqa: E402
    Candidate,
    ProbeResponse,
    ReadinessProbe,
    SYNTHETIC_PAYLOAD,
)


class FakeTransport:
    def __init__(self, response: ProbeResponse | Exception):
        self.response = response
        self.calls: list[tuple[Candidate, dict]] = []

    def probe(self, candidate, payload):
        self.calls.append((candidate, dict(payload)))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class MappingTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls: list[tuple[Candidate, dict]] = []

    def probe(self, candidate, payload):
        self.calls.append((candidate, dict(payload)))
        return self.responses[candidate]


class RuntimeReadinessTest(unittest.TestCase):
    def test_discovery_does_not_become_responsive_and_authorized_probe_is_fixed(self):
        candidate = Candidate("openai", "model", approved=True)
        transport = FakeTransport(ProbeResponse(200))
        readiness = ReadinessProbe(transport, clock=lambda: 100.0)
        self.assertEqual("unverified", readiness.probe([candidate])[0].state)
        self.assertEqual((), tuple(transport.calls))
        self.assertEqual("responsive", readiness.probe([candidate], authorized=True)[0].state)
        self.assertEqual(SYNTHETIC_PAYLOAD, transport.calls[0][1])

    def test_unapproved_candidate_is_never_sent(self):
        transport = FakeTransport(ProbeResponse(200))
        result = ReadinessProbe(transport, clock=lambda: 0).probe(
            [Candidate("openai", "model")], authorized=True
        )
        self.assertEqual("unapproved", result[0].state)
        self.assertFalse(transport.calls)

    def test_retry_after_delta_and_expiry(self):
        now = [10.0]
        candidate = Candidate("p", "m", approved=True)
        transport = FakeTransport(ProbeResponse(429, {"Retry-After": "5"}))
        probe = ReadinessProbe(transport, clock=lambda: now[0])
        self.assertEqual(15.0, probe.probe([candidate], authorized=True)[0].retry_at)
        self.assertEqual("cooldown", probe.probe([candidate], authorized=True)[0].state)
        now[0] = 15.0
        transport.response = ProbeResponse(200)
        self.assertEqual("responsive", probe.probe([candidate], authorized=True)[0].state)

    def test_retry_after_http_date(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
        date = "Thu, 01 Jan 2026 00:00:10 GMT"
        candidate = Candidate("p", "m", approved=True)
        result = ReadinessProbe(FakeTransport(ProbeResponse(429, {"Retry-After": date})), clock=lambda: now).probe(
            [candidate], authorized=True
        )[0]
        self.assertEqual(now + 10, result.retry_at)

    def test_verified_group_cooldown_is_shared_but_unknown_scope_is_candidate_only(self):
        now = [0.0]
        first = Candidate("p", "a", approved=True, quota_group="g", quota_identity="acct", quota_scope="org")
        second = Candidate("p", "b", approved=True, quota_group="g", quota_identity="acct", quota_scope="org")
        transport = FakeTransport(ProbeResponse(429, {"Retry-After": "10"}, "acct", "org"))
        probe = ReadinessProbe(transport, clock=lambda: now[0])
        result = probe.probe([first, second], authorized=True)
        self.assertEqual(["rate_limited", "cooldown"], [item.state for item in result])

        now[0] = 20
        transport.response = ProbeResponse(429, {"Retry-After": "10"}, "acct", "different")
        self.assertEqual("rate_limited", probe.probe([first], authorized=True)[0].state)
        self.assertEqual("rate_limited", probe.probe([second], authorized=True)[0].state)

    def test_verified_cooldown_key_includes_provider_identity_and_scope(self):
        now = [0.0]
        first = Candidate("provider-a", "first", approved=True, quota_group="shared", quota_identity="acct-a", quota_scope="org")
        different_identity = Candidate(
            "provider-a", "identity", approved=True, quota_group="shared", quota_identity="acct-b", quota_scope="org"
        )
        different_scope = Candidate(
            "provider-a", "scope", approved=True, quota_group="shared", quota_identity="acct-a", quota_scope="team"
        )
        different_provider = Candidate(
            "provider-b", "provider", approved=True, quota_group="shared", quota_identity="acct-a", quota_scope="org"
        )
        transport = MappingTransport(
            {
                first: ProbeResponse(429, {"Retry-After": "10"}, "acct-a", "org"),
                different_identity: ProbeResponse(200),
                different_scope: ProbeResponse(200),
                different_provider: ProbeResponse(200),
            }
        )
        probe = ReadinessProbe(transport, clock=lambda: now[0])

        result = probe.probe(
            [first, different_identity, different_scope, different_provider], authorized=True
        )
        self.assertEqual(
            ["rate_limited", "responsive", "responsive", "responsive"],
            [item.state for item in result],
        )
        self.assertEqual(
            [first, different_identity, different_scope, different_provider],
            [candidate for candidate, _ in transport.calls],
        )

        transport.calls.clear()
        result = probe.probe(
            [first, different_identity, different_scope, different_provider], authorized=True
        )
        self.assertEqual(
            ["cooldown", "responsive", "responsive", "responsive"],
            [item.state for item in result],
        )
        self.assertEqual(
            [different_identity, different_scope, different_provider],
            [candidate for candidate, _ in transport.calls],
        )

    def test_mismatched_quota_proof_only_cools_responding_candidate(self):
        now = [0.0]
        first = Candidate("provider", "first", approved=True, quota_group="shared", quota_identity="acct", quota_scope="org")
        peer = Candidate("provider", "peer", approved=True, quota_group="shared", quota_identity="acct", quota_scope="org")
        transport = MappingTransport(
            {
                first: ProbeResponse(429, {"Retry-After": "10"}, "other-acct", "org"),
                peer: ProbeResponse(200),
            }
        )
        probe = ReadinessProbe(transport, clock=lambda: now[0])

        result = probe.probe([first, peer], authorized=True)
        self.assertEqual(["rate_limited", "responsive"], [item.state for item in result])
        self.assertEqual([first, peer], [candidate for candidate, _ in transport.calls])

        transport.calls.clear()
        result = probe.probe([first, peer], authorized=True)
        self.assertEqual(["cooldown", "responsive"], [item.state for item in result])
        self.assertEqual([peer], [candidate for candidate, _ in transport.calls])

    def test_unknown_scope_429_cooldown_does_not_cross_quota_identity_on_same_model(self):
        now = [0.0]
        responder = Candidate("p", "m", approved=True, quota_group="g", quota_identity="acct-a", quota_scope="org")
        other_identity = Candidate("p", "m", approved=True, quota_group="g", quota_identity="acct-b", quota_scope="org")
        transport = MappingTransport(
            {
                responder: ProbeResponse(429, {"Retry-After": "10"}),
                other_identity: ProbeResponse(200),
            }
        )
        probe = ReadinessProbe(transport, clock=lambda: now[0])

        result = probe.probe([responder, other_identity], authorized=True)
        self.assertEqual(["rate_limited", "responsive"], [item.state for item in result])
        self.assertEqual([responder, other_identity], [candidate for candidate, _ in transport.calls])

        transport.calls.clear()
        result = probe.probe([responder, other_identity], authorized=True)
        self.assertEqual(["cooldown", "responsive"], [item.state for item in result])
        self.assertEqual([other_identity], [candidate for candidate, _ in transport.calls])

    def test_mismatched_scope_429_cooldown_does_not_cross_quota_scope_on_same_model(self):
        now = [0.0]
        responder = Candidate("p", "m", approved=True, quota_group="g", quota_identity="acct-a", quota_scope="org")
        other_scope = Candidate("p", "m", approved=True, quota_group="g", quota_identity="acct-a", quota_scope="team")
        transport = MappingTransport(
            {
                responder: ProbeResponse(429, {"Retry-After": "10"}, "acct-a", "team"),
                other_scope: ProbeResponse(200),
            }
        )
        probe = ReadinessProbe(transport, clock=lambda: now[0])

        result = probe.probe([responder, other_scope], authorized=True)
        self.assertEqual(["rate_limited", "responsive"], [item.state for item in result])
        self.assertEqual([responder, other_scope], [candidate for candidate, _ in transport.calls])

        transport.calls.clear()
        result = probe.probe([responder, other_scope], authorized=True)
        self.assertEqual(["cooldown", "responsive"], [item.state for item in result])
        self.assertEqual([other_scope], [candidate for candidate, _ in transport.calls])

    def test_failure_does_not_expose_raw_transport_error(self):
        secret = "token=do-not-log"
        result = ReadinessProbe(FakeTransport(RuntimeError(secret)), clock=lambda: 0).probe(
            [Candidate("p", "m", approved=True)], authorized=True
        )[0]
        self.assertNotIn(secret, repr(result))
        self.assertEqual("RuntimeError", result.reason)


if __name__ == "__main__":
    unittest.main()
