"""The demos to build: the catalogue the build writes into demo/, one file per entry.

The application does not read this module. Load demo offers whatever .dhub files are in
demo/, each read from its own information (see app/data/demos.py); the information comes
from the entries here, through ``python -m dev.demo.build_demos``.
"""
from __future__ import annotations

from app.data.demos import DemoProject, Reference


#: A bibliographic reference: the citation, and optionally its DOI and a
#: link. The same shape the project's own ``references`` entry holds.
Reference = dict[str, str]


def reference(citation: str, *, doi: str = "", url: str = "") -> Reference:
    """One reference, with only the parts it has."""
    entry = {"citation": citation}
    if doi:
        entry["doi"] = doi
    if url:
        entry["url"] = url
    return entry


#: The data sources the demos draw on (see also app/utils/credits.py).
REF_PENGUINS = reference(
    "Horst A. M., Hill A. P., Gorman K. B. (2020). palmerpenguins: Palmer Archipelago (Antarctica) penguin data.",
    doi="10.5281/zenodo.3960218", url="https://allisonhorst.github.io/palmerpenguins/")
REF_ANSCOMBE = reference("Anscombe F. J. (1973). Graphs in statistical analysis. The American Statistician 27(1), 17-21.",
                         doi="10.1080/00031305.1973.10478966")
REF_CO2 = reference("Keeling C. D. et al.; NOAA Global Monitoring Laboratory. Mauna Loa CO2 monthly mean data.",
                    url="https://gml.noaa.gov/ccgg/trends/")
REF_YOUMATH_STUDY = reference(
    "YouMath. Esercizi sullo studio di funzioni (analisi matematica): the kinds of exercise - domain, limits and "
    "asymptotes, sign, monotonicity, convexity - the formulas here are chosen for the demo, not copied.",
    url="https://www.youmath.it/esercizi/es-analisi-matematica/es-sullo-studio-di-funzioni.html")
REF_SUNSPOTS = reference("WDC-SILSO, Royal Observatory of Belgium, Brussels. Monthly mean total sunspot number.",
                         url="https://www.sidc.be/SILSO/")
REF_GISTEMP = reference("GISTEMP Team (2024). GISS Surface Temperature Analysis (GISTEMP), version 4. NASA GISS.",
                        url="https://data.giss.nasa.gov/gistemp/")
REF_USGS = reference("U.S. Geological Survey. Earthquake Hazards Program, real-time feeds.",
                     url="https://earthquake.usgs.gov/earthquakes/feed/")
REF_NIST = reference("NIST Statistical Reference Datasets (StRD): nonlinear regression and univariate summary statistics.",
                     url="https://www.itl.nist.gov/div898/strd/")
REF_FREIREICH = reference("Freireich E. J. et al. (1963). The effect of 6-mercaptopurine on the duration of steroid-induced "
                          "remissions in acute leukemia. Blood 21(6), 699-716.", doi="10.1182/blood.V21.6.699.699")
REF_COLDITZ = reference("Colditz G. A. et al. (1994). Efficacy of BCG vaccine in the prevention of tuberculosis: "
                        "meta-analysis of the published literature. JAMA 271(9), 698-702.", doi="10.1001/jama.1994.03510330076038")
REF_OXIDE = reference("Pinheiro J. C., Bates D. M. (2000). Mixed-Effects Models in S and S-PLUS. Springer (the Oxide data, "
                      "from R's nlme package).", doi="10.1007/b98882")
REF_LITHOGRAPHY = reference(
    "NIST/SEMATECH e-Handbook of Statistical Methods, lithography process data (LITHOGRA.DAT), from Jack Prins of "
    "Sematech.", url="https://www.itl.nist.gov/div898/handbook/")
REF_NEWCOMB = reference("Newcomb S. (1891). Measures of the velocity of light made under the direction of the Navy "
                        "Department, 1880-1882; Stigler S. M. (1977). Do robust estimators work with real data? "
                        "Annals of Statistics 5(6), 1055-1098.", doi="10.1214/aos/1176343997")
REF_NILE = reference("Cobb G. W. (1978). The problem of the Nile: conditional solution to a changepoint problem. "
                     "Biometrika 65(2), 243-251.", doi="10.1093/biomet/65.2.243")
REF_AIRLINE = reference("Box G. E. P., Jenkins G. M., Reinsel G. C. (1976). Time Series Analysis: Forecasting and "
                        "Control (monthly airline passengers, 1949-1960).")
