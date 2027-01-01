#import "helpers.typ": *

= Validation <validation>

How far can ChartLibre's numbers be trusted? Its test suite checks them against two kinds of reference: the
*certified values* of NIST's Statistical Reference Datasets, and the same analyses run in *JMP 17*. Agreement is
counted in *correct significant digits*: 15 means every digit agrees, 0 none. Each result below is judged as
#box(fill: rgb("#dafbe1"), inset: (x: 3pt), outset: (y: 2pt))[✔ OK],
#box(fill: rgb("#fff3c4"), inset: (x: 3pt), outset: (y: 2pt))[≈ so-so],
#box(fill: rgb("#ffd7d5"), inset: (x: 3pt), outset: (y: 2pt))[✘ KO], or
#box(fill: rgb("#ddf4ff"), inset: (x: 3pt), outset: (y: 2pt))[i explained] when it falls short for a known reason.

#let ok = table.cell(fill: rgb("#dafbe1"))[✔ OK]
#let explained(body) = table.cell(fill: rgb("#ddf4ff"))[i #body]
#let results(..cells) = block(width: 100%, {
  set par(justify: false)
  table(
  columns: (2fr, 0.7fr, 1.5fr, 1fr),
  stroke: 0.4pt + rgb("#d0d0d6"),
  inset: 4pt,
  fill: (_, row) => if row == 0 { rgb("#eef3fb") },
  ..cells,
  )
})

== NIST Statistical Reference Datasets

The US National Institute of Standards and Technology publishes datasets with answers certified to 11 digits (the
nonlinear fits) or 15, to test statistical software. ChartLibre passes the floor its test suite sets for each one.

#results(
  table.header([*Family*], [*Datasets*], [*Worst result*], [*Verdict*]),
  [Nonlinear fits (*Fit Curve*): trust region and Levenberg-Marquardt, from both of NIST's starting points, at the
   default budget of 800 evaluations], [27], [6.0 digits of 11 (typically 8–9)], ok,
  [Polynomials up to degree 10 (*Interpolation*)], [8], [6.2 (Wampler5); Filip, which many packages fail, 7.8], ok,
  [Mean and standard deviation (*Statistics*)], [9], [mean 15, standard deviation 8.3], ok,
  [One-way ANOVA, F (*Statistics*)], [11], [10.2], ok,
  [One-way ANOVA on SmLs07–09], [3], [4.2], explained[the data hold no more],
)

The exceptions, each one tested as such:
- *MGH17* from the far start needs more than 800 evaluations; with 5000 it reaches 8 digits.
- *BoxBOD* from the far start under *Levenberg-Marquardt*, which ignores bounds, ends in another valley; trust
  region, from the same start, finds the answer.
- *Lanczos1* is generated without noise: its residuals are rounding error, so its standard errors cannot be
  reproduced. Its parameters are right to 10.6 digits.
- *SmLs07–09*: their values cannot be stored in double precision to more than about four digits of F. No
  program does better.
- The *dogbox* method, also offered by *Fit Curve*, does not reach the answer of MGH17, MGH09, MGH10 and Rat43
  from NIST's far start; from the near start it does. Prefer trust region (the default) for a far start.

== Compared with JMP

The same analyses were run in JMP 17 on the Palmer penguins (one on NIST's Misra1a): 9 platforms, 74 numbers.
They are checked against the Python reference (SciPy, statsmodels) too. From 7 digits two programs give the same
number, past anything either prints.

#results(
  table.header([*JMP platform*], [*Numbers*], [*Worst agreement*], [*Verdict*]),
  [Distribution], [13], [14.7 digits], ok,
  [Distribution: the 75% quartile], [1], [2.6], explained[quantile definition],
  [Bivariate, Fit Line], [8], [13.5], ok,
  [Oneway: ANOVA, Welch, Brown-Forsythe], [6], [13.2], ok,
  [Contingency], [4], [13.4], ok,
  [Fit Model, standard least squares], [16], [11.5], ok,
  [Logistic], [8], [7.8], ok,
  [Nonlinear], [6], [8.5], ok,
  [Hierarchical Cluster, Ward], [6], [15], ok,
  [Partition], [7], [15], ok,
)

The *Clinical trials* pack has 12 cases more, 223 numbers, on its demo trial and on the 6-MP leukaemia trial:
baseline characteristics, means over visits, Kaplan--Meier curves with numbers at risk, median times and the log-rank
test, risk differences with Fisher's test, hazard ratios by subgroup and their interaction. They agree to 9 digits or
more, except the hazard ratios: ChartLibre breaks tied times by Efron's method, as R does, JMP by Breslow's. With few
ties the third digit at most moves; on the 6-MP trial, which has many, the ratio is 4.82 against 4.52.

The quartiles differ by definition: ChartLibre interpolates between the (n−1)p-th values (NumPy's default), JMP
takes the (n+1)p-th. The logistic and nonlinear fits are iterated by both programs until they converge, which
leaves the last digits to each one's stopping rule.

#note[
  Every number, with its verdict, is in two pages beside this manual in the source: `app/docs/validation/nist_report.html`
  and `app/docs/validation/jmp_comparison.html`. `dev/tools/nist_report.py` and `dev/tools/compare_results.py` write them
  again; `dev/tools/jmp_compare.py run` runs the cases in a JMP of your own.
]
