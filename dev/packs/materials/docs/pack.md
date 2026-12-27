# Materials science

Switch the pack on in Settings > Packages; it is off at first. It applies at the next start.

## Fit models (category "Materials science")
Vogel-Fulcher-Tammann, Williams-Landel-Ferry (x = T - Tref), Avrami, Hall-Petch, Hollomon,
Paris law (y = log10 da/dN), Debye and Einstein heat capacity, Bloch-Grueneisen, Cauchy and Sellmeier
(wavelength in micrometres), Urbach tail, BET, Cole-Cole and Havriliak-Negami (real and loss part,
frequency in Hz; the relaxation time is fitted as its log10).

## XRD
- **Size and strain**: positions (2theta) and FWHM of the peaks. Scherrer for each peak; Williamson-Hall
  from three peaks on. The instrumental width is taken off in quadrature: one
  value, or a column with the width of the same peaks on a standard, since it changes with the angle.
- **2theta, d, q**: converts a column of one into the three.
- **Cell parameters**: positions with their h, k, l; cubic, tetragonal or hexagonal.
- **Strip K-alpha2**: Rachinger's correction of a measured pattern.

## Tensile Test
Strain and stress (MPa), or displacement (mm) and force (N) with section and gauge length. Strain is a
fraction or a percentage: "Automatic" takes a "%" in the column's name or cells, or a strain above 1, as %
(choose the unit for rubbers, or for % data that never passes 1 and does not say so). The elastic range is in
the column's unit, and so are the chart's strains. The modulus is
read between 10 % and 40 % of the tensile strength (lower when the curve bends before that) unless a range is given. The record ends at the last point
that carries a tenth of the strength. The true curve stops at the strength.
A curve that falls after yielding (mild steel) also gives its upper and lower yield strength.

## Tauc Plot
Wavelength (nm) or energy (eV), with absorbance, T %, R % (Kubelka-Munk) or the absorption coefficient.
The automatic range is the stretch around the steepest rise: check it on the chart, or give your own.
The uncertainty is that of the fitted line alone, not of the choice of range.

