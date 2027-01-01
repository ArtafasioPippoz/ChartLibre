#import "helpers.typ": *

= Data operations <data-operations>

A *data operation* takes the data of one or more series already on a chart and computes something from it: a smoothed curve, a fitted model, a spectrum, the position of the peaks, a statistical test. The result is added to the chart as new series (and, where it is data, as a new table), so it can be styled, exported and operated on again like anything else. Under each operation, *Computed with* names the SciPy, scikit-learn, statsmodels or NumPy functions that do the calculation, each linked to its documentation — the place to read exactly what a method does and what its parameters mean.

== The Analysis page

The data operations are on the *Analysis* page of the navigation rail, with the table analyses (see @analysis-chapter), New chart and the design of experiments: a section per category, one open at a time. Each card has an icon, a name and the start of its description, the whole of it as the tooltip; a click opens it. To find an operation by what it does, use the search of *Guided analysis* or *Cmd/Ctrl+K* from anywhere (see @guided-analysis).

#defs(
  [*Graph*], [*New Chart* — creates a new chart (see @creating-a-chart); Function.],
  [*Basic Analysis*], [Distribution, Fit Y by X (analyses of a table), Statistics.],
  [*Quick answers*], [Is it normal?, Has it changed over time?, Is it in control?],
  [*Models*], [Fit Model, Partition, Neural, Regression, Fit Curve, Gaussian Process, Time Series, Predict with a saved model.],
  [*Quality and Process*], [Control Chart, with the process capability; Advanced SPC, Wafer Map, Gage R&R, Method Comparison; *Pareto Plot* and *Ishikawa Diagram* (cause and effect, the fishbone), which open New chart on those chart types.],
  [*Multivariate Methods*], [Multivariate, Principal Components, Decomposition, Factor Analysis, Discriminant, Partial Least Squares, Clustering.],
  [*Curves*], [Peaks, Vector Field, Roots, Calculus and function study.],
  [*Signal Processing*], [Smoothing, Filtering, Spectral Analysis, Baseline Correction.],
  [*Prepare Data*], [Explore Outliers, Interpolation, Transform, Geometry.],
  [*Generate Data*], [Random data, Add noise, Create a table from a DOE.],
)

An operation added by you or a plugin (see @advanced-operation) names its own category and place (its `Category` and `Order`); without one it appears under *Other*. *Table Operations* (@query-builder) is on the toolbar of the *Tables* page.

#figure(
  image("../screenshots/screenshot_data_operations.png", width: 100%),
  caption: [The Analysis page.],
)

== How every operation window works

Every operation opens the same kind of window, operating on the figure currently shown:

- *On the left*, in tabs: the *Axis / Series* selector (which axis of the figure, and which of its series to read), and the *Parameters*: at the top the model (the method, with a link to its documentation), under it the parameters of that model. *Fit Curve* and *Function* keep the *Model* on a tab of its own. Each parameter explains itself in its tooltip.
- *On the right*, the *Results* pane: a formatted report of what was computed — tables of numbers, fit statistics, warnings — and below it the log of the computation.
- *At the bottom*, the buttons: *Preview*, *Copy* (copies the report), *OK* and *Close*.

The workflow is always the same:

+ Choose the axis and tick the series to operate on.
+ Choose a model and set its parameters.
+ Click *Preview*. The calculation runs, the report fills the Results pane and the result is drawn on the chart, so you can judge it in place.
+ Adjust and *Preview* again as often as needed. Each Preview replaces the previous one.
+ Click *OK* to keep the result and close the window — or *Close* to discard the preview and leave the chart exactly as it was.

#note[
  Nothing is computed while you are editing. Changing a model, a parameter or the selected series only marks the current result as out of date; *Preview* and *OK* are what run the calculation. A slow operation can be set up calmly, and a half-typed number is never computed.
]

#note[
  A calculation that takes a while — a *Fit Curve* above all — runs in the background. The window stays usable, a *Stop* button and a progress bar appear beside *Preview*, and *Stop* ends the calculation at its next step without changing anything. Closing the window stops it too.
]

=== What an operation writes

When *OK* is clicked:

- Results that are data (a smoothed curve, a spectrum, fitted values) are saved as new *tables* in the project. Their names start with an underscore (`_Smoothing_temperature`, ...) so they are easy to tell apart from imported data in the table list.
- New *series* reading those tables are added to the chart: on the same axis when the result is in the same units as the source (a smoothed or fitted curve), on a new axis of the same figure when it is not (a derivative, a spectrum, a control chart).
- The report is added to the figure's *notes*: a pane below the chart that collects the reports of every operation applied to it, and that goes into exported reports (see @output).
- The operation, its parameters and its report are recorded in the project's *history* (see @history), so it can be reviewed later.

*Statistics* and *Geometry* are the two exceptions: Statistics writes no tables (it reports, and draws a chart only on request), and Geometry writes a query instead of a table.

=== One series or several

Most operations work on *each ticked series separately*, producing one result per series — smooth three series at once, get three smoothed curves. *Decomposition* needs several series and combines them; *Statistics* reports on each series and also compares them in pairs and as groups; *Spectral Analysis* pairs the first ticked series with each of the others for its two-signal estimators.

=== Curves, surfaces and fields

The *Axis / Series* selector labels each series with the shape it found:

