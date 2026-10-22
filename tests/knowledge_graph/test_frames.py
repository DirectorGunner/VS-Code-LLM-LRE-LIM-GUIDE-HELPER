"""Commit frames: a frame decodes to the values and types of the revision it holds, a reconcile reads each stored commit
whose frame the current extractor made and extracts every other one, and the payload is the one a full extraction
gives."""

import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.graph.knowledge import build, frames, store  # noqa: E402
from kaizen_components.graph.knowledge.inputs import worktree_revision  # noqa: E402
from kaizen_components.graph.knowledge.revision import Revision  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402


class CommitFrames(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.out = fixture.scratch(self, "knowledge-frames-")
        self.extracted = []
        real = build.commit_revision

        def counted(root, sha, *args, **kwargs):
            self.extracted.append(sha)
            return real(root, sha, *args, **kwargs)

        self.enterContext(patch.object(build, "commit_revision", side_effect=counted))

    def built(self, mode):
        self.extracted.clear()
        report, _ = fixture.build_graph(self.repository, self.out, mode, render=None)
        conn = fixture.open_store(self.out)
        try:
            return report, store.load_payload(conn)
        finally:
            conn.close()

    def drop_frames(self):
        conn = sqlite3.connect(str(fixture.store_path(self.out)))
        try:
            conn.execute("DROP TABLE graph_frame")
            conn.commit()
        finally:
            conn.close()

    def stable(self, payload):
        """The payload without the build time, which the working tree's revision row repeats."""
        revisions = [*payload["revisions"][:-1], {**payload["revisions"][-1], "time": None}]
        return {**payload, "built": None, "snapshot": {**payload["snapshot"], "built": None}, "revisions": revisions}

    def test_a_frame_decodes_to_the_values_and_types_of_its_revision(self):
        paths, blobs, _, gaps = worktree_revision(self.repository.root)
        graph = Revision(paths, blobs, typescript=None, gaps=gaps).extract()
        decoded = frames.decode(frames.encode(graph))
        for part in frames.PARTS:
            self.assertEqual(getattr(decoded, part), getattr(graph, part), part)
        self.assertTrue(graph.edges and all(isinstance(key, tuple) for key in decoded.edges))

    def test_a_reconcile_after_a_rebuild_extracts_only_the_working_tree(self):
        rebuilt, _ = self.built("rebuild")
        shorts = rebuilt["frames"]["extracted"]
        self.assertEqual(len(shorts), 2)
        reconciled, reused = self.built("reconcile")
        self.assertEqual((reconciled["frames"], self.extracted), ({"reused": shorts, "extracted": []}, []))
        self.drop_frames()
        full, extracted = self.built("reconcile")
        self.assertEqual((full["frames"]["extracted"], len(self.extracted)), (shorts, 2))
        self.assertEqual(self.stable(reused), self.stable(extracted))

    def test_a_new_commit_is_the_only_one_extracted(self):
        rebuilt, _ = self.built("rebuild")
        self.repository.commit({"pkg/third.py": "def third():\n    return 3\n"}, "third")
        reconciled, _ = self.built("reconcile")
        self.assertEqual(self.extracted, [self.repository.head()])
        self.assertEqual(reconciled["frames"]["reused"], rebuilt["frames"]["extracted"])

    def test_a_changed_extractor_extracts_every_commit_again(self):
        self.built("rebuild")
        with patch.object(frames, "component_identity", return_value="another extractor"):
            reconciled, _ = self.built("reconcile")
        self.assertEqual((reconciled["frames"]["reused"], len(self.extracted)), ([], 2))

    def test_a_store_without_frames_reuses_nothing_and_gains_them(self):
        self.built("rebuild")
        self.drop_frames()
        self.built("reconcile")
        self.assertEqual(len(self.extracted), 2)
        self.built("reconcile")
        self.assertEqual(self.extracted, [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.frames", "kaizen_components.graph.knowledge.build",
                 "kaizen_components.graph.knowledge.store"],
}


if __name__ == "__main__":
    unittest.main()