## Impedance Fit
Frequency (Hz), Z' and Z'' (ohm), as Z'' or -Z''. Circuits: R-(R||C), R-(R||CPE), two arcs (the faster one
first), Randles with a Warburg. Points are weighted by their modulus; the errors come from the fit's Jacobian.
Points with Z'' above zero (the cables' inductance) are left out unless you untick it. A parameter that ends at
the edge of the allowed values is named in the report: the data do not determine it.

## Nanoindentation
Depth (nm) and load (mN) in the order recorded. Oliver-Pharr on the unloading above 20 % of the peak load,
with a diamond tip (1141 GPa, 0.07). No frame compliance, pile-up or thermal drift correction,
and an ideal tip area unless you change its coefficient: on the fused silica of the demo H and E come out 6 % and 4 %
below the values published with a calibrated tip.

## Van der Pauw and Hall
Hall voltage (V) against field (T), with current and thickness (0 when unknown: the sheet density alone). With the two van der Pauw resistances it adds
sheet resistance, resistivity and mobility. A single carrier type is assumed.
Electrons or holes comes from the slope's sign, which follows the wiring and the field's direction: check them.

## Kissinger Analysis
Heating rates (K/min) and peak temperatures, three rates at least.

## BET Surface Area
p/p0 and adsorbed volume (cm³/g STP), fitted between 0.05 and 0.30 unless changed. The report says up to where
v (1 - p/p0) rises (Rouquerol): keep the range below it.

## Files
.xrdml (PANalytical) and .xy / .xye patterns. Tensile machines' CSV files open with the ordinary text import.

## Demo
File > Load demo > **Materials - Analyses**: one project with a figure for each analysis, its report in the
figure's notes. All the data are measurements from the literature.

### Sources
- `xrd_peaks`: Ceria (CeO2) of the size-strain round robin and its annealed standard, laboratory Cu K-alpha, Le
  Mans: D. Balzar et al., J. Appl. Cryst. 37, 911 (2004), https://doi.org/10.1107/S0021889804022551; patterns
  lebailbr.xy and lebailsh.xy, https://mysite.du.edu/~balzar/s-s_rr.htm. Position and FWHM are ours: a
  pseudo-Voigt doublet fitted to each peak of both patterns. Published for this instrument: volume-weighted size
  22.4-24.1 nm, strain from 0 to 2.2e-4.
- `tensile_test`: S355 steel sheet, tensile test piece Zx2: M. Schilling et al. (BAM),
  https://doi.org/10.5281/zenodo.6778336, CC BY 4.0. Stress on the published section, 120.444 mm². The
  extensometer was taken off at 3.9 %: beyond it the strain is the crosshead's, scaled to the extensometer
  between 2 and 3.9 %, and past the strength over the 60 mm gauge length, where the neck is. Strain counted from
  the first point; one point in eight kept after 2 %. Published: E = 199 GPa, ReH = 379 MPa, Rm = 504 MPa, A =
  35 % (measured by hand on the broken piece).
- `tauc_uv_vis`: Anatase (TiO2) powder, diffuse reflectance against BaSO4, Varian Cary 300: I. Cuauhtémoc et
  al., https://doi.org/10.5281/zenodo.20033366, CC BY 4.0; file "Anatasa R.txt", 220-800 nm. The gap usually
  given for anatase is 3.2 eV, indirect.
- `impedance_spectrum`: Example spectrum of impedance.py (M. D. Murbach et al., J. Open Source Softw. 5, 2349
  (2020), https://doi.org/10.21105/joss.02349), data/exampleData.csv, MIT licence.
- `nanoindentation`: Fused silica, KLA G200 with a Berkovich tip, test 1 at 0.05 1/s: H. Holz and B. Merle,
  https://doi.org/10.5281/zenodo.10033257, CC BY 4.0. Published for this test, continuous stiffness and
  calibrated tip: E = 71.9 GPa, H = 9.63 GPa.
- `hall_measurement`: Two-dimensional electron gas, unpatterned sample n0, 500 nA: F. Bartels et al., Phys. Rev.
  B 111, 165301 (2025), https://doi.org/10.1103/physrevb.111.165301, data
  https://doi.org/10.5281/zenodo.15006051, CC BY 4.0. Raw data. Fields up to 0.3 T: beyond about 0.35 T the
  voltage stops growing in proportion.
- `kissinger_dsc`: Crystallization peak of the Mg72Zn27Pt1 metallic glass: A. Pierwoła et al., "Different
  Methods for Calculation of Activation Energies During Non-Isothermal Annealing of Mg72Zn27Pt1 and Mg72Zn27Cu1
  Metallic Glasses", Materials 18, 694 (2025), https://doi.org/10.3390/ma18030694, CC BY 4.0. Published by
  Kissinger's method: 95.01 kJ/mol.
- `bet_isotherm`: Nitrogen at 77 K on LiChrospher Si-1000 silica, adsorption branch: M. Jaroniec et al.,
  Langmuir 15, 5410 (1999), https://doi.org/10.1021/la990136e, as tabulated in pyGAPS (MIT licence). mmol/g
  turned into cm³/g STP. Published: 26.1 m²/g, monolayer 0.268 mmol/g (6.0 cm³/g).
- `copper_heat_capacity`: Copper, recommended Cp and Cv: G. K. White and S. J. Collocott, J. Phys. Chem. Ref.
  Data 13, 1251 (1984), table 2, https://srd.nist.gov/jpcrdreprint/1.555728.pdf.
- `silica_dispersion`: Fused quartz (Heraeus B) at 24 °C, 24 wavelengths by minimum deviation: W. S. Rodney and
  R. J. Spindler, J. Res. Natl. Bur. Stand. 53, 185 (1954), table 1 (computed index plus residual),
  https://doi.org/10.6028/jres.053.022, public domain.