#defs(
  [`2D (x, y)`], [An ordinary curve — every operation's usual case.],
  [`3D on a grid (x, y, z)`], [The rows form a complete x/y grid, so the surface is read exactly as measured.],
  [`3D scattered (x, y, z)`], [Points with no grid. Operations that need a grid interpolate onto one and leave everything outside the samples' convex hull blank, rather than inventing values where nothing was measured.],
  [`vector field (x, y, u, v)`], [Shown for information; no operation computes on vector fields yet.],
)

Five operations also work on surfaces: *Fit Curve*, *Function*, *Peaks*, *Roots* and *Calculus and function study*. *Smoothing* has its own 2D and 3D models, and *Geometry* moves 3D series in space. Each is described below.
#example("op_surface", width: 90%)


// ======================================================================
== Graph

=== Function — plot a function <function>
Evaluates a function from the same library as Fit over a range and draws it, with no data and nothing fitted. Choose the function in the *Library* list - searched, pictured and coloured as Fit Curve's - type its parameter values, the *start* and *stop* of the range, the number of *points* and the *spacing* (linear, or logarithmic for log axes). For a surface function, the range is a grid in x and y.

Your own functions, a SymPy *Expression* or a Python *Code*, are on the *Function* tab - the stored ones chosen at its top (*Export* writes one to a file), each shown in one form, read only: its kind, its *Parameters* with their values (`a=1, b=2` - a parameter with no value is an error, said under the field), the expression or code, and the x range (and y, for a function of x and y), the one part changed here, under it - the library's Parameters and the ranges in Charts are hidden there - and kept in the project with their parameter values and range; Fit offers them under *Stored functions*, and New Chart as a data source. Function draws one as a live series: no table is written, the chart is evaluated from the function each time it is drawn, so a function saved again with a new formula redraws it. Functions are made and changed with *New* and *Edit*, here and in Fit Curve, or in *Functions and scripts* (its page *Functions*), the same form; the window opens on the project's first one, and the Tables list's *Draw function...* opens it on the one chosen. An expression or a code that uses y is a surface, z = f(x, y), drawn over the x and y ranges of *Charts* as a *Surface Plot*, a *3D Scatter* or a (filled) *Contour*, on a new axis or a new figure - a curve can also go on the current axis. Past 100,000 points (x by y) Preview and OK ask first: a live series is computed again each time it is drawn. They run code on this computer when drawn or fitted, so the functions of a project made on another computer run only once trusted: their code is shown first, and the answer is remembered on this computer until the code changes. Functions saved on this computer are trusted already.

A *Code* function is a Python function named like the stored function. Its arguments are the parameters only: `x` (and `y`, which makes it a surface) are given, not passed. It puts its result in `f_numeric` and returns it; `np` (NumPy) and `sp` (SymPy) are ready to use:

```python
def Gaussian(A, mu, s):
    f_numeric = A * np.exp(-(x - mu)**2 / (2 * s**2))
    return f_numeric
```

The range is typed as *xmin* and *xmax* (and *ymin* and *ymax* for a surface). If the code cannot be used, the report says how to write it. Tables, saved queries and stored functions share one set of names; the *More* menu of the *Tables* page renames any of them, and renaming a function updates the charts that draw it. Deleting a function names the charts it would leave empty.

#use[Seeing the shape of a model before choosing it, drawing a theoretical or reference curve beside measurements, checking starting values before a fit, generating synthetic test data.]

// ======================================================================
== Basic Analysis

=== Statistics — tests and summaries
Reports descriptive statistics and hypothesis tests on the ticked series, and can add a chart of what was tested. It is described fully in @statistics.

=== Sample size and power — planning a study
Of the effect size, the number of observations and the power, give two and get the third, for the t tests, one-way ANOVA, one and two proportions and a correlation. It reads no data: the report states the answer, and OK draws power against the number of observations. _Smallest detectable effect_ answers "what can I see with the runs I have". Effect sizes are Cohen's: _d_ (difference over standard deviation) for t tests, _f_ for ANOVA, _h_ for proportions (computed from the two proportions), _r_ for a correlation.

#refs("statsmodels.stats.power.TTestIndPower", "statsmodels.stats.power.FTestAnovaPower", "statsmodels.stats.power.NormalIndPower")
#use[How many patients or samples a comparison needs, before collecting them.]

// ======================================================================
=== Fill missing values
Fills the gaps of the numeric columns you choose by the *mean*, the *median*, the *nearest rows* (k-NN, distances on standardized values) or *chained equations* (MICE); the last two need at least two columns. *OK* writes a new table, `<name>_filled`, with each column filled beside a mark that is 1 where the value was missing. A filled value is a guess: a test run on it counts it as measured.

== Models

=== Regression — robust and machine-learning regression
Fits a curve through a series with models that do not assume an algebraic formula, and evaluates it on a dense grid over the data's x range.

#defs(
  [*RANSAC*], [Robust straight line: fits random subsets (*max trials*) and keeps the one most points agree with. Ignores gross outliers completely. *Inlier threshold* is how far from the line, in the units of y, a point still counts; set it on a steep line, where *Auto* (the median absolute deviation of y) is too wide.],
  [*Huber*], [Robust straight line that down-weights large residuals; *epsilon* near 1 is more robust, larger behaves like ordinary least squares; *alpha* regularizes.],
  [*Isotonic*], [The best-fitting curve that only rises (or only falls, or *auto*). No shape assumed beyond monotonicity.],
  [*Random Forest*], [Average of many regression trees (*estimators*, *max depth*). Flexible, step-like. More *points per leaf*, here and in Gradient Boosting, give a smoother curve.],
  [*Gradient Boosting*], [Trees added one after another, each correcting the last (*learning rate*). Flexible and often accurate.],
  [*Theil-Sen*], [Robust straight line from the median of the slopes through the pairs of points; nothing to set.],
  [*Support Vector (SVR)*], [A smooth curve with a radial basis kernel. *Penalty C* sets how closely it follows the data, *epsilon* the width of the tube where errors cost nothing, *gamma* how local it is. x and y are standardized first, so the settings do not depend on the units. *Choose by cross-validation* tries several C and gamma and keeps those that best predict points left out of the fit.],
  [*Nearest Neighbors (k-NN)*], [The mean of the *neighbors* closest points, all alike or weighted *by distance*. By distance the curve passes through the points and R² says nothing. *Choose by cross-validation* picks how many.],
  [*M-estimator*], [A robust straight line by iteratively reweighted least squares: points far from it weigh less (*Huber*) or nothing (*bisquare*).],
  [*Quantile*], [The line with a chosen share of the points under it: 0.5 is the median line, 0.9 the upper edge of the cloud.],
)

#refs("sklearn.linear_model.HuberRegressor", "sklearn.linear_model.RANSACRegressor", "sklearn.isotonic.IsotonicRegression", "sklearn.ensemble.RandomForestRegressor", "sklearn.ensemble.GradientBoostingRegressor", "sklearn.linear_model.TheilSenRegressor", "sklearn.svm.SVR", "sklearn.neighbors.KNeighborsRegressor")
#example("op_regression")
#use[A trend through outlier-heavy data (RANSAC, Huber, Theil-Sen), a calibration that must be monotone (Isotonic), a flexible non-parametric trend when no formula is known.]

=== Fit Curve — fit a model to data
Fits a mathematical model y = f(x; parameters) to a series by least squares and adds the fitted curve beside the data. The curve is the model itself, a function of the project with the fitted parameters (see the *Function* section of Series properties), drawn over the data's x range - not a table of points. It is the most complete operation in ChartLibre.

*The model.* The model list shows the function library by family, each function with its description and a small picture, blue for a formula and orange for one computed numerically. The search looks in the names, families, descriptions and keywords. *New* writes a function of your own there, a formula or Python code, and *Edit* changes the chosen one - one of the library's is copied into the project; once saved, it is the model. The library's:

