import unittest

from bow_geometry import (
    build_bow_from_10cm_stations,
    generate_station_positions_cm,
    with_comanche_five_cm_station,
)


class ComancheStationTests(unittest.TestCase):
    def test_comanche_has_five_cm_handle_station_only(self):
        comanche = generate_station_positions_cm(
            130.0, 0.0, style_key="Short Plains (Comanche)"
        )
        other_style = generate_station_positions_cm(
            130.0, 0.0, style_key="Longbow"
        )

        self.assertEqual(comanche[:4], [0.0, 5.0, 10.0, 20.0])
        self.assertEqual(comanche[-1], 65.0)
        self.assertEqual(other_style[:3], [0.0, 10.0, 20.0])

    def test_legacy_record_gets_interpolated_five_cm_station(self):
        legacy = [
            {"s_cm": 0.0, "width_mm": 44.0, "thickness_mm": 24.0},
            {"s_cm": 10.0, "width_mm": 48.0, "thickness_mm": 18.0},
        ]

        stations = with_comanche_five_cm_station(
            "Short Plains (Comanche)", legacy
        )
        midpoint = next(station for station in stations if station["s_cm"] == 5.0)
        self.assertEqual(midpoint["width_mm"], 46.0)
        self.assertEqual(midpoint["thickness_mm"], 21.0)
        self.assertEqual(
            len(with_comanche_five_cm_station("Longbow", legacy)), 2
        )

    def test_legacy_geometry_build_uses_nonuniform_station_points(self):
        model = build_bow_from_10cm_stations(
            style_key="Short Plains (Comanche)",
            material_key="Red Mulberry",
            backing_key="None (Self-Bow)",
            ntn_length_cm=130.0,
            riser_length_cm=0.0,
            user_stations=[
                {"s_cm": 0.0, "width_mm": 44.0, "thickness_mm": 24.0},
                {"s_cm": 10.0, "width_mm": 40.0, "thickness_mm": 20.0},
                {"s_cm": 20.0, "width_mm": 36.0, "thickness_mm": 17.0},
                {"s_cm": 65.0, "width_mm": 12.0, "thickness_mm": 11.0},
            ],
        )

        self.assertEqual([point["s_cm"] for point in model["user_stations"][:3]],
                         [0.0, 5.0, 10.0])
        self.assertEqual(len(model["stations"]), 120)
        self.assertTrue(all(station["ei_nm2"] > 0 for station in model["stations"]))


if __name__ == "__main__":
    unittest.main()
