# Semiconductor SPC and wafer test, from the file to the report

This guide takes two files through [ChartLibre](https://github.com/ArtafasioPippoz/ChartLibre), a free and open-source desktop app for Windows and Mac, and ends with a PDF report:

- a **line width** measured on 30 cassettes of wafers: why an X-bar and R chart raises the alarm everywhere, and what an I-MR-R/S chart says instead;
- an **STDF** file from a wafer tester: Part Average Testing, with the yield and the wafer maps.

No coding and no account. Your files stay on your computer.

## Before you start

1. You need **ChartLibre 0.8.2 or later**. Download it for [Windows](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) or [Mac](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg). The app is not signed yet: see the [installation notes](https://github.com/ArtafasioPippoz/ChartLibre#installation).
2. If it asks which extension packs to switch on, tick **Quality and process** and **Semiconductor analysis**.
3. Download the two files: [lithography_line_width.csv](data/lithography_line_width.csv) and [lot_A17.stdf](data/lot_A17.stdf).

The line width data are **real**: NIST's lithography study ([e-Handbook of Statistical Methods](https://www.itl.nist.gov/div898/handbook/), data file LITHOGRA.DAT, from Jack Prins of Sematech). The STDF file is **invented**, to show the steps.

## Part 1: line width

### 1. Import the data

Drag `lithography_line_width.csv` onto the ChartLibre window and press **OK**. The table has 450 rows: 30 cassettes, 3 wafers from each, 5 sites on each wafer. The width is in micrometres.

### 2. The chart everyone tries first: X-bar and R

In the left bar click **Analysis**, then under **Quality and Process** click **Control Chart**.

On the **Data** tab:

- **Data from:** Table with roles
- **Table:** lithography_line_width
- **X:** wafer_number
- **Y:** tick `line_width_um`

<img src="images/spc-data.png" alt="The Data tab: table with roles, X is wafer_number, Y is line_width_um" width="420">

On the **Parameters** tab choose **Chart:** X-bar and R and type **Subgroup size** 5 (the five sites of a wafer). Press **OK**.

![The 450 measurements and the X-bar chart of the 90 wafer means, with many red points](images/spc-xbar.png)

**32 of the 90 wafers signal.** The limits are 1.93 to 3.14 um around 2.53.

Before chasing 32 causes, look at where the limits come from. They are built on the spread **inside a wafer**: the average range of five sites is 1.050 um, so the limits are 2.532 ± 0.577 × 1.050. That asks every wafer mean to differ from the others only as much as sites on one wafer do. But each cassette is processed on its own, and cassettes differ for reasons of their own.

### 3. The chart for this case: I-MR-R/S

Run **Control Chart** again. On the **Data** tab pick the same table and `line_width_um`, with **X:** cassette. On the **Parameters** tab choose **Chart:** I-MR-R/S (between/within) and **Subgroup size** 15 (a whole cassette). Press **OK**.

<img src="images/spc-parameters.png" alt="The Parameters tab: chart I-MR-R/S, subgroup size 15" width="420">

![Three charts: cassette means, their moving range and the spread inside each cassette](images/spc-imr.png)

| Panel | Question it answers |
| --- | --- |
| Subgroup means | Is a cassette's average unusual, given how cassette averages usually move? |
| Moving range of the means | Did the average jump from one cassette to the next? |
| Spread inside each subgroup | Is one cassette more scattered inside than the others? |

**One signal: cassette 27**, with a mean of 4.15 um against an upper limit of 3.92. The other two charts are quiet. That is one cassette to investigate instead of 32 wafers.

The report under the chart splits the variation:

| | um |
| --- | --- |
| Sigma within a cassette | 0.465 |
| Sigma between cassettes | 0.448 |
| Sigma between/within | 0.645 |

About as much variation comes from cassette to cassette as from inside one, which is why the first chart failed.

These are the control chart's estimates (the between part comes from the moving range of the means). NIST's study splits the same data with an analysis of variance, into cassette, wafer and site, so its numbers are not the same as these.

A stable process is not yet a good one. Capability needs specification limits, and this data set comes with none.

## Part 2: a tester's STDF file

### 4. Import the dies and the tests

Drag `lot_A17.stdf` onto the window. Set **Dataset** to **Dies** and press **OK**: you get the table `lot_A17`, one row for each tested part.

Drag the same file in again. Set **Dataset** to **Tests**, change the **Name** to `lot_A17_tests` and press **OK**: this is the list of tests with their limits.

### 5. Part Average Testing

Select the table `lot_A17`, click **Analysis** and under **Quality and Process** click **Part Average Testing**. The columns are already in their roles. On the **PAT** tab type `lot_A17_tests` as **Specification table** and press **OK**.

<img src="images/spc-pat-parameters.png" alt="The PAT tab: dynamic limits, k 6, specification table lot_A17_tests" width="420">

![Maps of the three wafers with the rejected dies in orange and purple](images/spc-pat.png)

Dies that passed the tester but are far from the rest of their wafer are rejected (AEC-Q001 robust limits), and so is a good die surrounded by bad ones (GDBN).

| Dies | Tester fail | PAT reject | GDBN reject | Yield before | Yield after |
| --- | --- | --- | --- | --- | --- |
| 1863 | 35 | 18 | 1 | 98.12% | 97.10% |

## Part 3: the report

### 6. Export the PDF

Choose **File → Export…**, set **Format** to PDF and press **Export…**. The report holds every chart with its numbers and, if you leave them ticked, the list of tables and the history of what you did.

## What is not checked yet

- The STDF reader has been tried on files from one tester only, and it does not read MPR records.
- The Part Average Testing numbers have not yet been compared with another program's.

If you try it on your own data, [tell us how it went](https://github.com/ArtafasioPippoz/ChartLibre/issues). Please do not attach your files: test data are confidential.

## About ChartLibre

ChartLibre is a hobby project, free under the MIT licence. The code is written by Claude (AI) and tested by me.