#defs(
  [*Basic functions*], [Constant, linear, polynomials up to degree 10, reciprocal, logarithmic, power law, rational.],
  [*Growth and saturation*], [Exponential growth and decay, double exponential, saturation, Michaelis–Menten, Hill.],
  [*Sigmoidal curves*], [4- and 5-parameter logistic, Richards, Gompertz, error-function, tanh and arctan sigmoids, double-logistic pulse.],
  [*Peak functions*], [Gaussian, Lorentzian, pseudo-Voigt, Voigt, asymmetric Gaussian, Pearson VII.],
  [*Periodic functions*], [Sine, cosine, damped sine, linear chirp.],
  [*Statistical distributions*], [Normal, lognormal, Weibull, gamma, beta and Cauchy densities and distribution functions, Student's t density.],
  [*Special functions*], [Sine, cosine, exponential and logarithmic integrals, Fresnel, Dawson, sinc, Airy, Bessel, elliptic integrals and Jacobi's functions, dilogarithm, Fermi–Dirac, log-gamma, digamma.],
  [*Orthogonal polynomials*], [Legendre, Chebyshev, Hermite and Laguerre, of the degree you give.],
  [*Waveforms*], [Square, triangle and sawtooth waves, rectangular pulse, ramp, Weierstrass.],
  [*Reliability models*], [Exponential and Weibull survival, Weibull hazard.],
  [*Semiconductor and process*], [Arrhenius, inverse-temperature linear, dose-response power, Poisson yield, process window.],
  [*Adsorption and surface*], [Langmuir, Freundlich, Temkin isotherms.],
  [*NIST reference models*], [The models of the NIST StRD nonlinear regression benchmarks.],
  [*Surfaces*], [For z = f(x, y): plane, with or without interaction, quadratic response surface, paraboloid, saddle, sigmoid, Gaussian (rotated too) and Lorentzian peaks, ripple, circular wave, Airy disc, sinc, laser beam and modes, drum mode, spherical harmonic, dipole, vortex.],
  [*Test surfaces*], [For trying a drawing or an optimiser: Rosenbrock, Himmelblau, Rastrigin, Ackley, peaks, monkey saddle.],
  [*User functions / User surfaces*], [Your own, written with the Function Creator (see @advanced).],
)

The *Multi-peak builder* creates a sum of *N* Gaussian, Lorentzian or pseudo-Voigt peaks plus an offset, optionally with one *shared width* (and shared η) for all peaks — for overlapping peaks in a spectrum. The sum is written as one expression and kept as a function of the project, named after it (`Multi_Gaussian_2` for two Gaussians).

*The parameters.* The table lists each parameter with its *initial value*, *lower and upper bounds* and a *fixed* flag. *Estimate* fills the initial values from the data — with the function's own estimator when it has one, or a random search of the parameter space when it does not. A good starting point matters: a least-squares fit started in the wrong place converges confidently to the wrong answer.

*The algorithm.*
#defs(
  [*Trust region* (default)], [Bounded least squares. Right for most fits.],
  [*Dogleg box*], [Bounded least squares, often better when a parameter ends up on a bound.],
  [*Levenberg-Marquardt*], [Classic unbounded least squares; bounds are ignored.],
  [*Nelder-Mead*, *Powell*], [Derivative-free local methods, for rough or noisy objective functions.],
  [*Differential evolution*, *Dual annealing*, *Basin hopping*, *SHGO*, *Monte Carlo*], [Global methods: search the whole box defined by the bounds, then finish with a local fit. Use them when the result depends on the starting point.],
)
*Loss* sets how large residuals are weighted: plain least squares trusts every point; the robust losses (soft L1, Huber, Cauchy, arctan) limit how much one bad point can pull the fit. *Max evaluations* caps the work.

*Weights* says how much each point counts: *Equal*; *Relative* (each residual divided by its value, for data spanning orders of magnitude); or *Error bars*, each residual divided by the error in the series' *yerr* column, so a precise point counts more — the report then gives the chi-squared and the chi-squared per degree of freedom.

*Global fit.* Tick two or more series and the fit is global: one model fitted to all of them at once. Under the parameter table, *Shared* lists the parameters: a shared one has one value for every series (one row of the table), the others one value per series (a row each, named after its series). Fit, Preview and OK work as for one series; each series gets its own curve, report and output table, and the errors account for what the series share.

*The report* gives the fitted expression, each parameter with its standard error, t value, p value and 95% confidence interval, the parameter correlation matrix, and goodness of fit (R², RMSE, residual sum of squares, reduced chi-squared, AIC and BIC). Parameters can be copied, saved as CSV, or reused as the starting point of the next fit.

*Extra output:* *confidence band* (where the true curve lies, given the parameter uncertainty), *prediction band* (where a new measurement would fall), both at the *level* you set (95% at first), a *residuals vs x* chart (structure in the residuals means the model is missing something) and a *measured vs fit* chart (a perfect fit lies on the diagonal). Fitted values and residuals are saved to an *output table* when something needs one: the bands, the residual charts, a 2D, global or multi-peak fit, a model written as code, or dates on x.

#refs("scipy.optimize.least_squares", "scipy.optimize.minimize", "scipy.optimize.differential_evolution", "scipy.optimize.dual_annealing", "scipy.optimize.basinhopping", "scipy.optimize.shgo")
#example("op_fit")
#use[Extracting physical parameters (a rate constant, a peak position, an EC50), calibration curves, comparing candidate models. ChartLibre's fit has been checked against the certified NIST StRD reference results.]

=== Gaussian Process — a fit with its own uncertainty
Gaussian process regression: a smooth curve through the data *and* a ±2σ band saying how certain the curve is at each x — narrow where the data are dense, wide in gaps and beyond the ends. The result is three series: the mean and the two band edges.

#defs(
  [*RBF*], [Very smooth curves.],
  [*Matern (ν = 1.5)* / *(ν = 2.5)*], [Rougher curves (once / twice differentiable) — often more realistic for physical data.],
  [*Rational Quadratic*], [A mix of length scales — for data with both slow and fast variation.],
)

*Length scale* (how quickly the curve may vary with x) and *noise level* (a share of the variance of y) are starting guesses: both are optimized during the fit, and the fitted kernel and log marginal likelihood are reported. Untick *Adjust to the data* to fit with exactly the values you typed. *Band* is how many standard deviations the band goes either side of the mean (2 is about 95%).

#refs("sklearn.gaussian_process.GaussianProcessRegressor", "sklearn.gaussian_process.kernels.RBF", "sklearn.gaussian_process.kernels.Matern", "sklearn.gaussian_process.kernels.RationalQuadratic", "sklearn.gaussian_process.kernels.WhiteKernel")
#use[Interpolating sparse or expensive measurements with an honest uncertainty; deciding where the next measurement would be most informative.]

// ======================================================================
== Quality and Process

=== Control Chart — monitor process stability
Builds a Shewhart control chart and flags the points that signal a change in the process. The chart is drawn on a new axis with its centre line, control limits and, optionally, the A/B/C zones.

The key point of a control chart is where its limits come from: never from the standard deviation of all the data (a process that drifted has a large overall spread *because* it drifted), but from the variation *within* short stretches of it — the moving range for individual values, the range or standard deviation within subgroups otherwise.

