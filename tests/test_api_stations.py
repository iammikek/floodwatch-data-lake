import os
import shutil
import tempfile
import unittest

from fastapi.testclient import TestClient

from api.deps import get_ea_client
from api.main import app
from api.utils.cache import clear_cache, clear_rate_limit


class FakeEAClient:
    def __init__(self):
        self.calls = 0
        self.measure_calls = []

    def get_measures(self, station=None, parameter=None):
        self.measure_calls.append(station)
        if station == getattr(self, "fail_once", None):
            self.fail_once = None
            raise RuntimeError("timed out")
        if station == "53184":
            return [
                {
                    "notation": "53184-level-stage-i-15_min-mASD",
                    "parameter": "level",
                    "qualifier": "Stage",
                    "unitName": "mASD",
                },
                {
                    "notation": "53184-level-stage-i-15_min-mASD",
                    "parameter": "level",
                    "qualifier": "Stage",
                    "unitName": "mASD",
                },
                {"label": "missing notation"},
            ]
        if station == "531171":
            return [
                {
                    "notation": "531171-level-downstream_stage-i-15_min-mAOD",
                    "parameter": "level",
                    "qualifier": "Downstream Stage",
                    "unitName": "mAOD",
                }
            ]
        return []

    def get_stations_near(self, lat, lon, dist_km, parameter=None):
        self.calls += 1
        return [
            {
                "notation": "53184",
                "label": "Ashton Vale",
                "riverName": "River Avon",
                "lat": 51.439017,
                "long": -2.62578,
            },
            {
                "notation": "531171",
                "label": "ASHTON VALE",
                "lat": 51.438888,
                "long": -2.626483,
            },
            {
                "notation": "53184",
                "label": "Ashton Vale duplicate",
                "riverName": "River Avon",
                "lat": 51.439017,
                "long": -2.62578,
            },
            {
                "notation": "52230",
                "label": "Langport",
                "riverName": "River Parrett",
                "lat": 51.036555,
                "long": -2.834122,
            },
            {"notation": "0000", "label": "No position"},
        ]


