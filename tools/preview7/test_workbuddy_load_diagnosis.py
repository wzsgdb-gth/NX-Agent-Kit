from datetime import datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workbuddy_load_diagnosis import diagnose

START = datetime(2026, 12, 31, 13, 5, 10)


def line(role, count, sec=10, session="private"):
    return (f'[2026/12/31 13:05:{sec:02d}.001] [Info] [pid=55] [CapabilityPreparation] '
            f'catalog session={session} {{"server":"nxak2-{role}","tools":{count}}}').encode()


FULL = [line("api", 7), line("runtime", 40), line("background", 7)]


class LoadDiagnosis(unittest.TestCase):
    def test_075_requires_four_connectors(self):
        rows = [line("api", 7), line("runtime", 45), line("background", 7)]
        self.assertEqual(diagnose(rows, START, version="0.7.75")["missing"], ["nxak2-live"])
        self.assertTrue(diagnose(rows, START, version="0.7.67")["menu_matches"])
        rows.append(line("live", 7))
        self.assertTrue(diagnose(rows, START, version="0.7.75")["menu_matches"])
        with self.assertRaises(ValueError):
            diagnose(rows, START, version="0.7.76")

    def test_no_evidence_is_not_failure(self):
        r = diagnose([b"echo " + FULL[0], line("api", 7, 9), line("other", 1)], START)
        self.assertEqual(r["state"], "no_evidence")
        self.assertEqual(r["reported_handshake"], "unknown")

    def test_zero_tools_with_good_stdio(self):
        r = diagnose([line(k, 0) for k in ("api", "runtime", "background")], START, "passed")
        self.assertEqual(r["state"], "catalog_missing")
        self.assertEqual(len(r["empty"]), 3)
        self.assertFalse(r["missing"])
        self.assertIn("workbuddy", r["next_action"])
        self.assertNotIn("private", str(r))

    def test_partial_distinguishes_absent_and_wrong_count(self):
        r = diagnose([line("api", 7), line("runtime", 7)], START)
        self.assertEqual(r["state"], "catalog_partial")
        self.assertEqual(r["missing"], ["nxak2-background"])
        self.assertEqual(r["mismatched"], ["nxak2-runtime"])

    def test_no_stale_or_cross_session_union(self):
        for head in (line("api", 7, 9), line("api", 7, session="previous", sec=10)):
            r = diagnose([head, line("runtime", 40, 11), line("background", 7, 11)], START)
            self.assertEqual(r["state"], "catalog_partial")

    def test_matching_counts_do_not_verify_client_calls(self):
        r = diagnose(FULL, START, "passed")
        self.assertEqual(r["state"], "catalog_complete")
        self.assertFalse(r["client_call_verified"])
        self.assertFalse(r["cutover_allowed"])

    def test_independent_failure_does_not_erase_client_counts(self):
        r = diagnose(FULL, START, "failed")
        self.assertEqual(r["state"], "handshake_failed")
        self.assertEqual(r["catalog_state"], "catalog_complete")
        self.assertEqual(r["counts"]["nxak2-background"], 7)
        self.assertFalse(r["cutover_allowed"])

    def test_reject_invalid_input(self):
        with self.assertRaises(ValueError):
            diagnose(FULL, START, "unsupported")
        with self.assertRaises(ValueError):
            diagnose(FULL, START.astimezone())

    def test_starting_only_recommends_catalog_refresh(self):
        warning = (b'[2026/12/31 13:05:10.000] [Warning] [pid=55] [cbc-kw=MCP] [MCP] [SDK MCP] '
                   b'Failed to listTools from server "nxak2-runtime": MCP error -32603: MCP error -32603: '
                   b'MCP server nxak2-runtime is starting; tool catalog unavailable')
        rows = [FULL[0], line("runtime", 0), FULL[2]]
        report = diagnose([warning, *rows], START)
        self.assertEqual(report["next_action"], "wait_then_refresh_catalog_only")
        self.assertEqual(report["service_signals"], {"nxak2-runtime": "starting"})
        other = warning.replace(b"starting", b"unavailable")
        self.assertEqual(diagnose(rows + [other], START)["next_action"], "check_workbuddy_service_availability")
        for extra in ([warning, other], [warning.replace(b"pid=55", b"pid=56")],
                      [warning, line("api", 7, session="another")], [b"echo " + warning]):
            self.assertFalse(diagnose(extra + rows, START)["service_signals"])

    def test_wait_only_for_new_snapshots(self):
        from unittest.mock import Mock, patch
        from workbuddy_load_diagnosis import observe
        complete = diagnose(FULL, START)
        empty = diagnose([], START)
        unavailable = diagnose([line("api", 0)], START)
        with patch("workbuddy_load_diagnosis.time.sleep") as sleep:
            fetch = Mock(side_effect=[empty, complete])
            self.assertEqual(observe(fetch, 10), complete)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(observe(lambda: unavailable, 10), unavailable)
            self.assertEqual(observe(lambda: empty, 0), empty)
            sleep.assert_called_once()

    def test_receipts_separate_from_catalog(self):
        from workbuddy_load_diagnosis import CALLS, with_calls, receipts
        since = datetime.fromisoformat("2026-12-31T05:32:00+00:00").astimezone().replace(tzinfo=None)
        rows = [(f"[2026-12-31T05:33:10.001Z] [pid=55] rpc.notifyToolCallUpdate toolCallId=a sessionId=b "
                 f"prefixedToolName=mcp__{key}__{method} result=" + '{"isError":false,"private":1}').encode()
                for key, method in CALLS.items()]
        current = diagnose([FULL[0], line("runtime", 45), FULL[2], line("live", 7)], START, version="0.7.75")
        self.assertFalse(with_calls(current, rows, since)["client_call_verified"])
        live = rows[0].replace(b"nxak2-api__dev_environment", b"nxak2-live__nxak_live_select")
        self.assertTrue(with_calls(current, [*rows, live], since)["client_call_verified"])
        report = with_calls(diagnose(FULL, START), rows, since)
        self.assertTrue(report["client_call_verified"])
        self.assertFalse(report["cutover_allowed"])
        self.assertNotIn("private", str(report))
        self.assertFalse(receipts([b"echo " + rows[0], rows[1].replace(b"nxak2", b"old"),
                                   rows[2].replace(b"05:33", b"05:30")], since))
        failed = rows[1].replace(b"false", b"true").replace(b"05:33", b"05:34")
        self.assertFalse(with_calls(diagnose(FULL, START), rows + [failed], since)["client_call_verified"])
        self.assertFalse(with_calls(diagnose(FULL, START), rows[:2], since)["client_call_verified"])
