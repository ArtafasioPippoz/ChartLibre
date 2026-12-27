# Materials science

Switch the pack on in Settings > Packages; it is off at first. It applies at the next start.

## Fit models (category "Materials science")
Vogel-Fulcher-Tammann, Williams-Landel-Ferry (x = T - Tref), Avrami, Hall-Petch, Hollomon,
Paris law (y = log10 da/dN), Debye and Einstein heat capacity, Bloch-Grueneisen, Cauchy and Sellmeier
(wavelength in micrometres), Urbach tail, BET, Cole-Cole and Havriliak-Negami (real and loss part,
frequency in Hz; the relaxation time is fitted as its log10).

## XRD
- **Size and strain**: positions (2theta) and FWHM of the peaks. Scherrer for each peak; Williamson-Hall
  from three peaks on. The instrumental width is taken off in quadrature.
- **2theta, d, q**: converts a column of one into the three.
- **Cell parameters**: positions with their h, k, l; cubic, tetragonal or hexagonal.
- **Strip K-alpha2**: Rachinger's correction of a measured pattern.

## Tensile Test
Strain and stress (MPa), or displacement (mm) and force (N) with section and gauge length. The modulus is
read between 10 % and 40 % of the tensile strength unless a range is given. The record ends at the last point
that carries a tenth of the strength. The true curve stops at the strength.

## Tauc Plot
Wavelength (nm) or energy (eV), with absorbance, T %, R % (Kubelka-Munk) or the absorption coefficient.
The automatic range is the stretch around the steepest rise: check it on the chart, or give your own.
The uncertainty is that of the fitted line alone, not of the choice of range.

## Impedance Fit
Frequency (Hz), Z' and Z'' (ohm), as Z'' or -Z''. Circuits: R-(R||C), R-(R||CPE), two arcs (the faster one
first), Randles with a Warburg. Points are weighted by their modulus; the errors come from the fit's Jacobian.

## Nanoindentation
Depth (nm) and load (mN) in the order recorded. Oliver-Pharr on the unloading above 20 % of the peak load,
with a diamond tip (1141 GPa, 0.07). No frame compliance, pile-up or thermal drift correction.

## Van der Pauw and Hall
Hall voltage (V) against field (T), with current and thickness. With the two van der Pauw resistances it adds
sheet resistance, resistivity and mobility. A single carrier type is assumed.

## Kissinger Analysis
Heating rates (K/min) and peak temperatures, three rates at least.

## BET Surface Area
p/p0 and adsorbed volume (cm³/g STP), fitted between 0.05 and 0.30 unless changed.

## Files
.xrdml (PANalytical) and .xy / .xye patterns. Tensile machines' CSV files open with the ordinary text import.

## Demo
Eight projects with made-up data, one for each analysis, and two from the literature (below): File > Load demo.

### Data from the literature
- Copper heat capacity: NIST-JANAF Thermochemical Tables, table Cu-001 (https://janaf.nist.gov/tables/Cu-001.txt);
  M. W. Chase Jr., J. Phys. Chem. Ref. Data, Monograph 9 (1998).
- Fused silica: computed from the Sellmeier formula of I. H. Malitson, J. Opt. Soc. Am. 55, 1205 (1965),
  https://doi.org/10.1364/JOSA.55.001205; not measured points.
