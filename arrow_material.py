"""
arrow_material.py
Pure material database for arrow shaft materials.
Contains mechanical and physical properties in SI units.
"""

ARROW_MATERIALS = {
    "Cedar": {
        "name": "Port Orford Cedar",
        "structure": "Solid",
        "density_kg_m3": 510.0,
        "youngs_modulus_gpa": 12.0,
        "youngs_modulus_pa": 12.0e9,
        "ultimate_strength_mpa": 75.0,
        "ultimate_strength_pa": 75.0e6,
        "relative_stiffness_to_cedar": 1.00,
        "specific_stiffness_ratio": 1.00,
    },
    "Bamboo": {
        "name": "Tonkin Bamboo",
        "structure": "Hollow Tube",
        "density_kg_m3": 640.0,
        "youngs_modulus_gpa": 19.5,
        "youngs_modulus_pa": 19.5e9,
        "ultimate_strength_mpa": 180.0,
        "ultimate_strength_pa": 180.0e6,
        "relative_stiffness_to_cedar": 1.83,
        "specific_stiffness_ratio": 1.46,
    },
    "Sitka Spruce": {
        "name": "Sitka Spruce",
        "structure": "Solid",
        "density_kg_m3": 450.0,
        "youngs_modulus_gpa": 11.5,
        "youngs_modulus_pa": 11.5e9,
        "ultimate_strength_mpa": 70.0,
        "ultimate_strength_pa": 70.0e6,
        "relative_stiffness_to_cedar": 0.96,
        "specific_stiffness_ratio": 1.09,
    },
    "Ash": {
        "name": "Ash",
        "structure": "Solid",
        "density_kg_m3": 680.0,
        "youngs_modulus_gpa": 14.5,
        "youngs_modulus_pa": 14.5e9,
        "ultimate_strength_mpa": 120.0,
        "ultimate_strength_pa": 120.0e6,
        "relative_stiffness_to_cedar": 1.21,
        "specific_stiffness_ratio": 0.91,
    },
    "Birch": {
        "name": "Birch",
        "structure": "Solid",
        "density_kg_m3": 680.0,
        "youngs_modulus_gpa": 14.5,
        "youngs_modulus_pa": 14.5e9,
        "ultimate_strength_mpa": 120.0,
        "ultimate_strength_pa": 120.0e6,
        "relative_stiffness_to_cedar": 1.21,
        "specific_stiffness_ratio": 0.91,
    },
    "Oak": {
        "name": "Oak",
        "structure": "Solid",
        "density_kg_m3": 680.0,
        "youngs_modulus_gpa": 14.5,
        "youngs_modulus_pa": 14.5e9,
        "ultimate_strength_mpa": 120.0,
        "ultimate_strength_pa": 120.0e6,
        "relative_stiffness_to_cedar": 1.21,
        "specific_stiffness_ratio": 0.91,
    },
    "Fiberglass": {
        "name": "Unidirectional Pultruded Fiberglass",
        "structure": "Hollow Tube",
        "density_kg_m3": 1950.0,
        "youngs_modulus_gpa": 40.0,
        "youngs_modulus_pa": 40.0e9,
        "ultimate_strength_mpa": 850.0,
        "ultimate_strength_pa": 850.0e6,
        "relative_stiffness_to_cedar": 3.33,
        "specific_stiffness_ratio": 0.87,
    },
    "Carbon": {
        "name": "Pultruded/Wrapped Carbon Fiber",
        "structure": "Hollow Tube",
        "density_kg_m3": 1550.0,
        "youngs_modulus_gpa": 125.0,
        "youngs_modulus_pa": 125.0e9,
        "ultimate_strength_mpa": 1600.0,
        "ultimate_strength_pa": 1600.0e6,
        "relative_stiffness_to_cedar": 10.42,
        "specific_stiffness_ratio": 3.43,
    },
}


def get_arrow_material(material_key: str) -> dict:
    """Return the property dictionary for a given arrow shaft material."""
    if material_key not in ARROW_MATERIALS:
        raise ValueError(f"Unknown arrow material: '{material_key}'")
    return ARROW_MATERIALS[material_key]