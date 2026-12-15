"""DA-612: a rejection needs a remark, and is not reported as an approval.

ui/staff-ui/overrides carries copies of the platform's approval card and its
submit hook with that change. A copy drifts: when the platform's file changes,
the copy does not. These tests bind each copy to the platform version it was
taken from: undoing the edits listed here gives back the platform's file at
the pinned staff-ui commit, byte for byte. When ui/staff-ui/deps.json moves,
take the platform's files at the new commit, re-apply the edits, and update
UPSTREAM_REF and the sha256 values.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPROVAL = ROOT / "ui/staff-ui/overrides/src/features/approval"
UPSTREAM_REF = "29d2a2397ef9fa09308561e15ae9aa444a4fcd7c"

# (copy, sha256 of the platform's file at UPSTREAM_REF, [(ours, the platform's)])
COPIES = [
    (
        APPROVAL / "components/ApprovalCard.tsx",
        "a943dff3e33e87ef274fb1635d63568628768e9e67d2272e64b9fe67cf877672",
        [
            (
                "    // OAN (DA-612): a rejection needs a remark, so Reject stays off until the\n"
                "    // message box has text, with a line that says so. The staff API refuses a\n"
                "    // rejection without one too.\n"
                "    const needsRemark = comment.trim() === '';\n"
                "    const remarkHint = t.has('reject_description')\n"
                "        ? t('reject_description')\n"
                "        : 'Please enter the reason for the rejection';\n",
                "",
            ),
            (
                "                        {needsRemark && (\n"
                "                            <div className=\"mt-1 text-left text-[12px] text-neutral-first/60\">{remarkHint}</div>\n"
                "                        )}\n",
                "",
            ),
            (
                "                                disabled={isInteractionDisabled || needsRemark}\n"
                "                                title={needsRemark ? remarkHint : undefined}\n",
                "                                disabled={isInteractionDisabled}\n",
            ),
        ],
    ),
    (
        APPROVAL / "hooks/useSubmitApprovalDecision.ts",
        "d44a0892f4c9a4b199b7b56591ddfe3e5f09875f3f89df1d9e1b04f4f19ecdf9",
        [
            (
                "                // OAN (DA-612): a rejection is not reported as an approval decision.\n"
                "                const done =\n"
                "                    action === 'reject'\n"
                "                        ? t.has('toast_rejection_submitted')\n"
                "                            ? t('toast_rejection_submitted')\n"
                "                            : 'Rejection submitted'\n"
                "                        : t('toast_approval_submitted');\n"
                "                toast.success(done, {\n",
                "                toast.success(t('toast_approval_submitted'), {\n",
            ),
        ],
    ),
]


def platform_file(path: Path, edits) -> str:
    """The copy with every edit undone."""
    text = path.read_text(encoding="utf-8")
    for ours, theirs in edits:
        assert text.count(ours) == 1, f"{path.name}: an edit is not in the copy as recorded here: {ours.strip()[:60]}"
        text = text.replace(ours, theirs)
    return text


def test_each_copy_is_the_platform_file_plus_the_recorded_edits():
    for path, sha256, edits in COPIES:
        assert hashlib.sha256(platform_file(path, edits).encode("utf-8")).hexdigest() == sha256, (
            f"{path.name} differs from the platform's by more than the recorded edits: "
            "record the new edit here, or take it out of the copy"
        )


def test_the_copies_were_taken_from_the_pinned_staff_ui():
    pin = json.loads((ROOT / "ui/staff-ui/deps.json").read_text(encoding="utf-8"))
    assert pin["ref"] == UPSTREAM_REF, (
        "ui/staff-ui/deps.json moved: take the platform's approval card and hook at the new commit, "
        "re-apply the edits, and update UPSTREAM_REF and the sha256 values in this test"
    )


def test_the_rejection_message_has_its_translation():
    sql = (ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data/registry-configurations/"
           "zz_da_translation_overrides.sql").read_text(encoding="utf-8")
    assert "'toast_rejection_submitted', 'Rejection submitted'" in sql