#defs(
  [*Individuals (I-MR)*], [One measurement per point; sigma from the average moving range.],
  [*Moving range (MR)*], [The companion chart of point-to-point ranges.],
  [*X-bar and R*], [Means of consecutive *subgroups* of size n (2–25), sigma from the average range. For n up to about 8.],
  [*X-bar and S*], [The same, sigma from the subgroup standard deviations. Better for larger subgroups.],
  [*I-MR-R/S (between/within)*], [Subgroups that differ by nature, as wafers, lots or set-ups: three charts, in a figure of their own (see below).],
  [*p*], [Fraction defective per sample. Needs a *sample size column*; limits widen and narrow with the sample size.],
  [*np*], [Count defective per sample, constant sample size.],
  [*c*], [Defects per unit, constant area of opportunity.],
  [*u*], [Defects per unit with a varying sample size (needs the sample size column).],
)

#defs(
  [*Sigma limit*], [Distance of the limits from the centre, in sigmas; 3 is the Shewhart convention (about one false alarm per 370 points on a stable process).],
  [*Nelson rules*], [Besides points beyond the limits (rule 1), flag patterns inside them: 9 points in a row on one side of the centre (2), 6 steadily rising or falling (3), 14 alternating up and down (4), 2 of 3 beyond 2σ (5), 4 of 5 beyond 1σ (6), 15 in a row within 1σ (7), 8 in a row outside 1σ on both sides (8). The zone rules (5–8) are switched off on charts whose limits move with the sample size.],
  [*Exclude violations*], [Recompute the limits without the flagged points — the "trial limits, then revised limits" step. Use it only when the flagged points have a known cause that has been removed.],
  [*Draw*], [Centre line, limits, zones, and violations as separate markers.],
  [*LSL, USL, Target*], [Specification limits, either or both, for the *process capability* of an Individuals or X-bar chart. Empty: none.],
)

The report lists each signalling point and the rule it broke. A chart with no signals says the process is *stable* — which is not the same as meeting a specification.

With a specification limit the report adds the *process capability*, from the chart's own within sigma (moving range or subgroups): *Cp* = (USL − LSL) / 6σ#sub[within] and *Cpk*, the nearer limit's distance from the mean over 3σ#sub[within] (with *Cpl* and *Cpu*); *Pp* and *Ppk*, the same with the overall standard deviation; *Cpm* with a target; and the share below LSL and above USL — observed, and expected under a normal, in % and parts per million. On an Individuals chart the limits are drawn as lines. Capability describes a stable process: when points signal, the report says to read the indices with care.

