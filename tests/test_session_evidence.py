"""Standalone regression tests for the public SV charge contract."""
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("session_evidence",Path(__file__).resolve().parents[1]/"custom_components/sv_dashboard/session_evidence.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class SessionEvidenceTests(unittest.TestCase):
    def test_legacy_location_hint_no_fake_timestamp(self):
        charge={"id":"charge-1","raw_live_id":"live-1","quality":"observed",
                "location":{"geometry":{"coordinates":[10,50]}},"location_source":"live_tracker",
                "start_mileage_km":1234}
        ev=m.session_evidence(charge,[{"entity_id":"zone.home","latitude":50,"longitude":10,"radius":100}])
        self.assertEqual(ev["location"]["zone_entity_ids"],["zone.home"])
        self.assertEqual(ev["location"]["quality"],"hint")
        self.assertIsNone(ev["location"]["observed_at"])
        self.assertEqual(ev["start_mileage_km"],1234)
        self.assertNotIn("coordinates",str(ev))
        self.assertNotIn("live-1",str(ev))
        self.assertEqual(ev["source_key"],m.session_evidence({**charge,"id":"charge-2"},[])["source_key"])
    def test_freshness_is_state_time_not_fix(self):
        loc={"geometry":{"coordinates":[10,50]},"observed_at":"2026-08-08T12:00:00+00:00",
             "timestamp_kind":"ha_state_update","accuracy_m":15}
        ev=m.session_evidence({"id":"1","location":loc,"location_source":"live_tracker"},[])
        self.assertEqual(ev["location"]["observed_at"],loc["observed_at"])
        self.assertEqual(ev["location"]["timestamp_kind"],"ha_state_update")
        self.assertEqual(ev["location"]["accuracy_m"],15)
    def test_overlap_and_missing_position(self):
        zones=[dict(entity_id="zone.home",latitude=50,longitude=10,radius=100),
               dict(entity_id="zone.work",latitude=50,longitude=10,radius=100)]
        ev=m.session_evidence({"location":{"geometry":{"coordinates":[10,50]}}},zones)
        self.assertEqual(ev["location"]["zone_entity_ids"],["zone.home","zone.work"])
        ev=m.session_evidence({"location":{"geometry":{"coordinates":[999,50]}}},zones)
        self.assertEqual(ev["location"]["quality"],"unavailable")
        self.assertEqual(ev["location"]["zone_entity_ids"],[])

    def test_archive_location_survives_parking_reconstruction(self):
        old={"id":"charge-1","raw_live_id":"r1","start_time":"a","end_time":"b",
             "quality":"observed","location":{"geometry":{"coordinates":[10,50]}},"location_source":"live_tracker"}
        row={**old,"location":None,"previous_trip_id":"p","next_trip_id":"n"}
        zones=[dict(entity_id="zone.home",latitude=50,longitude=10,radius=30)]
        ev=m.session_evidence_v2(row,zones,m.archived_observation_index([old]))
        self.assertEqual(ev["observed_location"]["zone_entity_ids"],["zone.home"])
        self.assertEqual(ev["parking_location"]["quality"],"unavailable")
        self.assertEqual(ev["window_kind"],"parking")
        self.assertTrue(ev["observed_archive_match"])
        self.assertNotIn("coordinates",str(ev))
    def test_mismatched_archive_interval_not_borrowed(self):
        old={"id":"a","start_time":"a","end_time":"b","location":{"coordinates":[10,50]}}
        row={"id":"a","start_time":"a","end_time":"c","previous_trip_id":"p","next_trip_id":"n"}
        ev=m.session_evidence_v2(row,[],m.archived_observation_index([old]))
        self.assertFalse(ev["observed_archive_match"])
        self.assertEqual(ev["observed_location"]["quality"],"unavailable")

if __name__=="__main__":
    unittest.main()
