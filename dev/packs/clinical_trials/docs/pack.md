# Clinical trials

For the planning, the analysis and the figures of a trial: the baseline table, the randomisation list, time to event, the sample size, the
means over visits and the CONSORT diagram; then safety, patient-level figures and interim looks.

**This pack is not validated software for a regulatory submission.** Check the results before relying on them.

## Analyses (category "Clinical trials")

- **Baseline characteristics**: by arm, mean (SD) or median [quartiles, as JMP's], counts and percentages,
  missing values, standardised differences.
- **Randomisation list**: simple or permuted blocks, stratified, unequal allocation. The same seed and settings
  give the same list.
- **Time to event**: status 0 censored, 1 the event, 2 or more competing events. Median with limits, survival at
  chosen times, restricted mean survival time and its difference, cumulative incidence.
- **Trial sample size**: non-inferiority and equivalence (means, proportions), survival (Schoenfeld), dropout,
  unequal allocation. Normal approximations. Superiority is in Sample size and power.
- **Subgroup analysis**: two arms; hazard ratio (Cox, Efron), odds ratio or difference of means, in all
  subjects and in each level of each subgroup variable, with the p-value of the treatment x subgroup interaction
  (likelihood-ratio test; F test for means). Drawn as a forest plot. A competing event counts as censored in
  the hazard ratio.
- **Adverse events**: subjects and percentages by arm, by system organ class and preferred term, a subject counted
  once; risk difference (treatment minus control, percentage points) with Newcombe's or Agresti-Caffo's interval,
  Fisher's p, adjusted by Holm or Benjamini-Hochberg. The table has one row an event and a row with an empty term
  for each subject without events, or you give the subjects of each arm. Dot plot and forest plot.
- **Interim looks**: boundaries for stopping early for efficacy: O'Brien-Fleming, Pocock, and Lan-DeMets spending
  functions of both types. One- or two-sided, 1 to 20 looks, equally spaced or at the information fractions given.
  For each look the z, the nominal p, the alpha spent and the power reached; the largest and the expected size
  against the trial without looks. Type the z observed so far to see whether the boundary is crossed. A two-sided
  test spends half of alpha on each side. O'Brien-Fleming and Pocock need the looks as planned: if they move, use a
  spending function, chosen before the trial starts. No futility boundary, and no estimate adjusted for the early stop.

## Charts

- **Means over Visits**: roles x (visit), y, group (arm). The number of values is written under the axis.
- **CONSORT Diagram**: one row a box, or a reason for leaving after it: stage, count, arm (empty before the
  allocation), reason (empty on the box's row). What does not add up is written in red.
- **Adverse Event Dot Plot**: roles label (term), value (%), group (arm).
- **eDISH**: roles ALT and total bilirubin as multiples of the upper limit of normal, and optionally group, subject
  (the rows are reduced to each subject's peaks) and ALP. Lines at 3 x and 2 x ULN; with ALP at 2 x ULN or more
  (a convention: the FDA's guidance gives no number) a point is not counted as a possible Hy's law case. A point in
  that quadrant is a case to review, not a finding.
- **Swimmer Plot**: roles subject and end; optionally start, group (colour), event (the row is then a marker at
  end) and ongoing (an arrow). A subject may have several bars, one a stretch of treatment.
- **Spider Plot**: roles subject, time, change (% from baseline), group. The line is broken at an empty value and
  at a visit the subject missed: a time that at least half of the subjects followed then have.
- **Tumour Response**: the same roles; one bar a subject at the lowest change after time 0, sorted. Without time
  every row counts, so leave the baseline out. The lines at +20% and -30% are RECIST 1.1's limits, but its
  progression is counted from the smallest size reached, not from baseline: the charts do not classify responses.

The pack is off at first: switch it on in Settings > Packages; it applies at the next start.

The demo project is a synthetic trial: no patient in it is real.
