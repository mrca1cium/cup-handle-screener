"""Metadata outages must not block an established, metered refresh pool."""
import unittest
from unittest.mock import patch
from scripts import stashgamma_batch as batch


class MetadataOutageTests(unittest.TestCase):
    def test_outage_retains_snapshot_without_filtering_or_state_writes(self):
        state = {'universe_symbols': ['CNI', 'DOCU', 'CNI'],
                 'universe_rows': [{'symbol': 'CNI', 'name': 'Rail'}]}
        with patch.object(batch, 'get_broad_market', side_effect=RuntimeError('metadata outage')), \
             patch.object(batch, 'load_state', return_value=state), \
             patch.object(batch, 'save_state') as save:
            self.assertEqual(batch.candidate_rows(), [
                {'symbol': 'CNI', 'name': 'Rail'}, {'symbol': 'DOCU'}])
            save.assert_not_called()

    def test_first_run_or_invalid_snapshot_still_fails_closed(self):
        for snapshot in (None, [], [''], ['bad'], [123], 'CNI'):
            with self.subTest(snapshot=snapshot), \
                 patch.object(batch, 'get_broad_market', side_effect=RuntimeError('outage')), \
                 patch.object(batch, 'load_state', return_value={'universe_symbols': snapshot}):
                with self.assertRaises(RuntimeError):
                    batch.candidate_rows()

    def test_persistence_failure_is_not_hidden(self):
        with patch.object(batch, 'get_broad_market', return_value=([], [])), \
             patch.object(batch, 'save_state', side_effect=RuntimeError('disk failure')):
            with self.assertRaisesRegex(RuntimeError, 'disk failure'):
                batch.candidate_rows()
