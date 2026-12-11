import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
from services.team_vehicle_fields import normalize_plate
from schemas.team_form_schema import TeamBasePayload


class PlateTests(TestCase):
    def test_both_brazilian_formats_are_canonical_and_uppercase(self):
        for raw, expected in [('abc1234', 'ABC-1234'), ('abc-1234', 'ABC-1234'), (' sdv 2d94 ', 'SDV2D94')]:
            self.assertEqual(normalize_plate(raw), expected)
            self.assertEqual(TeamBasePayload(teamKey='E1', displayName='E1', licensePlate=raw).licensePlate, expected)

    def test_empty_and_omitted_plates_are_preserved(self):
        self.assertEqual(normalize_plate(''), '')
        self.assertIsNone(normalize_plate(None))
        self.assertNotIn('licensePlate', TeamBasePayload(teamKey='E1', displayName='E1').model_fields_set)

    def test_malformed_plate_cannot_bypass_browser_mask(self):
        for value in ['ABC12', 'ABC12345', 'ABCABCD', '123ABCD', 'ABC$1D23', 1234]:
            with self.assertRaises(ValueError): normalize_plate(value)

    def test_monthly_review_has_the_same_validation(self):
        with patch('google.cloud.firestore.Client'):
            from services.team_orange_review import validate_changes
        self.assertEqual(validate_changes({'licensePlate': 'abc1234'}), {'licensePlate': 'ABC-1234'})
        with self.assertRaises(ValueError): validate_changes({'licensePlate': 'ABC12'})
