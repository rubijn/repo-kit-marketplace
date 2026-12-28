"""An agent can start every skill of this repository: no SKILL.md may carry the opposite flag."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLAG = re.compile(r"^disable-model-invocation:\s*[\"']?(true|yes|on)\b", re.I | re.M)


class AgentInvocable(unittest.TestCase):
    def test_no_skill_is_reserved_to_the_user(self):
        skills = [p for d in ("plugins", ".claude/skills") for p in (ROOT / d).rglob("SKILL.md")]
        self.assertTrue(skills)
        blocked = [str(p.relative_to(ROOT)) for p in skills
                   if FLAG.search(p.read_text(encoding="utf-8").split("\n---", 1)[0])]
        self.assertEqual(blocked, [], "remove disable-model-invocation (see AGENTS.md)")


if __name__ == "__main__":
    unittest.main()
