import unittest

from ai_routing import recommend


class RecommendAmbulanceTests(unittest.TestCase):
    def test_selects_nearest_available_ambulance_over_farther_als(self):
        ambulances = [
            {"id": 1, "plate": "NEAR", "type": "BLS", "status": "Available", "lat": 0.03, "lng": 0},
            {"id": 2, "plate": "FAR", "type": "ALS", "status": "Available", "lat": 0.039, "lng": 0},
        ]
        hospitals = [
            {"id": 1, "lat": 0, "lng": 0, "specialties": "General", "beds": 10, "icu": 10},
        ]

        result = recommend(0, 0, "Other", 5, ambulances, hospitals, hour=9)

        self.assertEqual(result["amb_id"], 1)
        self.assertIn("nearest available unit", result["reason"])


if __name__ == "__main__":
    unittest.main()
