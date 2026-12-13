"""Pure activity-digest tests using exclusively fictional project snapshots."""

import json
import unittest
from copy import deepcopy

from city.bridge import activity_digest


KINDS = ("message", "job", "note", "judgment", "approval")


def snapshot():
    return {
        "p": "fictional-orbit",
        "me": {"who": "agent-a"},
        "message": [],
        "job": [],
        "note": [],
        "judgment": [],
        "approval": [],
    }


def row(seq, **values):
    return {
        "seq": seq,
        "p": "fictional-orbit",
        "id": f"fictional-{seq}",
        "created": 1700000000,
        "updated": 1700000000,
        **values,
    }


def populated():
    view = snapshot()
    view["message"] = [
        row(1, c="lab", who="agent-b", body="First observation"),
        row(2, c="lab", who="agent-b", body="@agent-a please review"),
    ]
    view["job"] = [
        row(1, who="agent-a", state="queued", request="Check sample"),
        row(2, who="agent-b", state="running", request="Compare samples"),
    ]
    view["note"] = [
        row(1, title="Sample record", rev=1, body="First version"),
        row(2, title="Sample record", rev=2, body="Second version"),
    ]
    view["judgment"] = [
        row(1, who="agent-b", verdict="needs review"),
    ]
    view["approval"] = [
        row(1, state="pending", question="Use synthetic sample?"),
    ]
    return view


def signatures(page):
    return [
        (event["kind"], event["seq"], event["change"])
        for event in page["events"]
    ]