An X-bar chart takes its limits from the spread inside the subgroups: where the subgroups differ from one another for reasons of their own, it signals all the time. *I-MR-R/S* draws three charts instead: the subgroup means as individuals, with limits from their own moving range; that moving range; and the range inside each subgroup (its standard deviation above 8 values). The report splits the variation into _sigma within_ (R̄/d2 or s̄/c4), _sigma between_ (√(σ#sub[means]² − σ#sub[within]²/n), never below 0) and _sigma between/within_, the two together. The Nelson rules apply to the means; the two charts of spreads signal only beyond their limits.

With *Use the limits saved by Advanced SPC* an Individuals or X-bar chart is judged by the limits kept in the _SPC limits_ table for the measurement of the same name (the pooled-within set, or the machine's when there is only one) instead of the data's own: new data against limits set earlier. The limits' sigma multiple replaces the one above.

#use[Manufacturing and laboratory quality control, monitoring any process over time.]
#example("op_control_chart")

=== Advanced SPC — several machines making the same thing
An analysis of a table (quality pack) for one measurement taken on one machine or on several. Cast the *Measurement*, and where there are any the *Machine*, the *Time or order*, the *Subgroup* and *Other factors* (shift, operator, lot). The machine is a column of the table: with a table per machine, first join them into one (a Union query) with a column naming each. The chart is chosen for you (I-MR, X-bar and R, X-bar and S) unless you name it.

#defs(
  [*Calculate limits*], [Limits for each machine, pooled from the variation inside the machines, and overall. _Find outliers_ proposes points; only those you tick are left out, with the cause you write. The limits are kept in the _SPC limits_ table; replaced ones stay there, marked superseded, with date and reason.],
  [*Spread*], [The moving range, R or S of each machine beside its chart. Read it first: while it signals, the other limits are not to be trusted.],
  [*Chart*], [Automatic, or individuals, X-bar with R or S, or one for small shifts of the mean. *EWMA* plots a weighted mean of the points (the weight _lambda_, 0.2 by default: smaller sees smaller shifts) between limits that open up to a constant. *CUSUM* plots the running sums of the deviations from the centre beyond _k_ sigmas (0.5 looks for a shift of one sigma) and signals beyond _h_ sigmas (5). The centre and sigma are those of the individuals or X-bar chart, and the signals, the table of points and the limits kept are the chosen chart's.],
  [*Signals*], [Beyond the limits or nine on one side (the default), beyond the limits only, or all eight Nelson rules.],
  [*Machines as subgroups*], [With the period (time value, shift, day, week, month) as the subgroup: X-bar and S, the analysis of means, the three-way chart and the variance split between machines and periods.],
  [*Events*], [On the _Events_ page choose a table with a date, a machine (empty: all of them) and a kind of event, and say how long each kind acts: a number of points or a time (maintenance, a stop), or until the next one of its kind (a new lot, a setting). The report says whether signals are commoner while an event acts, whether level or spread change, and which events were acting at each signal; a figure marks them under the charts. With few events of a kind no test is made. What goes with a change is not thereby its cause.],
  [*Data checks*], [The report opens with what to put right first: missing values or times, double records, coarse rounding, stuck values, gaps, two groups mixed.],
  [*At a signal*], [Every report ends with the steps to follow. Troubleshooting against the saved limits also adds each new signal to the _SPC signal log_ table: write there the data checked, the cause and the action; a later run leaves those rows as they are.],
  [*Troubleshoot*], [Saves no limits; judges by these data or by the saved limits. Says which machine to look at first and why, then: a partition tree (machine, other factors, calendar), tests of randomness, trend, changes of level and cycles, the mean by weekday and hour as a heatmap when the time is a date, season and residual charts, machines that move together, and what is odd in the data.],
)

The many tests of the troubleshooting say only results with p below 0.01. They point at where to look: a machine ranked first is not thereby at fault.

#use[Setting up and watching the control charts of parallel machines, fillers, moulds or lines.]

// ======================================================================
== Multivariate Methods

=== Decomposition — several series together
The one operation that combines *several* series into one calculation. Every ticked series is resampled onto a common grid of *n grid* points over their shared x range, giving a matrix with one column per series.

#defs(
  [*PCA*], [Principal components: the directions of greatest shared variation, ranked by the share of variance each explains (reported).],
  [*Fast ICA*], [Independent components: separates signals that were mixed together (the classic "cocktail party" problem).],
  [*NMF*], [Non-negative factors: parts that add up to the series, for data that cannot be negative (spectra, concentrations).],
  [*t-SNE*, *Isomap*, *Locally Linear Embedding*], [Manifold learning: places each grid sample as a point in 2D so that similar samples are close, drawn as a scatter on a new axis. Exploratory — the axes of the map have no units. *Perplexity* (t-SNE) and *neighbours* (Isomap, LLE) set how local the structure is.],
)

*Components* sets how many to extract. PCA, ICA and NMF draw each component as a curve over the shared x.

#refs("sklearn.decomposition.PCA", "sklearn.decomposition.FastICA", "sklearn.decomposition.NMF", "sklearn.manifold.TSNE", "sklearn.manifold.Isomap", "sklearn.manifold.LocallyLinearEmbedding")
#use[Finding the few patterns behind many correlated signals (several sensors, many spectra), separating mixed sources, exploring similarity.]

=== Clustering — group similar data
Groups the points of a series into clusters and writes each row's cluster number into a `ClusterId` column of the source table. The result is drawn either as *one series coloured by ClusterId* or as *separate series per cluster* (each with its own legend entry and style).

#defs(
  [*K-means / vector quantization*], [SciPy's k-means: a fixed *number of clusters*, each the set of points nearest one centre. *Whiten* rescales features first; *iterations* and *threshold* control convergence.],
  [*Hierarchical / agglomerative*], [Merges the closest points and groups step by step. *Linkage*: single, complete, average, weighted, centroid, median, Ward. Cut either at a number of clusters or at a *distance threshold*.],
  [*scikit-learn*], [K-Means, Mini-Batch K-Means, Bisecting K-Means, Agglomerative, *DBSCAN* and *OPTICS* (density-based: find clusters of any shape and leave noise points unassigned; set the neighbourhood radius *eps* and *min samples*), Birch, Mean Shift, Spectral Clustering, Gaussian Mixture.],
)

*Features* chooses which numeric columns of the series are used. A *max runtime* stops algorithms that scale badly on large tables.

#refs("scipy.cluster.vq.kmeans2", "scipy.cluster.hierarchy.linkage", "scipy.cluster.hierarchy.fcluster", "sklearn.cluster.KMeans", "sklearn.cluster.MiniBatchKMeans", "sklearn.cluster.DBSCAN", "sklearn.cluster.OPTICS", "sklearn.cluster.AgglomerativeClustering", "sklearn.cluster.SpectralClustering", "sklearn.cluster.Birch", "sklearn.cluster.MeanShift", "sklearn.mixture.GaussianMixture")
#example("op_clustering")
#use[Finding natural groups — material phases, customer segments, operating regimes — and then analysing each group separately.]

// ======================================================================
== Curves

=== Peaks — find and measure peaks
Finds the local maxima (and/or minima) of a series and measures each one: position, height, *prominence*, width at half prominence and the x bounds of that width. The peaks are marked on the chart and listed in the report.

A raw search for local maxima on real data returns hundreds of hits, almost all noise, so Peaks is built around the filters that decide what counts as a peak:

#defs(
  [*Model*], [*Maxima*, *Minima*, or *Maxima and minima*.],
  [*Filter by*], [*Prominence* (default): how far a peak stands above the higher of the two valleys either side of it. It works on a sloping or raised baseline. *Height*: the value compared with zero, meaningful only when the baseline is at zero.],
  [*Threshold*], [The minimum prominence or height, as a fraction of the signal's full range (0.1 keeps peaks standing at least a tenth of the range above their surroundings).],
  [*Distance*], [Minimum separation in points; of two peaks closer than this, the more prominent is kept. This is what stops one noisy peak being reported as several.],
  [*Min width*], [Minimum width at half prominence, in points. Raise it to reject single-sample spikes.],
  [*Limit*], [Keep at most this many peaks, the most prominent first.],
)

#refs("scipy.signal.find_peaks", "scipy.signal.peak_prominences", "scipy.signal.peak_widths", "scipy.ndimage.maximum_filter")
#example("op_peaks")
#use[Spectroscopy and chromatography (peak positions and widths), finding cycles and extremes in any signal. The half-prominence bounds are exactly what *Calculus and function study* needs to integrate a peak's area.]

On a *surface*, Peaks finds local maxima and minima in two dimensions with the same parameters.

=== Roots — find where a series crosses a level
Finds every x at which the series crosses a chosen *level* — the zeros of y(x) − level. It first scans consecutive samples for a change of sign (each such pair *brackets* a crossing), then refines each bracket with a numerical solver on an interpolating curve. Because the solvers cannot leave their bracket, refining can only improve the answer. Each root is reported with its direction (rising or falling), the solver's iterations and its residual.

#defs(
  [*Model (solver)*], [*Brent* (default, fast and safe), *Bisection* (slowest, most robust), *TOMS 748* (often fewest iterations), *Newton (secant)*.],
  [*Level*], [The y value to solve for; 0 finds the zeros.],
  [*Interpolation*], [What the series does between samples: *Straight line* (claims nothing the samples do not say), *Cubic spline* or *Monotone cubic (PCHIP)* (better for smooth signals; a spline can overshoot noisy data into crossings that are not there).],
  [*Tolerance digits*], [How many decimal places of x the solver must settle.],
  [*Max iterations*], [Per crossing.],
  [*Limit*], [Keep the first N crossings in x order.],
)

#refs("scipy.optimize.brentq", "scipy.optimize.toms748", "scipy.optimize.newton", "scipy.interpolate.CubicSpline", "scipy.interpolate.PchipInterpolator")
#example("op_roots")
#use[Titration endpoints, the time a response falls to half its value, threshold crossings, the temperature at which a difference changes sign, the zero crossings of a derivative (maxima and minima).]

On a *surface*, Roots traces the *level curve* z = level — a contour line — instead of a list of points.

=== Calculus and function study — derivatives, integrals and the study of a function
Computes the derivative or the integral of a series: exact, as a formula, for a series drawn from a stored function; numerical, from the points, for any series. Two things that are easy to get wrong are built into the numerical ones:

- *Smoothing inside the derivative.* Differentiation amplifies noise: a finite difference divides by a small step, so small noise becomes large noise. The default derivative fits a low-order polynomial over a moving window and differentiates that (Savitzky–Golay), smoothing and differentiating in one step.
- *Baseline removal inside the integral.* The area under a peak is meaningless if the signal does not return to zero, because a constant offset adds offset × width to the area.

#defs(
  [*Analytic derivative (SymPy)*], [For a stored function only, and its default: the derivative as a formula, of *order* 1, 2, 3… The result is a new stored function of the same parameters. For a function of x and y, *Operator* chooses the partial derivatives, the gradient magnitude, the Laplacian, the Hessian determinant, or the divergence and the curl of the field (f, v), where you type *v(x, y)*. For a complex field it is the complex derivative f′(z).],
  [*Analytic integral, antiderivative (SymPy)*], [For a stored function only: the antiderivative as a formula, its constant 0, or 0 at the start of the interval. For a function of x and y: in x, in y, or in both. For a complex field: the complex antiderivative. A curve's or a surface's result is compared with the area under the function over the interval drawn, and refused when the two differ. Those of the library functions that SymPy does not find (Weibull, Gamma, Beta, Lognormal, Voigt, Hill...) are written in the application; @functions-table lists what each has. Many functions have no closed form: the message says so, and the numerical integrals remain. What is found is kept with the function in the project, so the next time is immediate.],
  [*Derivative (Savitzky-Golay)*], [Default for points. *Window* (points per local fit; larger smooths more), *polynomial order*, and *derivative order* (1 for the slope, 2 for the curvature).],
  [*Derivative (finite difference)*], [Plain central differences: exact on clean data, noisy on measured data.],
  [*Derivative (spline)*], [Differentiates a smoothing spline; *smoothing* 0 passes through every point, larger values allow the spline to depart from noisy data.],
  [*Integral (cumulative)*], [The running integral (trapezoidal rule), as a new curve.],
  [*Integral (total area)*], [One number: the area under the curve. *Simpson's rule* is more accurate on smooth data. *Baseline*: none, subtract the minimum, or subtract the straight line between the endpoints.],
  [*Derivative (surface gradient)*], [For a surface: the gradient magnitude at each point, with ∂z/∂x and ∂z/∂y alongside.],
  [*Integral (surface volume)*], [For a surface: the volume under it.],
)

*Function study*, a tick box of the two analytic models, draws instead a figure with the axes you tick. For a curve: the function with its zeros, maxima, minima, inflections and asymptotes marked, the first and second derivatives, the antiderivative. For a function of x and y: the function with its critical points, and a map for each operator. For a complex field: the field with its zeros and poles, the derivatives and the antiderivative. The report lists the formulas, the domain, the symmetries and period, the limits, the points and the asymptotes, and is kept with the figure.

Derivatives are drawn on a new axis by default (a slope is in different units from the data). On a date axis, the derivative is expressed per natural unit of the sampling interval — per day for daily data — rather than per second.

#refs("scipy.integrate.trapezoid", "scipy.integrate.simpson", "scipy.integrate.cumulative_trapezoid", "scipy.signal.savgol_filter", "scipy.interpolate.UnivariateSpline")
#example("op_calculus")
#use[Rates of change (velocity from position, growth rate), finding inflection points, peak areas (concentration from a chromatogram), totals from rates (energy from power).]

// ======================================================================
== Signal Processing

=== Smoothing — reduce noise
Produces a smoothed copy of a series, drawn beside the original. The *data type* selector chooses between models for curves (1D), surfaces (2D) and volumes (3D).

*Curves (1D):*
#defs(
  [*Moving Average*], [Mean over a sliding *window*, optionally centred. Simple; flattens peaks.],
  [*Savitzky-Golay*], [Local polynomial fit over a window. Smooths while preserving peak heights and widths better than a moving average. Can also return a derivative.],
  [*Gaussian Filter*], [Weighted average with a Gaussian kernel of width *sigma*.],
  [*Median Filter*], [Median over a window. Removes isolated spikes and keeps sharp steps.],
  [*Wiener Filter*], [Adaptive: smooths more where the local variance is close to the noise level.],
  [*Smoothing Spline*], [A spline of degree *k* with smoothing factor *s* (0 passes through every point).],
  [*LOWESS / LOESS*], [Locally weighted regression on a *fraction* of the data around each point, with robustness *iterations* that down-weight outliers.],
  [*Kalman Smoother*], [A state-space smoother; set the *process* and *measurement variances*. Good for tracking a slowly changing level in noisy readings.],
  [*FFT Low-Pass*], [Removes frequencies above a *cutoff ratio* of the spectrum.],
  [*Butterworth Filter*], [A classic low-, high- or band-pass filter of a given *order* and *cutoff*, applied forward and backward (no phase shift).],
  [*Wavelet Denoising*], [Thresholds the wavelet coefficients (*wavelet*, *level*, *threshold mode* and *factor*). Keeps sharp features that linear filters blur.],
  [*Whittaker-Eilers*], [Penalized least squares with smoothness *lambda* and difference *order*. Fast, handles any length.],
  [*Hodrick-Prescott*], [Separates a smooth trend from cycles (*lambda*: 1600 is the convention for quarterly data).],
  [*Total Variation Denoising*], [Removes noise while keeping steps sharp (*weight*). Ideal for piecewise-constant signals.],
)