class ApiStationsTests(unittest.TestCase):
    def setUp(self):
        self.ea = FakeEAClient()
        self.catalogue = tempfile.mkdtemp()
        os.environ["STATIONS_DIR"] = self.catalogue
        app.dependency_overrides[get_ea_client] = lambda: self.ea
        clear_rate_limit()
        clear_cache()

    def tearDown(self):
        app.dependency_overrides.clear()
        clear_cache()
        os.environ.pop("STATIONS_DIR", None)
        shutil.rmtree(self.catalogue, ignore_errors=True)

    def test_stations_clip_to_box_and_cache(self):
        client = TestClient(app)
        params = {
            "lat": 51.45,
            "long": -2.71,
            "dist": 20,
            "bbox": "-2.92,51.34,-2.50,51.56",
        }
        first = client.get("/v1/stations", params=params)
        self.assertEqual(first.status_code, 200, msg=first.text)
        self.assertIn("ETag", first.headers)
        self.assertIn("Cache-Control", first.headers)
        self.assertIn("max-age=", first.headers["Cache-Control"])
        body = first.json()
        self.assertTrue(body["gauges_pending"])
        self.assertIn("max-age=0", first.headers["Cache-Control"])
        notations = [item["notation"] for item in body["items"]]
        self.assertEqual(notations, ["531171", "53184"])
        avon = next(item for item in body["items"] if item["notation"] == "53184")
        self.assertEqual(avon["label"], "Ashton Vale")
        self.assertEqual(avon["river"], "River Avon")
        self.assertEqual(avon["lat"], 51.439017)
        self.assertEqual(avon["long"], -2.62578)
        self.assertEqual(avon["gauges"], [])
        downstream = next(item for item in body["items"] if item["notation"] == "531171")
        self.assertIsNone(downstream["river"])
        self.assertEqual(downstream["gauges"], [])
        self.assertEqual(self.ea.calls, 1)
        self.assertCountEqual(self.ea.measure_calls, ["53184", "531171"])

        second = client.get("/v1/stations", params=params)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json()["gauges_pending"])
        self.assertIn("max-age=", second.headers["Cache-Control"])
        self.assertNotIn("max-age=0", second.headers["Cache-Control"])
        filled = second.json()
        avon = next(item for item in filled["items"] if item["notation"] == "53184")
        self.assertEqual(
            avon["gauges"],
            [
                {
                    "notation": "53184-level-stage-i-15_min-mASD",
                    "parameter": "level",
                    "qualifier": "Stage",
                    "unit": "mASD",
                }
            ],
        )
        downstream = next(item for item in filled["items"] if item["notation"] == "531171")
        self.assertEqual(
            downstream["gauges"],
            [
                {
                    "notation": "531171-level-downstream_stage-i-15_min-mAOD",
                    "parameter": "level",
                    "qualifier": "Downstream Stage",
                    "unit": "mAOD",
                }
            ],
        )
        self.assertEqual(self.ea.calls, 1)
        self.assertCountEqual(self.ea.measure_calls, ["53184", "531171"])

        clear_cache()
        third = client.get("/v1/stations", params=params)
        self.assertEqual(third.status_code, 200)
        self.assertFalse(third.json()["gauges_pending"])
        self.assertEqual(self.ea.calls, 1)
        self.assertCountEqual(self.ea.measure_calls, ["53184", "531171"])
        self.assertEqual(third.json()["items"], filled["items"])
        self.assertEqual(len(os.listdir(self.catalogue)), 1)

    def test_stations_reject_a_bad_box_without_calling_the_agency(self):
        client = TestClient(app)
        response = client.get(
            "/v1/stations",
            params={"lat": 51.45, "long": -2.71, "dist": 20, "bbox": "not-a-box"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.ea.calls, 0)
        self.assertEqual(self.ea.measure_calls, [])
        self.assertEqual(os.listdir(self.catalogue), [])

    def test_a_failed_gauge_is_retried_without_fetching_the_circle_again(self):
        self.ea.fail_once = "531171"
        client = TestClient(app)
        params = {
            "lat": 51.45,
            "long": -2.71,
            "dist": 20,
            "bbox": "-2.92,51.34,-2.50,51.56",
        }

        first = client.get("/v1/stations", params=params)
        self.assertEqual(first.status_code, 200, msg=first.text)
        self.assertTrue(first.json()["gauges_pending"])
        self.assertEqual(
            [item["notation"] for item in first.json()["items"]],
            ["531171", "53184"],
        )
        self.assertEqual(self.ea.calls, 1)
        self.assertCountEqual(self.ea.measure_calls, ["53184", "531171"])

        second = client.get("/v1/stations", params=params)
        self.assertEqual(second.status_code, 200, msg=second.text)
        self.assertTrue(second.json()["gauges_pending"])
        still_waiting = {item["notation"]: item["gauges"] for item in second.json()["items"]}
        self.assertEqual(still_waiting["531171"], [])
        self.assertEqual(len(still_waiting["53184"]), 1)
        self.assertEqual(self.ea.calls, 1)

        third = client.get("/v1/stations", params=params)
        self.assertEqual(third.status_code, 200, msg=third.text)
        self.assertFalse(third.json()["gauges_pending"])
        self.assertEqual(self.ea.calls, 1)
        self.assertEqual(self.ea.measure_calls.count("531171"), 2)
        self.assertEqual(self.ea.measure_calls.count("53184"), 1)
        self.assertEqual(
            [item["notation"] for item in third.json()["items"]],
            ["531171", "53184"],
        )
        self.assertTrue(all(item["gauges"] for item in third.json()["items"]))

    def test_stations_require_a_circle(self):
        client = TestClient(app)
        response = client.get("/v1/stations")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.ea.calls, 0)
        self.assertEqual(self.ea.measure_calls, [])
