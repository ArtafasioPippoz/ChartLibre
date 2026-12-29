"""The measured data of the materials demo: fetched from their publications into "user/Sample Files/materials".

Run ``python -m dev.demo.fetch_materials_data``, then ``python -m dev.demo.demo_materials``. Everything here was
measured by someone and published; what is done to it (units, points left out, peaks fitted) is in SOURCE_NOTES,
which is written beside the files as SOURCES.txt.
"""
from __future__ import annotations

import io
import ssl
import urllib.parse
import urllib.request
import zipfile

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from app.data.demos import REPO_ROOT

FOLDER = REPO_ROOT / "user" / "Sample Files" / "materials"
_ZENODO = "https://zenodo.org/api/records/{record}/files/{name}/content"

SOURCE_NOTES: dict[str, str] = {
    "xrd_peaks": (
        "Ceria (CeO2) of the size-strain round robin and its annealed standard, laboratory Cu K-alpha, Le Mans: "
        "D. Balzar et al., J. Appl. Cryst. 37, 911 (2004), https://doi.org/10.1107/S0021889804022551; patterns "
        "lebailbr.xy and lebailsh.xy, https://mysite.du.edu/~balzar/s-s_rr.htm. Position and FWHM are ours: a "
        "pseudo-Voigt doublet fitted to each peak of both patterns. "
        "Published for this instrument: volume-weighted size 22.4-24.1 nm, strain from 0 to 2.2e-4."),
    "tensile_test": (
        "S355 steel sheet, tensile test piece Zx2: M. Schilling et al. (BAM), "
        "https://doi.org/10.5281/zenodo.6778336, CC BY 4.0. Stress on the published section, 120.444 mm². The "
        "extensometer was taken off at 3.9 %: beyond it the strain is the crosshead's, scaled to the extensometer "
        "between 2 and 3.9 %, and past the strength over the 60 mm gauge length, where the neck is. Strain counted from the first point; one point in eight kept after 2 %. "
        "Published: E = 199 GPa, ReH = 379 MPa, Rm = 504 MPa, A = 35 % (measured by hand on the broken piece)."),
    "tauc_uv_vis": (
        "Anatase (TiO2) powder, diffuse reflectance against BaSO4, Varian Cary 300: I. Cuauhtémoc et al., "
        "https://doi.org/10.5281/zenodo.20033366, CC BY 4.0; file \"Anatasa R.txt\", 220-800 nm. "
        "The gap usually given for anatase is 3.2 eV, indirect."),
    "impedance_spectrum": (
        "Example spectrum of impedance.py (M. D. Murbach et al., J. Open Source Softw. 5, 2349 (2020), "
        "https://doi.org/10.21105/joss.02349), data/exampleData.csv, MIT licence."),
    "nanoindentation": (
        "Fused silica, KLA G200 with a Berkovich tip, test 1 at 0.05 1/s: H. Holz and B. Merle, "
        "https://doi.org/10.5281/zenodo.10033257, CC BY 4.0. "
        "Published for this test, continuous stiffness and calibrated tip: E = 71.9 GPa, H = 9.63 GPa."),
    "hall_measurement": (
        "Two-dimensional electron gas, unpatterned sample n0, 500 nA: F. Bartels et al., Phys. Rev. B 111, 165301 "
        "(2025), https://doi.org/10.1103/physrevb.111.165301, data https://doi.org/10.5281/zenodo.15006051, "
        "CC BY 4.0. Raw data. Fields up to 0.3 T: beyond about 0.35 T the voltage stops growing in proportion."),
    "kissinger_dsc": (
        "Crystallization peak of the Mg72Zn27Pt1 metallic glass: A. Pierwoła et al., \"Different Methods for Calculation of Activation "
        "Energies During Non-Isothermal Annealing of Mg72Zn27Pt1 and Mg72Zn27Cu1 Metallic Glasses\", Materials 18, "
        "694 (2025), https://doi.org/10.3390/ma18030694, CC BY 4.0. "
        "Published by Kissinger's method: 95.01 kJ/mol."),
    "bet_isotherm": (
        "Nitrogen at 77 K on LiChrospher Si-1000 silica, adsorption branch: M. Jaroniec et al., Langmuir 15, 5410 "
        "(1999), https://doi.org/10.1021/la990136e, as tabulated in pyGAPS (MIT licence). mmol/g turned into cm³/g "
        "STP. Published: 26.1 m²/g, monolayer 0.268 mmol/g (6.0 cm³/g)."),
    "copper_heat_capacity": (
        "Copper, recommended Cp and Cv: G. K. White and S. J. Collocott, J. Phys. Chem. Ref. Data 13, 1251 (1984), "
        "table 2, https://srd.nist.gov/jpcrdreprint/1.555728.pdf."),
    "silica_dispersion": (
        "Fused quartz (Heraeus B) at 24 °C, 24 wavelengths by minimum deviation: W. S. Rodney and R. J. Spindler, "
        "J. Res. Natl. Bur. Stand. 53, 185 (1954), table 1 (computed index plus residual), "
        "https://doi.org/10.6028/jres.053.022, public domain."),
}

