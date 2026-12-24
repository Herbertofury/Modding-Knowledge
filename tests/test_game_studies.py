import copy
import json
import unittest
from tools.query_game_studies import DEFAULT, query, validate


class GameStudiesTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DEFAULT.read_text(encoding='utf-8'))

    def test_real_manifest_and_filter(self):
        self.assertEqual(len(validate(self.data)), 15)
        self.assertEqual(len(query(self.data, 'inspiration')), 10)
        self.assertEqual(len(query(self.data, 'foundation_candidate')), 5)

    def test_missing_reference_not_guessed(self):
        catalog = {'catalogId': self.data['catalog']['catalog_id'], 'items': []}
        rows = query(self.data, 'inspiration', catalog)
        self.assertTrue(all(row['resolution'] == 'missing' for row in rows))
        catalog['items'] = [{'id': rows[0]['catalog_ref']}]
        self.assertEqual(query(self.data, 'inspiration', catalog)[0]['resolution'], 'resolved')

    def test_reject_duplicate_and_unmeasured_claim(self):
        data = copy.deepcopy(self.data)
        data['records'].append(data['records'][0])
        with self.assertRaises(ValueError): validate(data)
        data = copy.deepcopy(self.data)
        data['records'][0]['evaluation'] = 'best'
        with self.assertRaises(ValueError): validate(data)

    def test_wrong_catalog(self):
        with self.assertRaises(ValueError):
            query(self.data, catalog={'catalogId': 'unrelated', 'items': []})

    def test_bool_schema_and_duplicate_catalog(self):
        self.data['schema_version'] = True
        with self.assertRaises(ValueError): validate(self.data)
        self.data['schema_version'] = 1
        catalog = {'catalogId': self.data['catalog']['catalog_id'], 'items': [{'id': 'same'}, {'id': 'same'}]}
        with self.assertRaises(ValueError): query(self.data, catalog=catalog)

    def test_new_foundations_pin_each_component_without_catalog_guess(self):
        for identity in ('foundation:hackweek-survivor', 'foundation:bar-recoil'):
            row = next(row for row in query(self.data) if row['id'] == identity)
            self.assertIsNone(row['catalog_ref'])
            self.assertTrue(row['asset_rights'])
            for revision in row['source_revisions'].values():
                self.assertRegex(revision, r'^[0-9a-f]{40}$')
            self.assertEqual(row['evaluation'], 'not_tested')

    def test_reject_missing_malformed_or_mismatched_source_pins(self):
        repo = 'jcronenberg/hackweek-survivor'
        mutations = {
            'missing map': lambda row: row.pop('source_revisions'),
            'empty map': lambda row: row.update(source_revisions={}),
            'non-object map': lambda row: row.update(source_revisions=['garbage']),
            'moving revision': lambda row: row['source_revisions'].update({repo: 'main'}),
            'wrong revision': lambda row: row['source_revisions'].update({repo: '0' * 40}),
            'wrong repository': lambda row: row.update(source_revisions={'other/repo': row['source_revisions'][repo]}),
            'same repository alias': lambda row: row['source_revisions'].update({repo.upper(): row['source_revisions'][repo]}),
            'numeric revision': lambda row: row['source_revisions'].update({repo: 123}),
        }
        for case, mutate in mutations.items():
            with self.subTest(case=case):
                data = copy.deepcopy(self.data)
                row = next(row for row in data['records'] if row['id'] == 'foundation:hackweek-survivor')
                mutate(row)
                with self.assertRaisesRegex(ValueError, 'source revision|source repository|pinned source URL'):
                    query(data)

    def test_every_foundation_retains_separate_asset_screening(self):
        for value in (None, '', '  ', 1):
            with self.subTest(value=value):
                data = copy.deepcopy(self.data)
                row = next(row for row in data['records'] if row['id'] == 'foundation:openra')
                row['asset_rights'] = value
                with self.assertRaisesRegex(ValueError, 'asset rights'):
                    query(data)
        data = copy.deepcopy(self.data)
        row = next(row for row in data['records'] if row['id'] == 'foundation:0ad')
        del row['asset_rights']
        with self.assertRaisesRegex(ValueError, 'asset rights'):
            query(data)
