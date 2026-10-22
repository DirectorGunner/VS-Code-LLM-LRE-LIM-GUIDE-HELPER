"""Portable metadata and topic-derived catalog behavior."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
import yaml
from kaizen_components.skill_management import indexing, validation


class SkillMetadataChecks(unittest.TestCase):
    def test_metadata_strings_match_yaml(self):
        document = "---\nname: fixture\ndescription: Use when testing.\nmetadata:\n  author: 'O''Brien'\n  last-updated: \"2026-10-04\"\n  language: \"es\"\n---\nBody\n"
        parsed, errors = validation.parse_frontmatter(document)
        self.assertEqual(errors, [])
        self.assertEqual(parsed, yaml.safe_load(document.split('---', 2)[1]))

    def test_nested_non_string_metadata_is_reported(self):
        _, errors = validation.parse_frontmatter('---\nmetadata:\n  language:\n    - es\n---\n')
        self.assertTrue(errors)

    def test_catalog_derives_topics_without_rewriting_entrypoints(self):
        root = Path(__file__).resolve().parents[2] / 'work'
        prefix = datetime.now(timezone.utc).strftime('%Y%m%d%H%M') + '_skill_metadata_fixture_'
        with tempfile.TemporaryDirectory(prefix=prefix, dir=root) as temporary:
            store = Path(temporary)
            for name in ('first', 'second'):
                package = store / name
                (package / 'references').mkdir(parents=True)
                (package / 'SKILL.md').write_text('---\nname: '+name+'\ndescription: Use when testing.\nmetadata:\n  language: "es"\n---\nBody\n', encoding='utf-8')
                (package / 'references/topics.json').write_text(json.dumps({'schema_version': 1, 'topics': [
                    {'topic': 'Streams', 'file': 'references/streams.md', 'summary': 'Pipes.', 'keywords': ['stdout', 'pipe output']}
                ]}), encoding='utf-8')
            before = {p: p.read_bytes() for p in store.glob('*/SKILL.md')}
            plan = indexing.build_store_index_plan(store)
            self.assertEqual(plan['errors'], [])
            self.assertEqual([op['op'] for op in plan['operations']], ['write_index'])
            self.assertIn('stdout', plan['operations'][0]['content'])
            self.assertIn('first (2)', plan['operations'][0]['content'])
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.assertEqual(indexing._authoring_record(store/'first')['topic_terms'], ['stdout', 'pipe output'])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.skill_management.indexing",
        "kaizen_components.skill_management.validation",
    ],
}