#: White and Collocott, table 2: T (K), Cp, Cv in J/(mol K).
_COPPER = """25 0.963 0.963|30 1.693 1.693|35 2.64 2.64|40 3.74 3.74|50 6.15 6.14|60 8.595 8.58|70 10.86 10.83
80 12.85 12.80|90 14.56 14.49|100 16.01 15.91|120 18.25 18.11|140 19.87 19.65|160 21.05 20.78|180 21.94 21.59
200 22.63 22.23|220 23.17 22.72|240 23.60 23.07|260 23.94 23.36|280 24.22 23.58|300 24.45 23.74|350 24.88 24.02
400 25.25 24.23|450 25.61 24.44|500 25.91 24.58|550 26.21 24.70|600 26.48 24.79"""

#: Rodney and Spindler, table 1: wavelength (µm), computed index, observed minus computed for Heraeus B in 1e-5.
_SILICA = """0.34669 1.47757 -1|0.36117 1.47522 0|0.365015 1.47465 -3|0.404656 1.46971 -2|0.435835 1.46677 0
0.546074 1.46014 1|0.578012 1.45887 5|0.643847 1.45676 0|1.01398 1.45030 0|1.12866 1.44893 1|1.36728 1.44622 1
1.39506 1.44590 -1|1.52952 1.44434 0|1.6932 1.44234 1|1.81307 1.44078 1|1.97009 1.43861 -1|2.24929 1.43431 1
2.32542 1.43303 -1|3.2432 1.41326 -5|3.2666 1.41263 0|3.3033 1.41164 0|3.3293 1.41092 0|3.4188 1.40839 -12
3.5078 1.40577 -4"""


def _rows(text: str) -> np.ndarray:
    return np.array([[float(value) for value in row.split()] for line in text.splitlines() for row in line.split("|")])


def _open(url: str, headers: dict[str, str] | None = None):
    import certifi

    request = urllib.request.Request(url, headers={"User-Agent": "demo-data-fetcher", **(headers or {})})
    return urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context(cafile=certifi.where()))


def _read(url: str) -> bytes:
    with _open(url) as answer:
        return answer.read()


def _zenodo(record: int, name: str) -> str:
    return _ZENODO.format(record=record, name=urllib.parse.quote(name))


class _Remote(io.RawIOBase):
    """A file on a server read by ranges: one test out of a 75 MB archive, without the rest."""

    def __init__(self, url: str) -> None:
        self.url, self.position = url, 0
        with _open(url, {"Range": "bytes=0-0"}) as answer:
            self.size = int(answer.headers["Content-Range"].split("/")[1])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        self.position = offset + (0, self.position, self.size)[whence]
        return self.position

    def readinto(self, buffer) -> int:
        end = min(self.size, self.position + len(buffer))
        if end <= self.position:
            return 0
        with _open(self.url, {"Range": f"bytes={self.position}-{end - 1}"}) as answer:
            data = answer.read()
        buffer[:len(data)] = data
        self.position += len(data)
        return len(data)