class ActivityDigestTests(unittest.TestCase):
    def test_empty_view(self):
        result = activity_digest(snapshot())
        self.assertEqual(result["events"], [])
        self.assertFalse(result["has_more"])
        self.assertTrue(all(value == 0 for value in result["counts"].values()))
        self.assertEqual(result["current"]["my_open_jobs"]["count"], 0)
        self.assertEqual(result["current"]["unresolved_approvals"]["count"], 0)

    def test_all_collections_and_personal_context(self):
        result = activity_digest(populated())
        self.assertEqual(len(result["events"]), 8)
        self.assertEqual(result["counts"]["message"], 2)
        self.assertEqual(result["counts"]["mentions"], 1)
        self.assertEqual(result["counts"]["my_jobs"], 1)
        self.assertEqual(result["counts"]["note"], 2)
        self.assertEqual(result["counts"]["judgment"], 1)
        self.assertEqual(result["counts"]["approval"], 1)
        self.assertEqual(result["counts"]["state_changes"], 0)
        self.assertFalse(result["has_more"])

        notes = [item for item in result["events"] if item["kind"] == "note"]
        self.assertEqual([item["revision"] for item in notes], [1, 2])

        context = result["current"]
        self.assertEqual(context["my_open_jobs"]["count"], 1)
        self.assertEqual(context["my_open_jobs"]["items"][0]["who"], "agent-a")
        self.assertEqual(context["unresolved_approvals"]["count"], 1)
        self.assertTrue(context["unresolved_approvals"]["items"][0]["unresolved"])

    def test_foreign_project_rows_never_affect_digest(self):
        clean = populated()
        mixed = deepcopy(clean)

        for kind in KINDS:
            for seq in (1, 999999):
                mixed[kind].append(
                    row(
                        seq,
                        p="fictional-elsewhere",
                        who="agent-a",
                        state="pending",
                        body="FOREIGN_SENTINEL",
                        title="FOREIGN_SENTINEL",
                        question="FOREIGN_SENTINEL",
                        targets=["agent-a"],
                    )
                )

        result = activity_digest(mixed)
        self.assertEqual(result, activity_digest(clean))
        self.assertNotIn("FOREIGN_SENTINEL", json.dumps(result))
        self.assertNotIn("fictional-elsewhere", json.dumps(result))

        mixed["message"].append(row(3, body="Visible addition"))
        next_page = activity_digest(mixed, result["cursor"])
        self.assertEqual(signatures(next_page), [("message", 3, "new")])

    def test_missing_project_is_not_treated_as_current(self):
        view = snapshot()
        for kind in KINDS:
            view[kind].append({"seq": 1, "body": "UNSCOPED_SENTINEL"})
        result = activity_digest(view)
        self.assertEqual(result["events"], [])
        self.assertNotIn("UNSCOPED_SENTINEL", json.dumps(result))

    def test_no_delta_and_json_cursor_round_trip(self):
        view = populated()
        first = activity_digest(view)
        checkpoint = json.loads(json.dumps(first["cursor"]))
        second = activity_digest(view, checkpoint)

        self.assertEqual(second["events"], [])
        self.assertFalse(second["has_more"])
        self.assertTrue(all(value == 0 for value in second["counts"].values()))
        self.assertEqual(second["cursor"], checkpoint)
        self.assertEqual(second["current"], first["current"])

    def test_same_second_insertions_and_mutations(self):
        view = populated()
        first = activity_digest(view)

        view["message"].append(row(3, c="lab", body="Same-second addition"))
        view["note"].append(row(3, title="Sample record", rev=3))
        view["judgment"].append(row(2, verdict="accepted"))
        view["job"][0]["state"] = "running"
        view["approval"][0]["state"] = "approved"

        second = activity_digest(view, first["cursor"])
        self.assertCountEqual(
            signatures(second),
            [
                ("message", 3, "new"),
                ("note", 3, "new"),
                ("judgment", 2, "new"),
                ("job", 1, "state_changed"),
                ("approval", 1, "state_changed"),
            ],
        )
        self.assertEqual(second["counts"]["state_changes"], 2)
        self.assertEqual(second["current"]["unresolved_approvals"]["count"], 0)

        view["job"][0]["state"] = "done"
        view["approval"][0]["state"] = "pending"
        third = activity_digest(view, second["cursor"])

        self.assertCountEqual(
            signatures(third),
            [
                ("job", 1, "state_changed"),
                ("approval", 1, "state_changed"),
            ],
        )
        self.assertEqual(third["current"]["my_open_jobs"]["count"], 0)
        self.assertEqual(third["current"]["unresolved_approvals"]["count"], 1)
        self.assertEqual(activity_digest(view, third["cursor"])["events"], [])

    def test_lower_rowid_state_change_after_newer_work(self):
        view = snapshot()
        view["job"] = [
            row(90, who="agent-b", state="done"),
            row(1, who="agent-a", state="queued"),
        ]
        first = activity_digest(view)
        self.assertEqual(first["cursor"]["seq"]["job"], 90)

        view["job"][1]["state"] = "running"
        second = activity_digest(view, first["cursor"])
        self.assertEqual(signatures(second), [("job", 1, "state_changed")])

    def test_mentions_use_complete_identity_and_explicit_targets(self):
        view = snapshot()
        view["message"] = [
            row(1, body="Report", targets=["agent-a"]),
            row(2, body="Report", targets='["agent-a"]'),
            row(3, body="Report", targets="agent-b,agent-a"),
            row(4, body="@agent-a, review."),
            row(5, body="@agent-ab please review"),
            row(6, body="@agent-a-extra"),
            row(7, body="sample@agent-a.example"),
            row(8, body="Report", targets=["agent-ab"]),
            row(9, body="No mention", targets=None),
        ]
        result = activity_digest(view)
        mentions = [item["seq"] for item in result["events"] if item["mention"]]
        self.assertEqual(mentions, [1, 2, 3, 4])
        self.assertEqual(result["counts"]["mentions"], 4)

    def test_pagination_delivers_every_row_once(self):
        view = snapshot()
        for kind in KINDS:
            view[kind] = [
                row(seq, who="agent-a", body=f"Sample {seq}", state="pending")
                for seq in (12, 1, 8, 4, 19, 2)
            ]

        expected = {(kind, seq, "new") for kind in KINDS for seq in (1, 2, 4, 8, 12, 19)}

        for limit in (1, 2, 3, 5, 7, 20, 50):
            with self.subTest(limit=limit):
                cursor = None
                received = []
                for _ in range(len(expected) + 1):
                    page = activity_digest(view, cursor, limit)
                    self.assertLessEqual(len(page["events"]), limit)
                    received.extend(signatures(page))
                    cursor = json.loads(json.dumps(page["cursor"]))
                    if not page["has_more"]:
                        break
                else:
                    self.fail("Pagination did not terminate")

                self.assertEqual(set(received), expected)
                self.assertEqual(len(received), len(expected))
                for kind in KINDS:
                    seqs = [seq for name, seq, _ in received if name == kind]
                    self.assertEqual(seqs, sorted(seqs))
                final = activity_digest(view, cursor, limit)
                self.assertEqual(final["events"], [])
                self.assertFalse(final["has_more"])

    def test_pagination_does_not_acknowledge_unreturned_changes(self):
        view = snapshot()
        view["job"] = [
            row(seq, who="agent-a", state="queued") for seq in range(1, 5)
        ]
        view["approval"] = [
            row(seq, state="pending") for seq in range(1, 5)
        ]
        first = activity_digest(view)

        for job in view["job"]:
            job["state"] = "running"
        for approval in view["approval"]:
            approval["state"] = "approved"

        view["job"].append(row(5, who="agent-a", state="queued"))
        view["approval"].append(row(5, state="pending"))

        page = activity_digest(view, first["cursor"], limit=1)
        self.assertTrue(page["has_more"])
        self.assertEqual(signatures(page), [("job", 1, "state_changed")])
        self.assertEqual(page["cursor"]["states"]["job"]["2"], "queued")
        self.assertEqual(page["cursor"]["states"]["approval"]["1"], "pending")
        self.assertNotIn("5", page["cursor"]["states"]["job"])

        received = signatures(page)
        for _ in range(10):
            if not page["has_more"]:
                break
            page = activity_digest(view, page["cursor"], limit=2)
            received.extend(signatures(page))

        self.assertFalse(page["has_more"])
        self.assertCountEqual(
            received,
            [
                (kind, seq, "state_changed")
                for kind in ("job", "approval")
                for seq in range(1, 5)
            ]
            + [("job", 5, "new"), ("approval", 5, "new")],
        )

    def test_changes_between_pages_remain_observable(self):
        view = snapshot()
        view["job"] = [
            row(1, who="agent-a", state="queued"),
            row(2, who="agent-a", state="queued"),
        ]
        first = activity_digest(view, limit=1)
        self.assertTrue(first["has_more"])
        view["job"][0]["state"] = "running"
        view["job"][1]["state"] = "done"

        second = activity_digest(view, first["cursor"], limit=2)
        self.assertEqual(
            signatures(second),
            [("job", 1, "state_changed"), ("job", 2, "new")],
        )
        self.assertEqual(
            [item["state"] for item in second["events"]], ["running", "done"]
        )
        self.assertFalse(second["has_more"])

    def test_invisible_mutable_rows_are_removed_from_checkpoint(self):
        view = populated()
        initial = activity_digest(view)
        hidden = deepcopy(view)
        hidden["job"] = []
        hidden["approval"] = []

        middle = activity_digest(hidden, initial["cursor"])
        self.assertEqual(middle["cursor"]["states"], {"job": {}, "approval": {}})
        self.assertEqual(middle["current"]["my_open_jobs"]["count"], 0)

        restored = activity_digest(view, middle["cursor"])
        self.assertCountEqual(
            signatures(restored),
            [("job", 1, "new"), ("job", 2, "new"), ("approval", 1, "new")],
        )

    def test_project_and_identity_mismatch_rejected(self):
        view = populated()
        cursor = activity_digest(view)["cursor"]

        another_project = deepcopy(view)
        another_project["p"] = "fictional-other"
        with self.assertRaises(ValueError):
            activity_digest(another_project, cursor)

        another_identity = deepcopy(view)
        another_identity["me"]["who"] = "agent-b"
        with self.assertRaises(ValueError):
            activity_digest(another_identity, cursor)

    def test_invalid_cursor_and_limit_rejected(self):
        view = populated()
        cursor = activity_digest(view)["cursor"]

        invalid = [
            {},
            {"v": 9},
            [],
            "invalid",
            {**cursor, "seq": {}},
            {**cursor, "states": {}},
            {**cursor, "seq": {**cursor["seq"], "message": -1}},
            {**cursor, "seq": {**cursor["seq"], "message": True}},
            {**cursor, "states": {"job": {"999": "done"}, "approval": {}}},
            {**cursor, "states": {"job": {"1": []}, "approval": {}}},
        ]
        for candidate in invalid:
            with self.subTest(cursor=candidate):
                with self.assertRaises(ValueError):
                    activity_digest(view, candidate)

        for limit in (0, -1, True, 1.5, "5", None):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    activity_digest(view, limit=limit)

    def test_limits_excerpts_and_field_allowlist(self):
        view = snapshot()
        view["message"] = [
            row(
                seq,
                body="観測" * 1000,
                private_payload="PRIVATE_SENTINEL",
                token="TOKEN_SENTINEL",
            )
            for seq in range(1, 101)
        ]
        view["job"] = [
            row(seq, who="agent-a", state="queued", request="x" * 500)
            for seq in range(1, 11)
        ]
        view["approval"] = [
            row(
                seq,
                state="pending",
                question="y" * 500,
                resume="RESUME_SENTINEL",
            )
            for seq in range(1, 11)
        ]

        result = activity_digest(view, limit=100000)
        self.assertEqual(len(result["events"]), 50)
        self.assertTrue(result["has_more"])

        for event in result["events"]:
            self.assertLessEqual(len(event.get("preview", "")), 160)

        for group in result["current"].values():
            self.assertEqual(group["count"], 10)
            self.assertEqual(len(group["items"]), 5)
            for item in group["items"]:
                self.assertLessEqual(len(item.get("preview", "")), 160)

        serialized = json.dumps(result)
        for sentinel in ("PRIVATE_SENTINEL", "TOKEN_SENTINEL", "RESUME_SENTINEL"):
            self.assertNotIn(sentinel, serialized)

    def test_pure_function_preserves_inputs_and_is_deterministic(self):
        view = populated()
        original_view = deepcopy(view)
        first = activity_digest(view, limit=3)
        cursor = first["cursor"]
        original_cursor = deepcopy(cursor)

        left = activity_digest(view, cursor, limit=3)
        right = activity_digest(view, cursor, limit=3)

        self.assertEqual(left, right)
        self.assertEqual(view, original_view)
        self.assertEqual(cursor, original_cursor)
        self.assertIsNot(left["cursor"], cursor)
        self.assertIsNot(left["cursor"]["states"]["job"], cursor["states"]["job"])

    def test_invalid_current_project_rows_fail_explicitly(self):
        for seq in (0, -1, True, "1", None):
            with self.subTest(seq=seq):
                view = snapshot()
                view["message"] = [row(seq)]
                with self.assertRaises(ValueError):
                    activity_digest(view)

        view = snapshot()
        view["note"] = [row(1), row(1)]
        with self.assertRaises(ValueError):
            activity_digest(view)


if __name__ == "__main__":
    unittest.main()