*Surfaces (2D) and volumes (3D):* Gaussian, Median, smoothing and rectangular bivariate splines, RBF (radial basis function) smoothing, FFT low-pass and Total Variation, each with per-axis sizes where it applies.

#refs("scipy.signal.savgol_filter", "scipy.ndimage.gaussian_filter1d", "scipy.signal.medfilt", "scipy.signal.butter", "scipy.signal.sosfiltfilt", "scipy.signal.wiener", "scipy.interpolate.UnivariateSpline", "scipy.linalg.solveh_banded", "statsmodels.nonparametric.smoothers_lowess.lowess", "statsmodels.tsa.filters.hp_filter.hpfilter")
#example("op_smoothing")
#use[Making a trend visible in noisy data, preparing a signal for peak finding or differentiation. When in doubt, start with Savitzky-Golay or LOWESS.]

=== Filtering — filter, detrend or demodulate
Changes the signal itself in the frequency domain — the complement of Spectral Analysis, which only measures it.

#defs(
  [*IIR filter*], [Family *Butterworth* (maximally flat), *Chebyshev I/II* or *Elliptic* (sharper roll-off with ripple: set *ripple* and *attenuation* in dB), or *Bessel* (best preserves wave shape). Response *lowpass*, *highpass*, *bandpass* or *bandstop*, with an *order* and one or two *cutoffs*. Applied forward and backward, so there is no phase shift; ripple and attenuation are those of the two passes together.],
  [*FIR filter*], [Linear-phase filter with a number of *taps* and a *window*, centred on each point: no phase shift. No ringing on steps.],
  [*Analytic signal*], [Via the Hilbert transform: the *amplitude envelope*, *instantaneous phase* or *instantaneous frequency*. Used for AM demodulation and vibration envelopes. All three describe one oscillation around zero: *Remove first* takes out what it oscillates around (*Auto*: the trend line when there is one, else the mean), and *Carrier from* / *to* keep one band when there is noise or more than one tone. The frequency is averaged over about one cycle, or over the *samples* you set. Where the amplitude is under the *amplitude threshold* (10% of its largest value), phase and frequency are left empty. Both are drawn on axes of their own.],
  [*Detrend*], [Removes a *linear* trend or a *constant* (the mean), on its own or before filtering.],
)

