"""
arrow_material.py
Pure material database for arrow shaft materials.
Contains mechanical and physical properties in SI units.
"""

ARROW_MATERIALS = {
    "Cedar": {
        "name": "Port Orford Cedar",
        "structure": "Solid",
        "density_kg_m3": 480.0,
        "youngs_modulus_gpa": 9.5,
        "youngs_modulus_pa": 9.5e9,
        "ultimate_strength_mpa": 75.0,
        "ultimate_strength_pa": 75.0e6,
        "relative_stiffness_to_cedar": 1.00,
        "specific_stiffness_ratio": 1.00,
    },
    "Bamboo": {
        "name": "Tonkin Bamboo",
        "structure": "Hollow Tube",
        "density_kg_m3": 750.0,
        "youngs_modulus_gpa": 16.0,
        "youngs_modulus_pa": 16.0e9,
        "ultimate_strength_mpa": 180.0,
        "ultimate_strength_pa": 180.0e6,
        "relative_stiffness_to_cedar": 1.68,
        "specific_stiffness_ratio": 1.08,
    },
    "Fiberglass": {
        "name": "Unidirectional Pultruded Fiberglass",
        "structure": "Hollow Tube",
        "density_kg_m3": 1850.0,
        "youngs_modulus_gpa": 38.0,
        "youngs_modulus_pa": 38.0e9,
        "ultimate_strength_mpa": 850.0,
        "ultimate_strength_pa": 850.0e6,
        "relative_stiffness_to_cedar": 4.00,
        "specific_stiffness_ratio": 1.04,
    },
    "Carbon": {
        "name": "Pultruded/Wrapped Carbon Fiber",
        "structure": "Hollow Tube",
        "density_kg_m3": 1550.0,
        "youngs_modulus_gpa": 125.0,
        "youngs_modulus_pa": 125.0e9,
        "ultimate_strength_mpa": 1600.0,
        "ultimate_strength_pa": 1600.0e6,
        "relative_stiffness_to_cedar": 13.16,
        "specific_stiffness_ratio": 4.07,
    },
}


def get_arrow_material(material_key: str) -> dict:
    """Return the property dictionary for a given arrow shaft material."""
    if material_key not in ARROW_MATERIALS:
        raise ValueError(f"Unknown arrow material: '{material_key}'")
    return ARROW_MATERIALS[material_key]