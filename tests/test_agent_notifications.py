"""Unit tests for agent_notifications core, formatting, visuals, and inbox store."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agent_notifications import core
from agent_notifications.store import AgentInbox


class TestFormattingAndVisuals(unittest.TestCase):
    def test_no_agent_name_in_title_and_dedup_workspace_project(self) -> None:
        title, body = core.format_notification(
            detail="Refactored renderer",
            workspace="api-service",
            app="Terminator",
            project="api-service",
            status_kind="done",
        )
        self.assertEqual(title, "[api-service]")
        self.assertNotIn("Claude", title)
        self.assertNotIn("Codex", title)
        self.assertIn("<b>Done</b>", body)

    def test_markup_escaping_in_body(self) -> None:
        _title, body = core.format_notification(
            detail="Check <script>&test",
            workspace="web-app",
            app="VS Code",
            project="dashboard-ui",
            status_kind="permission",
        )
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;&amp;test", body)
        self.assertIn("<b>Permission</b>", body)

    def test_format_card_fields_metadata(self) -> None:
        fields = core.format_card_fields(
            detail="Task completed.",
            workspace="ml-pipeline",
            app="Claude Desktop",
            project="trainer",
            session_name="Worker 1",
            tmux_label="main:2(run)",
            source_node="login01",
            status_kind="done",
        )
        self.assertEqual(fields["title"], "[ml-pipeline] · Worker 1")
        self.assertEqual(fields["subject"], "Worker 1")
        self.assertIn("trainer", fields["meta"])
        self.assertIn("tmux main:2(run)", fields["meta"])
        self.assertIn("node login01", fields["meta"])
        self.assertEqual(fields["detail"], "")

    def test_pure_python_project_name(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "my-repo")
            nested = os.path.join(repo, "src", "pkg")
            os.makedirs(nested)
            os.makedirs(os.path.join(repo, ".git"))
            with open(os.path.join(repo, ".git", "HEAD"), "w", encoding="utf-8") as hf:
                hf.write("ref: refs/heads/main\n")
            self.assertEqual(core.get_project_name(nested), "my-repo")
            plain = os.path.join(td, "plain-dir")
            os.makedirs(plain)
            self.assertEqual(core.get_project_name(plain), "plain-dir")
        self.assertEqual(core.get_project_name(os.path.expanduser("~")), "~")

    def test_extract_context_env_strips_secrets(self) -> None:
        safe = core.extract_context_env(
            {
                "TERMINATOR_UUID": "urn:uuid:123",
                "TMUX": "/tmp/tmux-1000/default,1,0",
                "OPENAI_API_KEY": "sk-secret",
                "GITHUB_TOKEN": "ghp-secret",
                "AWS_SECRET_ACCESS_KEY": "secret",
            }
        )
        self.assertIn("TERMINATOR_UUID", safe)
        self.assertIn("TMUX", safe)
        self.assertNotIn("OPENAI_API_KEY", safe)
        self.assertNotIn("GITHUB_TOKEN", safe)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", safe)

    def test_visuals_remote_and_local(self) -> None:
        v_local = core.get_notification_visuals("claude", "complete", app="VS Code")
        self.assertEqual(v_local["app_name"], "VS Code")
        v_remote = core.get_notification_visuals("codex", "attention", app="", cluster="cluster-a")
        self.assertEqual(v_remote["app_name"], "cluster-a · SSH")

    def test_ignored_wm_classes_include_our_ui(self) -> None:
        for cls in ("agent-notify-bar", "agent-notify-toast", "agent-notify-back"):
            self.assertIn(cls, core.IGNORED_WM_CLASSES)


class TestAgentInbox(unittest.TestCase):
    def test_add_sort_remove_for_target_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "inbox.json")
            inbox = AgentInbox(path=path, max_items=10)
            a = inbox.add(
                {
                    "event_kind": "complete",
                    "workspace": "Main",
                    "title": "[Main]",
                    "ts": 100.0,
                    "target": {"xid": 111},
                }
            )
            b = inbox.add(
                {
                    "event_kind": "attention",
                    "workspace": "web-app",
                    "title": "[web-app]",
                    "ts": 90.0,
                    "target": {"xid": 222},
                }
            )
            # Attention sorts first even if older
            items = inbox.list_items("all")
            self.assertEqual([it["id"] for it in items], [b["id"], a["id"]])
            self.assertEqual(inbox.counts(), (2, 1, 1))

            removed = inbox.remove_for_target(xid=222)
            self.assertEqual(removed, [b["id"]])
            self.assertEqual(inbox.counts(), (1, 0, 1))

            # Reload from disk
            inbox2 = AgentInbox(path=path, max_items=10)
            self.assertEqual(inbox2.counts(), (1, 0, 1))
            self.assertEqual(inbox2.clear(), 1)
            self.assertEqual(inbox2.counts(), (0, 0, 0))
            # Undo clear restores items
            self.assertEqual(inbox2.restore_cleared(), 1)
            self.assertEqual(inbox2.counts(), (1, 0, 1))

    def test_coalescing_and_attention_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "inbox.json")
            inbox = AgentInbox(path=path)
            sk = core.build_source_key("claude", session_id="sess-1")
            a = inbox.add(
                {
                    "source_key": sk,
                    "agent_key": "claude",
                    "event_kind": "complete",
                    "status_kind": "done",
                    "workspace": "web-app",
                    "title": "[web-app] · site",
                    "detail": "First pass",
                    "target": {"xid": 500, "tmux_pane": "%1"},
                }
            )
            b = inbox.add(
                {
                    "source_key": sk,
                    "agent_key": "claude",
                    "event_kind": "complete",
                    "status_kind": "done",
                    "workspace": "web-app",
                    "title": "[web-app] · site",
                    "detail": "Second pass",
                    "target": {"xid": 500, "tmux_pane": "%1"},
                }
            )
            self.assertEqual(a["id"], b["id"])
            self.assertEqual(b["count"], 2)
            self.assertTrue(b.get("coalesced"))
            self.assertEqual(inbox.counts(), (1, 0, 1))

            # Attention upgrades existing complete card for the same source_key
            c = inbox.add(
                {
                    "source_key": sk,
                    "agent_key": "claude",
                    "event_kind": "attention",
                    "status_kind": "permission",
                    "workspace": "web-app",
                    "title": "[web-app] · site",
                    "detail": "Approve cmd?",
                    "target": {"xid": 500, "tmux_pane": "%1"},
                }
            )
            self.assertEqual(a["id"], c["id"])
            self.assertEqual(c["count"], 3)
            self.assertEqual(inbox.counts(), (1, 1, 0))

            # Complete does NOT downgrade an unresolved attention card
            d = inbox.add(
                {
                    "source_key": sk,
                    "agent_key": "claude",
                    "event_kind": "complete",
                    "status_kind": "done",
                    "workspace": "web-app",
                    "title": "[web-app] · site",
                    "detail": "Done after?",
                    "target": {"xid": 500, "tmux_pane": "%1"},
                }
            )
            self.assertNotEqual(c["id"], d["id"])
            self.assertEqual(inbox.counts(), (2, 1, 1))

    def test_multi_agent_same_window_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "inbox.json")
            inbox = AgentInbox(path=path)
            sk_a = core.build_source_key("claude", session_id="agent-a")
            sk_b = core.build_source_key("claude", session_id="agent-b")
            sk_c = core.build_source_key("codex", session_id="agent-c")
            self.assertEqual(len({sk_a, sk_b, sk_c}), 3)

            ca = inbox.add({"source_key": sk_a, "agent_key": "claude", "event_kind": "complete", "ts": 1.0, "target": {"xid": 999}})
            cb = inbox.add({"source_key": sk_b, "agent_key": "claude", "event_kind": "complete", "ts": 2.0, "target": {"xid": 999}})
            cc = inbox.add({"source_key": sk_c, "agent_key": "codex", "event_kind": "attention", "ts": 3.0, "target": {"xid": 999}})
            # All 3 remain distinct cards even though they share xid=999
            self.assertEqual(inbox.counts(), (3, 1, 2))

            # Dwelling on a multi-agent non-pane window clears NOTHING
            removed_dwell = inbox.remove_for_window_dwell(xid=999, exclude_recent_secs=0.0)
            self.assertEqual(removed_dwell, [])
            self.assertEqual(inbox.counts(), (3, 1, 2))

            # Clicking Agent A removes ONLY Agent A
            inbox.remove_by_source_key(sk_a)
            self.assertEqual(sorted(it["id"] for it in inbox.list_items()), sorted([cb["id"], cc["id"]]))

            # Still 2 agents in window -> dwell still clears nothing
            self.assertEqual(inbox.remove_for_window_dwell(xid=999, exclude_recent_secs=0.0), [])

            # Remove Agent B -> only Agent C left -> now dwell clears Agent C
            inbox.remove_by_source_key(sk_b)
            self.assertEqual(inbox.remove_for_window_dwell(xid=999, exclude_recent_secs=0.0), [cc["id"]])
            self.assertEqual(inbox.counts(), (0, 0, 0))

    def test_terminator_split_pane_dwell_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "inbox.json")
            inbox = AgentInbox(path=path)
            t1 = {"xid": 777, "terminator_uuid": "urn:uuid:pane-a", "terminator_dbus": "net.tenshu.T", "terminator_dbus_path": "/net/tenshu/Terminator2"}
            t2 = {"xid": 777, "terminator_uuid": "urn:uuid:pane-b", "terminator_dbus": "net.tenshu.T", "terminator_dbus_path": "/net/tenshu/Terminator2"}
            a = inbox.add({"source_key": core.build_source_key("claude", target=t1), "agent_key": "claude", "ts": 1.0, "target": t1})
            b = inbox.add({"source_key": core.build_source_key("claude", target=t2), "agent_key": "claude", "ts": 1.0, "target": t2})
            removed = inbox.remove_for_window_dwell(
                xid=777,
                exclude_recent_secs=0.0,
                terminator_focused_check=lambda _n, _p: "urn:uuid:pane-a",
            )
            self.assertEqual(removed, [a["id"]])
            self.assertEqual([it["id"] for it in inbox.list_items()], [b["id"]])

    def test_build_source_key_remote_ssh_distinguishes_projects(self) -> None:
        k1 = core.build_source_key("codex", cluster="cluster-a", source_node="login01", project="projA", tmux_ctx="s:1")
        k2 = core.build_source_key("codex", cluster="cluster-a", source_node="login01", project="projB", tmux_ctx="s:1")
        self.assertNotEqual(k1, k2)

    def test_tmux_active_check_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "inbox.json")
            inbox = AgentInbox(path=path)
            i1 = inbox.add(
                {
                    "event_kind": "complete",
                    "ts": 1.0,
                    "target": {"xid": 10, "tmux_socket": "/tmp/s", "tmux_pane": "%1"},
                }
            )
            i2 = inbox.add(
                {
                    "event_kind": "complete",
                    "ts": 1.0,
                    "target": {"xid": 10, "tmux_socket": "/tmp/s", "tmux_pane": "%2"},
                }
            )
            removed = inbox.remove_for_target(
                xid=10,
                tmux_active_check=lambda _sock, pane: pane == "%1",
            )
            self.assertEqual(removed, [i1["id"]])
            self.assertEqual([it["id"] for it in inbox.list_items()], [i2["id"]])


if __name__ == "__main__":
    unittest.main()