Two settings say how much a filter does:

#defs(
  [*Threshold*], [An amplitude, in the units of y. A lowpass takes out only the fast changes smaller than it, so noise goes and edges and peaks stay; a highpass or a bandpass keeps only what is larger than it. *None* is the whole filter.],
  [*Strength*], [How much of the change is made, for the filters and Detrend: 100% is the whole filter, 50% goes halfway from the data to it.],
)

At the cutoff a Butterworth, a Bessel and a FIR filter halve the amplitude. For Chebyshev I and Elliptic the cutoff is where the ripple ends, for Chebyshev II where the full attenuation begins.

The cutoffs are in the same units as the sampling frequency, which is taken from x as in Spectral Analysis.

#refs("scipy.signal.iirfilter", "scipy.signal.firwin", "scipy.signal.bessel", "scipy.signal.sosfiltfilt", "scipy.signal.hilbert")
#example("op_filtering")
#use[Removing mains hum (bandstop at 50/60 Hz), separating slow drift from fast signal, extracting an envelope.]

=== Spectral Analysis — analyse frequencies
Computes how a signal's energy is distributed over frequency, or how it correlates with itself or another signal over lag. The results are drawn on a new axis.

#defs(
  [*Power spectral density (Welch)*], [The standard estimate of power per frequency for a noisy signal: averages the spectra of overlapping segments.],
  [*Cross spectral density (Welch)*], [For a pair of signals: where they share power, and with what phase.],
  [*Coherence*], [The normalized cross spectrum: how linearly related two signals are at each frequency, from 0 to 1.],
  [*Magnitude / Phase (unwrapped) / Angle (wrapped) spectrum*], [The raw one-sided FFT, for deterministic signals where Welch's averaging would smear sharp peaks. A *window* over the whole signal reduces the leakage of a tone cut mid-cycle; for the phase, an *amplitude threshold* leaves empty the frequencies too weak to have one.],
  [*Laplace transform (damped FFT)*], [The FFT of the signal weighted by e#super[−σt], for decaying or growing signals. *Damping σ* = 0 reduces it to the Fourier transform.],
  [*Wavelet power spectrum (Morlet)*], [Frequency content *over time* — how the spectrum changes along the signal. *Morlet w0* trades frequency resolution for time resolution; *scales* sets how many frequencies are evaluated.],
  [*Autocorrelation*], [How similar the signal is to itself shifted by each lag — reveals periodicity.],
  [*Cross-correlation*], [The same between two signals — reveals which one leads and by how much.],
)

The *sampling frequency* is derived from the spacing of x (with a warning if the spacing is not uniform) or typed in. Welch estimators take a *segment length*, *overlap*, *window* and *detrend*; spectra can be *one-sided* and in *decibels* (10 log#sub[10] of a power, 20 log#sub[10] of the amplitude that Magnitude and Laplace give); correlations take *max lags* and a *normalisation* (unbiased, biased, none). Two-signal estimators pair the *first* ticked series with each of the others.

#refs("numpy.fft.rfft", "scipy.signal.welch", "scipy.signal.csd", "scipy.signal.coherence", "scipy.signal.correlate")
#example("op_spectral")
#use[Vibration analysis, finding periodicities (seasonal cycles, mains hum), comparing two sensors, checking what a filter should remove.]

=== Baseline Correction — subtract a background
Estimates the slowly varying background under a spectrum or chromatogram and subtracts it. Peak heights and especially peak areas are wrong until this is done.

#defs(
  [*Asymmetric Least Squares (AsLS)*], [A smooth curve fitted to stay below the data: points above it cost little, points below cost a lot. *Lambda* sets its stiffness (larger bends less into narrow peaks), *p* its asymmetry (smaller pushes it further below; keep it well under 0.5), *iterations* the re-weighting passes. Copes with curved and overlapping baselines.],
  [*Rubber band*], [The lower convex hull of the data — a band stretched under it. No parameters, but it cannot follow a baseline that dips inward.],
)

*Draw the baseline* adds the estimated background as its own series, so the correction can be checked by eye.

#refs("scipy.sparse.linalg.spsolve")
#example("op_baseline")
#use[Raman, IR, XRD and fluorescence spectra; chromatograms with drift — always before measuring peak areas.]

// ======================================================================
== Prepare Data

=== Explore Outliers — detect anomalies
Flags the points of a series that do not belong with the rest, and either *hides* them from the chart or *colours* them.

#defs(
  [*Z-score threshold*], [Points more than *threshold* standard deviations from the mean. Simple, but the outliers themselves inflate the standard deviation.],
  [*Interquartile range*], [Points beyond Q1 − k·IQR or Q3 + k·IQR (*IQR factor* k, 1.5 by default — the box-plot rule). Robust to the outliers it is looking for.],
  [*Median absolute deviation*], [Like the z-score but built on the median and the MAD, so a few extreme values cannot hide each other.],
  [*Rolling median residual*], [Compares each point with the median of a moving *window* around it — finds spikes in a signal that trends or oscillates, where a global rule would flag the peaks of the signal itself.],
  [*Isolation Forest*], [Machine learning: points that are easy to isolate by random splits are anomalous. *Contamination* is the expected fraction of outliers.],
  [*Local Outlier Factor*], [Points in regions much sparser than their *neighbours'* regions.],
  [*One-Class SVM*], [Learns the boundary of the normal points; *nu* bounds the fraction treated as outliers.],
  [*Elliptic Envelope*], [Fits a robust ellipse (Minimum Covariance Determinant) to the cloud; points far outside it are outliers.],
)

The last four judge a point by its position relative to the others in (x, y), not by its value alone, so they can find points that are unusual for their x even when their y is ordinary. Both coordinates are rescaled robustly first, so x and y in different units weigh equally.

*Action*: *Hide them* marks the rows in the table's `Hide` column, which every chart skips — the data stays in the table, and the rows can be un-hidden from the table editor (see @table-editor). *Colour them* keeps every point on the chart and draws the outliers in the chosen *colour* — on a box plot as points in that colour over the box, on a histogram as marks in that colour at the foot of the bars.

From a table (*Data from: Table*), *Chart* draws the column first as a *Scatter Plot* against X, a *Box Plot* or a *Histogram* of its values; the outliers are then found and hidden or coloured on it.

#refs("sklearn.ensemble.IsolationForest", "sklearn.neighbors.LocalOutlierFactor", "sklearn.svm.OneClassSVM", "sklearn.covariance.EllipticEnvelope", "scipy.ndimage.median_filter")
#example("op_outliers")
#use[Cleaning measurement glitches before a fit, flagging anomalous batches, checking how sensitive a result is to a few points.]

=== Interpolation — fill gaps and resample
Evaluates a smooth or fitted curve through a series at new x values: to fill gaps, to resample onto a regular grid, or to extend a little beyond the data.

#defs(
  [*NumPy interp*, *Linear*], [Straight lines between points.],
  [*SciPy CubicSpline*], [A smooth cubic through every point, with a choice of *boundary condition*.],
  [*SciPy PCHIP*], [Monotone cubic: never overshoots between points — the safe choice for data that must not wiggle.],
  [*SciPy Akima*], [A cubic that is less affected by outliers than a natural spline.],
  [*SciPy spline family*], [UnivariateSpline / B-spline of degree *k* with smoothing *s*.],
  [*Polynomial*], [A least-squares polynomial of a given *degree*.],
  [*Exponential*, *Logarithmic*, *Power*, *Gaussian*, *Sigmoid*], [Simple fitted models, with optional starting parameters.],
)