def _member(record: int, archive: str, name: str) -> bytes:
    with zipfile.ZipFile(io.BufferedReader(_Remote(_zenodo(record, archive)), 1 << 18)) as opened:
        return opened.read(name)


# ----------------------------------------------------------------------
# Ceria: peaks fitted to the two patterns
# ----------------------------------------------------------------------
_K1, _K2, _K2_RATIO, _CERIA = 1.5406, 1.5444, 0.48, 5.4113
_HKL = ((1, 1, 1), (2, 0, 0), (2, 2, 0), (3, 1, 1), (2, 2, 2), (4, 0, 0), (3, 3, 1), (4, 2, 0), (4, 2, 2), (5, 1, 1),
        (4, 4, 0), (5, 3, 1), (6, 0, 0), (6, 2, 0), (5, 3, 3))


def _angle(hkl: tuple[int, int, int]) -> float:
    return float(2 * np.degrees(np.arcsin(_K1 * np.sqrt(sum(i * i for i in hkl)) / (2 * _CERIA))))


def _pseudo_voigt(x: np.ndarray, centre: float, width: float, share: float) -> np.ndarray:
    u = (x - centre) / width
    return share / (1 + 4 * u * u) + (1 - share) * np.exp(-4 * np.log(2) * u * u)


def _peaks(pattern: bytes) -> np.ndarray:
    """(2theta, FWHM) of each reflection: a K-alpha doublet on a sloping background, its neighbours beside it."""
    x, y = np.loadtxt(io.BytesIO(pattern), skiprows=2, usecols=(0, 1)).T
    found = []
    for hkl in _HKL:
        centre = _angle(hkl)
        inside = np.abs(x - centre) < 2.2
        near = [_angle(other) for other in _HKL if other != hkl and abs(_angle(other) - centre) < 3.4]
        xs, ys = x[inside], y[inside]

        def model(p: np.ndarray, xs=xs, centre=centre, near=near) -> np.ndarray:
            total = p[0] + p[1] * (xs - centre)
            for position, height in zip([centre, *near], [p[2], *p[6:]]):
                first = position + p[4]
                second = 2 * np.degrees(np.arcsin(np.sin(np.radians(first / 2)) * _K2 / _K1))
                total = total + height * (_pseudo_voigt(xs, first, p[3], p[5])
                                          + _K2_RATIO * _pseudo_voigt(xs, second, p[3], p[5]))
            return total

        height = float(np.ptp(ys))
        start = np.array([ys.min(), 0.0, height, 0.2, 0.0, 0.5, *[height / 2] * len(near)])
        low = [-np.inf, -np.inf, 0, 0.02, -0.6, 0, *[0] * len(near)]
        high = [np.inf, np.inf, np.inf, 2, 0.6, 1, *[np.inf] * len(near)]
        fit = least_squares(lambda p, m=model, v=ys: (m(p) - v) / np.sqrt(np.maximum(v, 1)), start,
                            bounds=(low, high), x_scale=np.maximum(np.abs(start), 0.05))
        found.append((centre + fit.x[4], fit.x[3]))
    return np.array(found)


def xrd_peaks() -> pd.DataFrame:
    broad, sharp = (_peaks(_read(f"https://mysite.du.edu/~balzar/{name}")) for name in ("lebailbr.xy", "lebailsh.xy"))
    h, k, l = np.array(_HKL).T
    return pd.DataFrame({"two_theta": broad[:, 0].round(4), "fwhm": broad[:, 1].round(4),
                         "fwhm_standard": sharp[:, 1].round(4), "h": h, "k": k, "l": l})


