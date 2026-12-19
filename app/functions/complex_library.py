"""The library's complex functions: f(z), drawn over the complex plane.

Written as f(x) and kept as what is drawn of it (complex_field.wrap), with the square of the plane worth seeing.
For drawing, not for a fit: no curve or surface of data is one of these.
"""
from __future__ import annotations

from typing import Any

from app.functions import complex_field

CATEGORY = "Complex functions"


def _entry(name: str, class_name: str, description: str, formula: str, shown: str, part: str,
           plane: tuple[float, float, float, float], **values: float) -> dict[str, Any]:
    return {"name": name, "category": CATEGORY, "description": description, "keywords": "complex plane poles zeros",
            "expression": f"<b>{name}</b><br>f(z) = {shown}", "goals": [], "params": list(values),
            "labels": list(values), "values": list(values.values()), "ndim": 2, "guess": "", "class_name": class_name,
            "kind": "expression", "code": complex_field.wrap(formula, part), "plane": plane}


ENTRIES: tuple[dict[str, Any], ...] = (
    _entry("Gamma function", "complex_gamma", "The factorial between the integers: a pole at 0, -1, -2...",
           "gamma(x)", "Γ(z)", complex_field.LOG_MODULUS, (-5.5, 4.5, -4.0, 4.0)),
    _entry("Riemann zeta", "complex_zeta",
           "A pole at 1, zeros at -2, -4... and on the critical line Re z = 1/2, the first at 14.13i.",
           "zeta(x)", "ζ(z)", complex_field.LOG_MODULUS, (-10.0, 10.0, -30.0, 30.0)),
    _entry("Three zeros and two poles", "complex_rational", "The usual example of domain colouring.",
           "(x**2 - 1)*(x - 2 - I)**2/(x**2 + 2 + 2*I)", "(z² - 1)(z - 2 - i)² / (z² + 2 + 2i)",
           complex_field.ARGUMENT, (-3.0, 3.0, -3.0, 3.0)),
    _entry("Essential singularity", "complex_essential",
           "Near 0 it takes every value but 0, endlessly often.",
           "exp(a/x)", "exp(a/z)", complex_field.ARGUMENT, (-1.0, 1.0, -1.0, 1.0), a=1.0),
    _entry("Roots of unity", "complex_roots", "n zeros, evenly spaced on the circle of radius 1.",
           "x**n - 1", "zⁿ - 1", complex_field.LOG_MODULUS, (-2.0, 2.0, -2.0, 2.0), n=5.0),
    _entry("Möbius transformation", "complex_moebius", "Takes circles and lines to circles and lines.",
           "(x - a)/(x + a)", "(z - a) / (z + a)", complex_field.ARGUMENT, (-3.0, 3.0, -3.0, 3.0), a=1.0),
    _entry("Flow past a cylinder", "complex_cylinder_flow",
           "The Joukowski map: the level lines of its imaginary part are the streamlines.",
           "U*(x + R**2/x)", "U (z + R²/z)", complex_field.IMAGINARY, (-3.0, 3.0, -3.0, 3.0), U=1.0, R=1.0),
    _entry("Source and sink", "complex_dipole",
           "Two opposite charges: the real part is the potential, the imaginary one the field lines.",
           "q*(log(x - a) - log(x + a))", "q [ln(z - a) - ln(z + a)]", complex_field.REAL,
           (-3.0, 3.0, -3.0, 3.0), q=1.0, a=1.0),
    _entry("Second-order system (s plane)", "complex_second_order",
           "A transfer function: two conjugate poles, on the left of the imaginary axis when it is stable.",
           "w0**2/(x**2 + 2*zeta0*w0*x + w0**2)", "ω₀² / (z² + 2ζω₀z + ω₀²)", complex_field.LOG_MODULUS,
           (-3.0, 3.0, -3.0, 3.0), w0=1.5, zeta0=0.3),
    _entry("Complex tangent", "complex_tangent", "Zeros and poles in turn along the real axis; ±i far from it.",
           "tan(x)", "tan z", complex_field.LOG_MODULUS, (-5.0, 5.0, -3.0, 3.0)),
    _entry("Square root of z² - 1", "complex_square_root", "Two branch points, at -1 and 1, with the cut that joins them.",
           "sqrt(x - 1)*sqrt(x + 1)", "√(z - 1) √(z + 1)", complex_field.ARGUMENT, (-2.0, 2.0, -2.0, 2.0)),
    _entry("Lambert W", "complex_lambert", "The w of w·exp(w) = z, its main branch: cut from -∞ to -1/e.",
           "LambertW(x)", "W(z)", complex_field.IMAGINARY, (-4.0, 4.0, -4.0, 4.0)),
    _entry("Bessel J₀", "complex_bessel", "Zeros on the real axis only: the still circles of a drum.",
           "besselj(0, x)", "J₀(z)", complex_field.LOG_MODULUS, (-12.0, 12.0, -5.0, 5.0)),
    _entry("Mandelbrot polynomial", "complex_mandelbrot",
           "c, c² + c, (c² + c)² + c...: the fourth step, its zeros the centres of the set's discs.",
           "((x**2 + x)**2 + x)**2 + x", "((z² + z)² + z)² + z", complex_field.LOG_MODULUS, (-2.2, 0.8, -1.5, 1.5)),
)