*X spacing* chooses where the new values are computed: a number of *points* spaced linearly, logarithmically, geometrically or at Chebyshev nodes over the data range (optionally *extended* by a percentage on both sides, or over an explicit *X range*); a fixed integer *step*; the *original data x* values; or a custom list of x values. *Allow extrapolation* permits values outside the data's x range.

#refs("numpy.interp", "scipy.interpolate.CubicSpline", "scipy.interpolate.PchipInterpolator", "scipy.interpolate.Akima1DInterpolator", "scipy.interpolate.make_interp_spline", "scipy.interpolate.UnivariateSpline", "scipy.optimize.curve_fit")
#example("op_interpolation")
#use[Putting two series on the same x grid before comparing or subtracting them; filling missing readings; producing a smooth curve for display.]

=== Transform — rescale or reshape a distribution
Replaces y with a transformed version of itself, point for point (same x, same number of points), on a new axis.

#defs(
  [*Power transform*], [Makes a skewed distribution closer to normal. *Yeo-Johnson* accepts any values; *Box-Cox* often fits better but needs strictly positive values. The fitted λ is reported.],
  [*Quantile transform*], [Maps values through their ranks onto a *uniform* or *normal* distribution. Very strong: any shape becomes the target shape.],
  [*Standard scaler*], [z-scores: subtract the mean, divide by the standard deviation.],
  [*Robust scaler*], [Subtract the median, divide by the IQR — unaffected by outliers. *With centering* and *with scaling* switch the two steps; *middle share* is the part of the values whose width is the scale (50% is the IQR).],
)

#refs("sklearn.preprocessing.PowerTransformer", "sklearn.preprocessing.QuantileTransformer", "sklearn.preprocessing.StandardScaler", "sklearn.preprocessing.RobustScaler")
#example("op_transform")
#use[Preparing data for a method that assumes normality or comparable scales — a test, a control chart, a clustering on several variables.]

=== Geometry — move a series' coordinates <geometry>
Rotates, translates, scales, mirrors or shears a series, or applies any matrix you type. It answers "put this where that is": rotate a scan onto a reference frame, shift a profile, flip it, scale a model onto measured units.

#defs(
  [*Rotate*], [Turns the series counter-clockwise about a centre, by an angle in degrees.],
  [*Translate*], [Adds a fixed amount to every x and y (and z).],
  [*Roto-translation*], [A rotation about the centre followed by a translation: a rigid motion; shape and size never change.],
  [*Scale*], [Multiplies x and y (and z) by their own factors about the centre. Unequal factors change the shape.],
  [*Mirror*], [Reflects across a horizontal, vertical or diagonal line through the centre.],
  [*Shear*], [Leans the series over: so much x added per unit of y, or y per unit of x.],
  [*Matrix*], [Any linear map you type. *2 × 2*: $x' = a_(11) x + a_(12) y$, $y' = a_(21) x + a_(22) y$ — every motion above except a move is one of these. *3 × 2* adds a third row of offsets, $b_1$ and $b_2$, added afterwards. The matrix acts about the centre; for the formula exactly as written, turn off *Centre on the data* and set the centre to 0, 0.],
)

*Centre on the data* (on by default) uses the middle of the series' own extent as the fixed point — "turn this shape" rather than "turn it about the origin". Turn it off to type the centre.

*In 3D.* A series with a z column is moved in space: three rotation angles (about x, then y, then z, each by the right-hand rule), and translation, scale and centre gain a z value. Mirror, Shear and Matrix act in the x–y plane. The preview becomes a 3D view.

The Results pane shows a picture with no axes or labels: the source points in blue, the result in red (at most 200 of each) and, with *Show the deformation grid*, a square mesh around the source before and after (a cube in 3D), which makes a shear or an uneven scale easy to read.

#note[
  Geometry computes nothing and writes no table. The new series carries a SQL query — the source series' own query wrapped in the transform's arithmetic, with a 2D rotation written as `cos(radians(30))` so it stays readable. The moved series therefore *follows its source* (change the source and the transform applies to the new data), costs no extra space, and can be adjusted afterwards in *Table Operations* (see @query-builder).
]

// ======================================================================
== Generate Data

Random data and the design of experiments make a table of their own (see @analysis-chapter); Add noise works on a series.

=== Add noise — noise, outliers or missing values on a series
Adds a known amount of randomness to a series, to test what comes after: a fit, an outlier rule, a filter, a robust method. The originals stay; the noisy copy is drawn beside them. The same *seed* adds the same noise; left at Random it is chosen once and written in the report.

#defs(
  [*Additive*], [$y + s e$, with $e$ from the *shape* you pick (normal, uniform, Laplace, logistic, Student t, exponential, lognormal, gamma), centred on 0 and scaled to a standard deviation of 1, so that the amount means the same for every shape. *Keep the offset* leaves a skewed noise's mean where it is.],
  [*Proportional*], [$y (1 + a e)$: the noise grows with the value; the amount is the fraction $a$ (0.1 is 10%).],
  [*Growing with X*], [Additive noise that is zero at the smallest x and the full amount at the largest, as x to a power: for testing methods that assume the same spread everywhere.],
  [*Outliers*], [A fraction of the points moved by so many standard deviations of the series, up or down at random.],
  [*Random walk*], [The cumulative sum of the noise: a drifting baseline.],
  [*Missing values*], [A fraction of the points emptied, to test how a method treats gaps.],
)

The amount of an additive, growing or walking noise is given as a standard deviation, a fraction of the series' own standard deviation or of its range, or a *signal-to-noise ratio in dB*. The report gives, for each series, the standard deviation of the noise obtained, the ratio obtained and the correlation with the original. Several series get independent noise, or one noise term shared by all of them (they need the same number of points) to test correlated errors. An empty value stays empty.

#use[Checking that a fit recovers known parameters, that an outlier rule finds the outliers you put there, or how much noise a filter or a baseline can take.]
