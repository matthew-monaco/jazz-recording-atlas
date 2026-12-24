import re
import unittest
from pathlib import Path


WORKFLOW_DIR = Path(__file__).resolve().parents[1] / ".github" / "workflows"


class WorkflowActionPinTests(unittest.TestCase):
    def test_every_external_action_is_pinned_to_a_full_commit_sha(self):
        failures = []
        for workflow in sorted(WORKFLOW_DIR.glob("*.yml")):
            for line_number, line in enumerate(workflow.read_text(encoding="utf-8").splitlines(), 1):
                match = re.match(r"^\s*uses:\s*([^\s#]+)", line)
                if not match:
                    continue
                reference = match.group(1)
                if reference.startswith(("./", "docker://")):
                    continue
                if "@" not in reference:
                    failures.append(f"{workflow.name}:{line_number}: missing action ref ({reference})")
                    continue
                action_ref = reference.rsplit("@", 1)[1]
                if not re.fullmatch(r"[0-9a-fA-F]{40}", action_ref):
                    failures.append(f"{workflow.name}:{line_number}: action ref is not a full SHA ({reference})")
        self.assertEqual(failures, [], "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