REF_MICHELSON = reference("Michelson A. A. (1882). Experimental determination of the velocity of light. "
                          "Astronomical Papers 1, 109-145. (NIST StRD dataset Michelso.)")

#: The sections of matplotlib's gallery, one demo each: (section, title, the figure its preview pictures).
MATPLOTLIB_SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("lines_bars_and_markers", "Lines, bars and markers", "bar_stacked"),
    ("images_contours_and_fields", "Images, contours and fields", "plot_streamplot"),
    ("statistics", "Statistics", "violinplot"),
    ("pie_and_polar_charts", "Pie and polar charts", "pie_features"),
    ("text_labels_and_annotations", "Text, labels and annotations", "annotation_demo"),
    ("scales", "Scales", "custom_scale"),
    ("shapes_and_collections", "Shapes and collections", "ellipse_collection"),
    ("specialty_plots", "Specialty plots", "skewt"),
    ("mplot3d", "3D plots", "surface3d"),
)


def matplotlib_demo_name(title: str) -> str:
    return f"Matplotlib - {title}"


DEMO_PROJECTS: tuple[DemoProject, ...] = (
    DemoProject(
        "Real case studies - CO2, sunspots, earthquakes and warming",
        "Four published results, each on the institution's own published "
        "data rather than on anything invented here (downloaded by "
        "dev/demo/fetch_case_study_data.py): the Keeling curve breathing "
        "once a year on top of its rise from 315 to 428 ppm; 277 years of "
        "sunspot counts whose spectrum - computed by the Spectral "
        "operation's own FFT - peaks at 11.1 years, the cycle Schwabe "
        "read off by eye in 1843; a month of earthquakes obeying "
        "Gutenberg-Richter with b = 1.06 above the magnitude the "
        "catalogue is complete at, and visibly departing from it below; "
        "and 146 years of global temperature anomaly.",
        (
            "keeling_curve",
            "sunspot_record",
            "sunspot_spectrum",
            "gutenberg_richter",
            "global_temperature",
        ),
        references=(REF_CO2, REF_SUNSPOTS, REF_USGS, REF_GISTEMP,),
        category="Getting Started",
    ),
    DemoProject(
        "Data operations - fifteen operations, each with its report",
        "Fifteen Data Operations run for real, one per chart, each on a "
        "dataset suited to it - smoothing, spectrum, filtering, baseline, "
        "peaks, roots, calculus, fit, interpolation, statistics, outliers, "
        "clustering, a control chart, a robust regression and a transform - "
        "with the result drawn on the chart and the operation's own report in "
        "the results pane below it, exactly as the operation leaves them.",
        (),
        builder="dev.demo.demo_operations:build_operations_demo",
        category="Getting Started",
    ),
    DemoProject(
        "Quick answers - three questions asked of real data",
        "Start from a question, not a function: are the three penguin species "
        "different in body mass? What has the most impact on it? Has the "
        "global temperature changed since 1880? Each asked through Guided "
        "analysis > Quick answers, with the answer in words in the chart's "
        "notes - open the same question again on your own table.",
        (),
        builder="dev.demo.demo_questions:build_questions_demo",
        preview="Are there differences?",
        references=(REF_PENGUINS, REF_GISTEMP,),
        category="Guided Analysis",
    ),
    DemoProject(
        "Relate - how the penguins' measures move together",
        "Start from a goal: how do the penguins' bill, flipper and body mass relate? "
        "The way Help me choose leads - a scatter plot of two measures, then "
        "Multivariate (every pair's correlation with its p-value), Fit Y by X on "
        "body mass by flipper length, and Principal Components, whose score plot "
        "already separates the species.",
        (),
        builder="dev.demo.demo_goals:build_relate_demo",
        preview="Multivariate",
        references=(REF_PENGUINS,),
        category="Guided Analysis",
    ),
    DemoProject(
        "Classify - telling the penguin species apart",
        "Start from a goal: which species is a penguin, from its measures? A box plot "
        "of bill depth by species, then Discriminant (the canonical plot and the "
        "rows misclassified), Partition (the rules of a tree), Neural (a network, with the "
        "profile of each measure) and Fit Y by X on species by island.",
        (),
        builder="dev.demo.demo_goals:build_classify_demo",
        preview="Discriminant",
        references=(REF_PENGUINS,),
        category="Guided Analysis",
    ),
    DemoProject(
        "Describe and compare - salaries across departments",
        "Start from a goal: what do the salaries look like, and do the departments "
        "pay differently? A histogram, Distribution, Are there differences? and "
        "What has the most impact? - each answer in the chart's notes.",
        (),
        builder="dev.demo.demo_goals:build_describe_compare_demo",
        preview="Are there differences?",
        category="Guided Analysis",
    ),
    DemoProject(
        "Predict - which card transactions are fraud",
        "Start from a goal: which transactions are fraud, and from what? A box plot of the "
        "distance from home by fraud, then What has the most impact? on fraud, Partition (a "
        "tree's rules for the suspicious ones) and a logistic Fit Model on the three strongest factors. "
        "Then a measure to predict: the penguins' body mass with a Neural network.",
        (),
        builder="dev.demo.demo_goals:build_predict_demo",
        preview="Partition",
        category="Guided Analysis",
    ),
    DemoProject(
        "Signal - the Keeling curve's season, and the sunspots' cycle",
        "Start from a goal: what pattern is in a measure over time? The Mauna Loa CO2 record "
        "with Time Series - its trend and yearly season, the ADF and KPSS tests, and a "
        "five-year forecast by the ARIMA the AIC chooses - and the monthly sunspots, whose "
        "autocorrelation shows the eleven-year cycle.",
        (),
        builder="dev.demo.demo_goals:build_signal_demo",
        preview="Time Series",
        references=(REF_CO2, REF_SUNSPOTS),
        category="Guided Analysis",
    ),
    DemoProject(
        "Anomalies - the card transactions that stand apart",
        "Start from a goal: which rows do not belong? The transactions' amounts and their "
        "distribution, Explore Outliers on the amount against the distance from home - "
        "several methods, the outliers marked - and whether that distance tells the frauds "
        "(Fit Y by X).",
        (),
        builder="dev.demo.demo_goals:build_anomalies_demo",
        preview="Explore Outliers",
        category="Guided Analysis",
    ),
    DemoProject(
        "Process - four gauges measuring the same standard",
        "Start from a goal: is the process stable and within its specification? The four "
        "machines' readings of one 25 mm standard, a Control Chart of machine A and of machine "
        "D with the capability against 24.98-25.02 mm - A is capable (Cpk 1.8), D is not "
        "(Cpk 0.5, 13% of its readings out of specification) - and Are there differences? "
        "between the machines.",
        (),
        builder="dev.demo.demo_goals:build_process_demo",
        preview="machine D",
        category="Guided Analysis",
    ),
    DemoProject(
        "Groups - the penguins found again without their species",
        "Start from a goal: are there groups among the rows? Cluster Analysis on the penguins' "
        "four measures alone: the silhouette picks two clusters - the Gentoo, and the Adelie "
        "with the Chinstrap, whose measures overlap. Principal Components coloured by species, "
        "with the biplot, shows why; Factor Analysis finds a size factor and a bill-depth one.",
        (),
        builder="dev.demo.demo_goals:build_groups_demo",
        preview="Clustering",
        references=(REF_PENGUINS,),
        category="Guided Analysis",
    ),
    DemoProject(
        "Series styles - restyle a series and watch the chart change",
        "Seven charts for trying the live style preview: open a figure, select a series and "
        "change its colour, line style, marker or size (a stem plot: its line, marker and "
        "baseline format strings) - the chart follows as you edit, with no redraw. Scatter, "
        "time series, ECDF, stairs, stem, 3D line and 3D scatter.",
        ("penguin_scatter", "stock_timeseries", "machine_ecdf", "server_events_stairs",
         "signal_spectrum_stem", "helix_3d_line", "parametric_scatter3d"),
        preview="Signal spectrum as discrete tones",
        references=(REF_PENGUINS,),
        category="Graph",
    ),
    DemoProject(
        "Time, trees and circles - spectrogram, dendrogram, radar and wind rose",
        "Four charts for questions a plain x-y cannot answer: when a frequency appears "
        "(Spectrogram of a sweeping tone and a steady hum), how rows join into groups "
        "(Dendrogram of penguins, Ward), how profiles compare (Radar chart of the species' means), "
        "and where a direction comes from (Wind rose, split by speed). Signal and wind readings "
        "are synthetic with a fixed seed.",
        ("chirp_spectrogram", "penguin_dendrogram", "penguin_radar", "wind_rose"),
        preview="Wind rose",
        references=(REF_PENGUINS,),
        category="Graph",
    ),
    DemoProject(
        "Steps and flows - a waterfall and a Sankey diagram",
        "Two charts for quantities that move: a Waterfall of an operating profit from last year to "
        "this, one cause at a time with a subtotal, and a Sankey diagram of a power plant's fuel "
        "energy through the boiler and steam to electricity, heat and losses. Invented, balanced figures.",
        ("profit_waterfall", "energy_sankey"),
        preview="Sankey",
        category="Graph",
    ),
    DemoProject(
        "Matrices and scales - an image plot and a secondary axis",
        "A table that already is a grid, drawn as an Image Plot (the penguins' correlation matrix, "
        "values in the cells, with a colorbar - or point it at an image file), and a daily temperature "
        "with a second axis on the right that is the first in degrees Fahrenheit: Axis properties > "
        "Also in, with conversions for temperature, length, mass, time, angle and photon wavelength "
        "to energy.",
        ("penguin_correlation_image", "temperature_secondary_axis"),
        preview="Image plot",
        references=(REF_PENGUINS,),
        category="Graph",
    ),
    DemoProject(
        "Figures for papers - a mosaic, panel letters and stacked panels",
        "Two multi-axis figures laid out the way a paper does: a mosaic (an axis spanning cells, as dragged "
        "on the map of Figure properties > Layout) with panel letters (a), (b), (c) on "
        "each panel, and three price series stacked on one shared time axis with letters A, B, C "
        "inside the corners. Panel letters and the layouts are in Figure properties.",
        ("paper_mosaic", "paper_stacked"),
        preview="A paper figure",
        references=(REF_PENGUINS,),
        category="Graph",
    ),
    DemoProject(
        "Penguins - species compared across four chart types",
        "The Palmer penguins: the same three species read as a scatter plot, "
        "a histogram, a violin plot and a box plot.",
        ("penguin_scatter", "penguin_hist", "penguin_violin", "penguin_box"),
        references=(REF_PENGUINS,),
    ),
    DemoProject(
        "Figure layouts - shared scale, main+secondary, overlapping axes",
        "Three real datasets, each arranged with a different multi-axis "
        "layout preset: three price series sharing one main chart, three "
        "histograms panning and zooming together, and force paired with "
        "potential energy on a second y-axis.",
        ("stock_main_secondary", "penguin_shared_grid", "dlvo_overlapping"),
    ),
    DemoProject(
        "Classic demos - Anscombe, Lissajous, and a signal spectrum",
        "Three teaching examples from mathematics, physics and signal "
        "processing: Anscombe's quartet on a shared-scale grid (the "
        "matplotlib gallery's own multi-axis example), four Lissajous "
        "figures at different frequency ratios, and a noisy signal beside "
        "the frequency spectrum that recovers its three true tones, also "
        "read as a stem plot of discrete lines - the same signal the "
        "Filtering operation's IIR/FIR/Hilbert models can run on directly "
        "(its 5, 20 and 50 Hz tones are exact targets for a lowpass, a "
        "bandpass, or an envelope) and Spectral Analysis's own subject.",
        (
            "anscombe_quartet", "lissajous_grid", "signal_time_and_frequency",
            "signal_spectrum_stem",
        ),
        references=(REF_ANSCOMBE,),
    ),
    DemoProject(
        "Animated charts - a column and a function's parameter played",
        "Figures that move: CO2 at Mauna Loa one year at a time, the seasonal cycle climbing; the global "
        "temperature record as it grew, decade by decade; made-up countries, income against life expectancy "
        "over thirty years; a damped oscillation with its decay varied and a Gaussian with its width varied. "
        "Open a figure and press Play on Chart properties > Animation - Save as GIF is there too.",
        (),
        builder="dev.demo.demo_animation:build_animation_demo",
        preview="CO2",
        references=(REF_CO2, REF_GISTEMP),
        category="Graph",
    ),
    DemoProject(
        "Animated charts 2 - waves, heat and orbits, in 2D and 3D",
        "More figures that move, all made up on the spot. In two dimensions: a travelling wave fading as it "
        "goes, heat spreading along a rod, a Lissajous curve drawn as it goes, two tones beating with the "
        "second one's frequency varied. In three: a helix growing along its axis, thirty particles drifting in "
        "a box and a ripple spreading over a surface. Open a figure and press Play on Chart properties > "
        "Animation - Save as GIF is there too.",
        (),
        builder="dev.demo.demo_animation_more:build_more_animation_demo",
        preview="Ripple",
        category="Graph",
    ),
    DemoProject(
        "Complex numbers - domain colouring, paths and Riemann surfaces",
        "Complex functions seen three ways, from the Complex numbers pack: domain colouring of a rational "
        "function's zeros and poles, of an essential singularity and of values read from re and im "
        "columns; paths and their images - the argument principle and a conformal map; and the Riemann "
        "surfaces of the square root, the logarithm and z^(2/3). Exact by construction.",
        ("complex_zeros_poles", "complex_essential", "complex_cubic_data", "complex_argument_principle",
         "complex_conformal_exp", "complex_sqrt_surface", "complex_log_surface", "complex_cube_root_surface"),
        preview="Zeros and poles",
    ),
    DemoProject(
        "Random data - numbers drawn, checked and drawn, and noise added to a signal",
        "Random numbers from numpy.random, with seeds so every number can be drawn again: 2,000 normal numbers with "
        "their histogram, fitted curve, Q-Q plot and ECDF; a normal and an exponential correlated at 0.7; a grid of "
        "sin(x) cos(y) with normal noise as a surface; and 100 repetitions of the checks, whose p-values are flat "
        "when the numbers are as drawn. The report of each says how many tests were run, how many rejected, and "
        "whether anything argues against the numbers being as asked. Last, Add noise: a clean sine with a trend, "
        "noise added to a signal-to-noise ratio of 15 dB and drawn beside the original.",
        (),
        builder="dev.demo.demo_random:build_random_demo",
        preview="Random X",
        category="Statistics",
    ),
    DemoProject(
        "Transactions - histogram and a saved query",
        "Fraud against legitimate transactions by amount, and a saved query "
        "averaging amount by channel.",
        ("transactions_hist", "transactions_query"),
        category="Statistics",
    ),
    DemoProject(
        "NIST reference datasets - certified answers for Fit and Statistics",
        "Ten of the NIST Statistical Reference Datasets, the yardstick "
        "statistics packages are measured against: five nonlinear "
        "regressions ready for Fit (their models are in its NIST category), "
        "a line, a parabola and Filip's tenth-degree polynomial, Michelson's "
        "speed of light for the summary statistics and five instruments for "
        "a one-way ANOVA - each with its certified values under the chart.",
        (),
        builder="dev.demo.nist_demo:build_nist_demo",
        preview="NIST Gauss3",
        references=(REF_NIST,),
        category="Statistics",
    ),
    DemoProject(
        "Diagnostic plots - Q-Q, survival, forest, mosaic and more",
        "The seven diagnostic charts on the data they were made for: a "
        "pair plot, an interaction plot, a mosaic and a normal Q-Q plot of "
        "the Palmer penguins, a P-P plot of Michelson's speed of light, "
        "Kaplan-Meier curves of the 6-MP leukaemia trial and a forest plot "
        "of the thirteen BCG vaccine trials - each with what to look for and "
        "the Statistics model that tests it.",
        (),
        builder="dev.demo.diagnostics_demo:build_diagnostics_demo",
        references=(REF_PENGUINS, REF_FREIREICH, REF_COLDITZ, REF_MICHELSON,),
        category="Statistics",
    ),
    DemoProject(
        "DLVO force curve - ready for Fit and Calculus",
        "A real colloidal force-distance curve, repulsive at short range and "
        "attractive beyond it, with a measurable crossover - the Roots "
        "operation's own question, answered exactly where the curve changes "
        "sign - and its curvature is also a fair test for Regression's "
        "Random Forest/Gradient Boosting models and for GP Regression's "
        "uncertainty band.",
        ("dlvo_force",),
        category="Scientific Packs",
    ),
    DemoProject(
        "Sparse calibration curve - ready for Interpolation",
        "A logistic response curve sampled at only nine irregular points - "
        "exact by construction, so Interpolation's generated curve can be "
        "checked against the true shape rather than against noise.",
        ("sparse_calibration_scatter",),
        category="Curves and Functions",
    ),
    DemoProject(
        "3D Data Operations - Fit, Peaks, Roots and Calculus on a surface",
        "A Gaussian bump and a saddle, run through the four Data "
        "Operations that now understand a series with a z role: a "
        "Gaussian2D surface fitted to 500 scattered points, the bump's one "
        "peak found on its exact grid, a saddle's z=0 level curve traced "
        "as its two true diagonals, and the bump's gradient magnitude "
        "with the volume under it reported alongside.",
        ("ops3d_showcase",),
        category="Curves and Functions",
    ),
    DemoProject(
        "SymPy functions - stored formulas differentiated, integrated and fitted",
        "Formulas kept with the project (Tables panel, marked F) and drawn as live series: a damped "
        "oscillation and its exact derivative, logistic growth and its exact integral - Calculus works on "
        "the formula, not the points, and keeps each result as a function of its own - the stored Logistic "
        "fitted to noisy measurements by Fit Curve, a family of Gaussians from one formula, and a saddle "
        "as a function of x and y.",
        (),
        builder="dev.demo.demo_functions:build_functions_demo",
        preview="Damped",
        category="Curves and Functions",
    ),
    DemoProject(
        "Study of functions - exam themes, real, two variables and complex",
        "Three classical exam exercises, each with its answer in a table of the project (computed with SymPy) "
        "and drawn. A real function, f(x) = x e^(1/x): domain, limits, the oblique and the vertical asymptote, "
        "the minimum at x = 1, and f, f' and f'' one under the other for sign, monotonicity and convexity. "
        "A function of two variables, f(x, y) = x³ + y³ − 3xy: critical points and their Hessian, as level "
        "curves and as a surface. A complex function, f(z) = (z² − 1)/(z² + 1): zeros, poles, residues and the "
        "argument principle, by domain colouring and by circles and their images (Complex numbers pack). The real "
        "function is of the kind found in the study-of-functions sheets of YouMath (youmath.it, "
        "https://www.youmath.it/esercizi/es-analisi-matematica/es-sullo-studio-di-funzioni.html); the formulas are "
        "chosen for the demo, not copied from the site.",
        (),
        builder="dev.demo.demo_function_study:build_function_study_demo",
        preview="f(x) = x e^(1/x) - graph and asymptotes",
        references=(REF_YOUMATH_STUDY,),
        category="Curves and Functions",
    ),
    DemoProject(
        "Study of functions - more exam exercises, rational, logarithm and absolute value",
        "Three more exercises of the kind found in the study-of-functions sheets of YouMath (youmath.it, "
        "https://www.youmath.it/esercizi/es-analisi-matematica/es-sullo-studio-di-funzioni.html), each with its "
        "answer in a table of the project and the graph with its asymptotes and special points above the graph "
        "of f': a rational function (x² + 1)/(x − 1) with a vertical and an oblique asymptote, a maximum and a "
        "minimum; a logarithm ln(x² − 4x + 3) on two separate intervals, concave everywhere; and an absolute "
        "value |x| e^(−x), with its angular point at 0, a maximum, an inflection and a horizontal asymptote. "
        "The formulas are chosen for the demo, not copied from the site.",
        (),
        builder="dev.demo.demo_function_study:build_function_study_more_demo",
        preview="(x² + 1)/(x − 1)",
        references=(REF_YOUMATH_STUDY,),
        category="Curves and Functions",
    ),
    DemoProject(
        "Time series - real data, the Nile and the airline passengers",
        "Two classic real series, their dates stored as text: the annual flow of the Nile 1871-1970, with "
        "the drop of about 1898 a time series model has to absorb, and the monthly airline passengers "
        "1949-1960, a trend with a growing season. Time Series gives each its forecast by the ARIMA the AIC "
        "chooses, its autocorrelations and the residual randomness tests (runs, turning points, Durbin-Watson, "
        "Ljung-Box).",
        (),
        builder="dev.demo.demo_goals:build_timeseries_real_demo",
        preview="Time Series",
        references=(REF_NILE, REF_AIRLINE),
        category="Signal and Time Series",
    ),
    DemoProject(
        "Stock prices - three tickers, ready for Smoothing",
        "Three years of daily closing prices for three stocks, noisy enough "
        "that a moving average earns its keep - the three series also share "
        "a date axis, which is what Decomposition needs to run PCA/ICA "
        "across them together.",
        ("stock_timeseries",),
        category="Signal and Time Series",
    ),
    DemoProject(
        "Employee compensation - ready for the Outlier operation",
        "Salaries across five departments, with one real outlier the box "
        "plot already shows and the operation can confirm - a right-skewed "
        "distribution Transform's Power/Quantile models can reshape, too - "
        "plus a pie chart of the same five departments' headcount.",
        ("employee_box", "employee_dept_pie"),
        category="Statistics",
    ),
    DemoProject(
        "Driver behaviour - ready for the Cluster operation",
        "Four thousand drivers by distance and speeding: the classic "
        "two-feature clustering dataset, and shape-aware enough a "
        "population for Outliers' Isolation Forest/Local Outlier Factor "
        "models to earn their keep over a plain Z-score.",
        ("driver_scatter",),
        category="Statistics",
    ),
    DemoProject(
        "Process - real data, oxide wafers and Newcomb's light measurements",
        "Real measurements for statistical process control: the oxide thickness of 24 semiconductor wafers "
        "with three sites each, on an X-bar and R chart (a wafer is a subgroup) and as a one-way comparison "
        "by lot; and Newcomb's 66 measurements of the speed of light, in the order made, on an individuals "
        "chart - which flags his two famous low readings - and through the randomness tests of their order.",
        (),
        builder="dev.demo.demo_goals:build_spc_real_demo",
        preview="X-bar and R",
        references=(REF_OXIDE, REF_NEWCOMB),
        category="Quality and Process",
    ),
    DemoProject(
        "Lithography - line width of 30 cassettes, between and within",
        "A real case from semiconductor manufacturing, NIST's lithography data: a line width measured at five "
        "sites on three wafers from each of 30 cassettes. An X-bar and R chart with a wafer as the subgroup "
        "signals all over, because cassettes differ for reasons of their own; I-MR-R/S charts the cassette means "
        "against their own moving range, the spread inside a cassette apart, and splits sigma into between and "
        "within. Each figure carries its report in its notes.",
        (),
        builder="dev.demo.demo_lithography:build_lithography_demo",
        preview="I-MR-R/S",
        references=(REF_LITHOGRAPHY,),
        category="Quality and Process",
    ),
    DemoProject(
        "Quality - a gauge study, a skewed process and a vortex",
        "A measuring system and a process judged the way a quality engineer would, on simulated data with the "
        "variation built in known: Gage R&R of a diameter gauge (10 parts, 3 operators, 3 repeats) on its "
        "Multi-Vari chart; a lognormal surface roughness - not normal, so the individuals chart, whose limits "
        "assume a normal, flags a high reading; its distribution fitted by AIC and its capability by the "
        "percentile method against USL 3.2 um; and a vortex's divergence and curl from Vector Field.",
        (),
        builder="dev.demo.demo_quality:build_quality_demo",
        preview="Gage R&R",
        category="Quality and Process",
    ),
    DemoProject(
        "SPC troubleshooting - drift, season, events, failed pieces and particles",
        "Control charts that go wrong, each for a known reason, on simulated data: four ovens measured every hour "
        "(one steady, one drifting, one with a daily cycle, one whose level jumps with a new resin lot) studied by "
        "Advanced SPC with their events table; the share of pieces failing inspection (p chart); particles on wafers "
        "(c chart and particle map), which grow until the chamber is cleaned.",
        (),
        builder="dev.demo.demo_spc_troubleshooting:build_spc_troubleshooting_demo",
        preview="and events",
        category="Quality and Process",
    ),
    DemoProject(
        "Advanced SPC - control limits of three filling machines",
        "One fill weight measured hourly on three filling heads, on simulated data with the variation built in "
        "known: machine C fills 3 g high, and machine B has one reading taken while its nozzle was blocked. "
        "Advanced SPC has left that point out with its cause and kept each machine's limits, and the pooled and "
        "overall ones, in the SPC limits table: open it from Analysis to do it again. Troubleshooting adds the mean by weekday and hour as a heatmap; "
        "a second table, the next day's readings of one head drifting up, is judged by a Control Chart against those saved limits.",
        (),
        builder="dev.demo.demo_quality:build_spc_demo",
        preview="by machine",
        category="Quality and Process",
    ),
    DemoProject(
        "Quality and spectroscopy - three quality-control operations",
        "Textbook defective-unit counts for the Control Chart operation's "
        "attribute charts (p/np/c/u), a synthetic spectrum with a "
        "drifting, wandering background for Baseline Correction (AsLS or "
        "rubber band) and, once corrected, for the Peaks operation's "
        "prominence filter to find its two peaks - both figures already "
        "carry an annotation and a reference line with an explicit colour, "
        "so opening Overlay properties shows its colour/line/font/size "
        "editors populated rather than empty - and seven rejected-board "
        "causes as a Pareto chart, the tool this kind of table exists for.",
        ("attribute_counts", "baseline_spectrum", "defect_causes_pareto"),
        category="Quality and Process",
    ),
    DemoProject(
        "Machine comparison - four gauges measuring the same standard",
        "Thirty repeated readings of a 25.000 mm gauge block from four "
        "coordinate measuring machines: a box plot (which machine reads "
        "high, which is noisier), the same distributions again as an ECDF, "
        "a run-order scatter (whether either drifts over the session), a "
        "summary table, and each machine's own scheduled maintenance as a "
        "Gantt-style broken bar, horizontal and vertical - a shape-aware "
        "population for the Outlier operation, and aligned closely enough "
        "by run number for Statistics's paired t-test to confirm Machine "
        "C's bias against Machine A.",
        (
            "machine_box", "machine_ecdf", "machine_scatter", "machine_table",
            "machine_downtime_hbar", "machine_downtime_vbar",
        ),
        category="Quality and Process",
    ),
    DemoProject(
        "Wafer maps - thickness, sheet resistance, particles and die bins",
        "Four semiconductor wafers run through Wafer Map: a 300 mm wafer's film thickness at 49 sites - its "
        "contour, die means, die bins against the limits and the yield; a 150 mm wafer with its flat, its sheet "
        "resistance read with the flat on the right and rotated into place; a 200 mm wafer's particle scan - a "
        "scratch, a cluster, loose particles - counted per die with the defect density and Poisson yield; and a "
        "100 mm wafer's line width, a site on each die, its hot spot binned high.",
        (),
        builder="dev.demo.demo_wafer:build_wafer_demo",
        preview="Film thickness",
        category="Scientific Packs",
    ),
    DemoProject(
        "Wafer test - part average testing of a tester's lot",
        "An invented STDF lot of three wafers, imported with the STDF reader and screened with Part Average "
        "Testing: passing dies far from their wafer's population, though inside the specification, are rejected, "
        "as is a passing die surrounded by failing ones; the yield before and after, the limits and a map of "
        "each wafer.",
        (),
        builder="dev.demo.demo_wafer:build_pat_demo",
        preview="Part Average Testing",
        category="Scientific Packs",
    ),
    DemoProject(
        "Wafer test - bin maps and yield of a lot",
        "An invented lot's test results by die column and row, run through Wafer Map with the tester's bins. Six "
        "wafers - a failing edge ring, a scratch, a cluster and three with only loose fails - each with its map, "
        "the yield wafer by wafer, one Pareto of the failing bins and the wafers stacked, where four dies failing "
        "on every one stand out; then a wafer tested twice where it failed, "
        "with two good grades, the last result of each die counting.",
        (),
        builder="dev.demo.demo_wafer:build_wafer_test_demo",
        preview="Wafer W01",
        category="Scientific Packs",
    ),
    DemoProject(
        "Designed experiment - a Box-Behnken design analysed with Fit Model",
        "A reaction studied with a Box-Behnken design - temperature, time and "
        "catalyst - kept with its table, so Analysis > Fit Model opens on it "
        "with the responses cast and the response-surface model built. Yield "
        "and purity are fitted by Standard Least Squares, the pass/fail grade "
        "by Nominal Logistic; each figure carries its report in its notes.",
        (),
        builder="dev.demo.demo_fit_model:build_fit_model_demo",
        preview="Yield",
        category="Statistics",
    ),
    *(DemoProject(
        matplotlib_demo_name(title),
        f"{title}: the examples of this section of matplotlib's gallery as ChartLibre draws them, a chart for each "
        "one that can be made today, all on made-up data. Open one and read its chart type and properties to see "
        "how it is done.",
        (),
        builder=f"dev.demo.demo_gallery:build_{section}",
        preview=preview,
        category="Matplotlib Examples",
    ) for section, title, preview in MATPLOTLIB_SECTIONS),
    DemoProject(
        "Matplotlib - Style sheets",
        "One chart in every style ChartLibre ships: the Palmer penguins' bill length against bill depth, drawn in "
        "ChartLibre's own style, in each of the style files under mplstyles/ (the applications' looks, the journals' "
        "and the others' styles) and in eight of matplotlib's built-in style sheets. Each figure keeps its style in "
        "its own options, so the only difference between them is the style.",
        (),
        builder="dev.demo.demo_style_sheets:build_style_sheets_demo",
        preview="ggplot",
        references=(REF_PENGUINS,),
        category="Matplotlib Examples",
    ),
)


