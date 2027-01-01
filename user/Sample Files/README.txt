Files to try File > Import from file.

This folder     CSV and Excel tables the demo projects are built from.
By analysis (the data of the demo projects, as CSV):
semiconductors/           Wafer Map, Part Average Testing; "wafer test/" has STDF and KLARF (see its README)
                          lithography_line_width: Control Chart, I-MR-R/S; measured, see SOURCES.txt
materials/                Tensile, impedance, nanoindentation, BET, Hall, Tauc, XRD, Kissinger: published measurements, see SOURCES.txt
quality/                  Control charts, SPC study, gauge study, Pareto
design of experiments/    Fit Model on a Box-Behnken design
medicine/                 Survival and forest plots
signal/                   Baseline, peaks, spectral analysis
time series/              Time series analysis and forecast
multivariate/             PCA, factors, clustering, discriminant
vector fields/            Vector field, divergence and curl
meteorology/              Wind rose
calibration and fitting/  Interpolation, Fit, Calculus

New analyses (invented data with a known answer), in the folders above:
  multivariate/classify_three_shapes      Discriminant: SVM, k-NN, naive Bayes
  multivariate/table_with_gaps            Fill missing values
  medicine/two_raters_kappa               Statistics, contingency: kappa
  medicine/two_methods_equivalence        Statistics: equivalence (margin 1); "passed" for a proportion
  medicine/counts_with_extra_zeros        Fit Model: negative binomial, zero-inflated
  medicine/repeated_visits                Fit Model: repeated measures, MANOVA, GEE (Subject or group: subject)
  medicine/meta_analysis_trials           Statistics: meta-analysis
  medicine/mediation_training             Statistics: mediation
  calibration and fitting/line_with_outliers   Regression: M-estimator, quantile
  time series/cointegrated_prices         Time Series: VECM (X = supply_price)
  time series/two_seasons_hourly_load     Time Series: season 24, second season 168

formats/        One small invented file for each other format: python -m dev.demo.make_sample_files
                parts.sqlite is read by importing from a database.
downloaded/     Files from other projects, each with its repository's licence: see SOURCES.txt.