# ----------------------------------------------------------------------
# The others
# ----------------------------------------------------------------------
def tensile_test() -> pd.DataFrame:
    raw = pd.read_csv(io.BytesIO(_member(6778336, "tensile_test.zip", "01_primary_data/Zx2.csv")), sep=";",
                      decimal=",", skiprows=[1], encoding="latin1")
    crosshead, load, gauge = (raw.iloc[:, i].to_numpy(float) for i in (1, 2, 3))
    last = int(np.flatnonzero(np.isfinite(gauge))[-1])
    both = np.isfinite(gauge) & (gauge > 2.0)
    slope = np.polyfit(crosshead[both], gauge[both], 1)[0]
    strain = np.where(np.arange(len(raw)) <= last, gauge, gauge[last] + slope * (crosshead - crosshead[last]))
    top = int(np.nanargmax(load))  # past it the neck alone stretches, inside the 60 mm gauge length
    strain[top:] = strain[top] + (crosshead[top:] - crosshead[top]) / 60.0 * 100.0
    frame = pd.DataFrame({"strain_percent": (strain - strain[0]).round(5),
                          "stress": (load * 1000 / 120.44377).round(3)}).dropna()
    keep = (np.arange(len(frame)) % 8 == 0) | (frame["strain_percent"] < 2.0)
    keep.loc[[frame["stress"].idxmax(), frame.index[-1]]] = True
    return frame[keep]


def tauc_uv_vis() -> pd.DataFrame:
    frame = pd.read_csv(io.BytesIO(_read(_zenodo(20033366, "Anatasa R.txt"))), skiprows=2, header=None,
                        names=["wavelength", "reflectance"], skipinitialspace=True)
    frame = frame.apply(pd.to_numeric, errors="coerce").dropna()
    return frame[frame["wavelength"] <= 800]


def impedance_spectrum() -> pd.DataFrame:
    data = _read("https://raw.githubusercontent.com/ECSHackWeek/impedance.py/main/data/exampleData.csv")
    frame = pd.read_csv(io.BytesIO(data), header=None, names=["frequency", "z_real", "z_imag"])
    return frame.assign(minus_z_imag=-frame["z_imag"])


def nanoindentation() -> pd.DataFrame:
    raw = pd.read_csv(io.BytesIO(_member(10033257, "Nanoindentation data.zip",
                                         "Nanoindentation data/FS/FS_CSR_005s-1/Test 001.csv")),
                      sep=";", usecols=[2, 3], skiprows=[1])
    raw.columns = ["depth", "load"]
    return raw.apply(pd.to_numeric, errors="coerce").dropna().round(4)


def hall_measurement() -> pd.DataFrame:
    raw = pd.read_csv(io.BytesIO(_read(_zenodo(15006051, "Hallvoltage_measurements.csv"))))
    frame = raw[["set B [T]", "n0 Vxy [V]"]].set_axis(["field", "voltage"], axis=1)
    return frame[frame["field"].abs() <= 0.3]


def kissinger_dsc() -> pd.DataFrame:
    return pd.DataFrame({"rate": [5, 10, 20, 40, 80], "peak_K": [414.35, 421.45, 430.14, 440.50, 456.93]})


def bet_isotherm() -> pd.DataFrame:
    text = _read("https://raw.githubusercontent.com/pauliacomi/pyGAPS/master/src/pygaps/data/stdiso/"
                 "LiChrospher%20Si-1000%20silica.csv").decode()
    frame = pd.read_csv(io.StringIO(text[text.index("pressure,loading,branch"):]))
    frame = frame[frame["branch"] == "ads"]
    pressure, loading = (pd.to_numeric(frame[name]) for name in ("pressure", "loading"))
    return pd.DataFrame({"pressure": pressure, "volume": (loading * 22.414).round(5)})


def copper_heat_capacity() -> pd.DataFrame:
    return pd.DataFrame(_rows(_COPPER), columns=["T", "Cp", "Cv"])


def silica_dispersion() -> pd.DataFrame:
    wavelength, computed, residual = _rows(_SILICA).T
    return pd.DataFrame({"wavelength_um": wavelength, "n": (computed + residual * 1e-5).round(5)})


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name in SOURCE_NOTES:
        frame = globals()[name]()
        frame.to_csv(FOLDER / f"{name}.csv", index=False)
        print(f"{name}: {len(frame)} rows")
    (FOLDER / "SOURCES.txt").write_text(
        "Measured data from the literature (python -m dev.demo.fetch_materials_data).\n\n"
        + "\n\n".join(f"{name}.csv\n{note}" for name, note in SOURCE_NOTES.items()) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
