# Control charts without Minitab: I-MR and Cpk for free

This guide makes an individuals (I-MR) control chart, reads it, and checks process capability (Cp, Cpk) with [ChartLibre](https://github.com/ArtafasioPippoz/ChartLibre), a free and open-source desktop app for Windows and Mac. No coding, no account, nothing to pay.

The example: three filling machines that should put **500 g** in every pack, each weighed once an hour for 40 hours. The specification is **495 to 505 g**. The data are invented for the demo.

## Before you start

1. Download ChartLibre: [Windows](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) or [Mac](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg). It is a large download: about 330 MB on Windows, 570 MB on Mac.
2. The app is not signed yet, so your computer warns you the first time.
   - **Windows:** click **More info**, then **Run anyway**.
   - **Mac:** click **Done**, open *System Settings → Privacy & Security* and click **Open Anyway**. See the [installation notes](https://github.com/ArtafasioPippoz/ChartLibre#installation) if you do not see it.
3. If it asks which extension packs to switch on, leave **Quality and process** ticked.
4. Download the data: [filling_by_machine.csv](data/filling_by_machine.csv).

## 1. Import the data

Drag `filling_by_machine.csv` onto the ChartLibre window and press **OK**. You get a table with four columns: `hour`, `machine_a`, `machine_b`, `machine_c`.

## 2. Open the control chart

In the left bar click **Analysis**, then under **Quality and Process** click **Control Chart**.

On the **Data** tab:

- **Data from:** Table with roles
- **Table:** filling_by_machine
- **X:** hour
- **Y:** untick `machine_a`, tick `machine_b`

<img src="images/dialog-data.png" alt="The Data tab: table filling_by_machine, X is hour, Y is machine_b" width="420">

## 3. Add your specification limits

The **Model** tab already says *Individuals (I-MR)*, the right chart for one measurement at a time.

On the **Parameters** tab type **LSL** 495, **USL** 505 and **Target** 500. Leave **Nelson rules** ticked: besides points outside the limits, it flags suspicious patterns such as long runs on one side of the centre.

<img src="images/dialog-parameters.png" alt="The Parameters tab: limits at 3 sigma, Nelson rules, LSL 495, USL 505, target 500" width="420">

Press **Preview** to look, then **OK** to keep the chart.

## 4. Read the chart

![I-MR control chart of machine B with one point above the upper control limit](images/control-chart-machine-b.png)

The top panel is your raw data. The bottom panel is the control chart:

| Line | Meaning |
| --- | --- |
| Green | Centre line: the average of the data |
| Red, dashed | Control limits: what the process normally does (computed from the data) |
| Purple, dash-dot | Specification limits: what you need (typed by you) |
| Purple, dotted | Target |
| Red dot | A point that breaks a rule |

Machine B has one red dot: **510.3 g on 2 March at 18:00**, above the upper control limit of 505.6 g. The process is **not in control**: something special happened, so go and find out what. Suppose the shift log says machine B's nozzles were cleaned at 17:40: that would be the first place to look.

## 5. "In control" does not mean "good"

Now do the same with `machine_c`.

![I-MR control chart of machine C: stable, but centred near 503 g](images/control-chart-machine-c.png)

No point is flagged: machine C is stable. But it is stable **around 502.9 g**, and all 40 packs are above the 500 g target. You are giving product away, and some packs will end up above 505 g. The capability indices say so: **Cp is 1.83** (the spread is small enough) but **Cpk is 0.76** (the average is in the wrong place). The usual minimum is 1.33. Adjust the machine and keep the spread.

The three machines side by side:

| Machine | Average (g) | Control limits (g) | Signals | Cp | Cpk | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| A | 499.9 | 496.5 to 503.4 | none | 1.46 | 1.44 | Stable and capable |
| B | 500.6 | 495.6 to 505.6 | 1 | 1.00 | 0.88 | Not stable: find the cause first |
| C | 502.9 | 500.2 to 505.6 | none | 1.83 | 0.76 | Stable, but off centre |

Do not trust the Cp and Cpk of an unstable process such as machine B: capability describes a process that behaves the same way over time.

## Check the limits by hand

For an individuals chart:

1. Take the difference between each value and the one before it, without the sign (the *moving range*).
2. Sigma = average moving range / 1.128.
3. Control limits = average ± 3 × sigma.

For machine A the average moving range is 1.2915, so sigma is 1.145 and the limits are 499.94 ± 3.435, that is **496.5 to 503.4 g**, the same as on screen. Cpk is the distance from the average to the nearest specification limit, divided by 3 sigma: 4.94 / 3.435 = **1.44**.

Why not the ordinary standard deviation of all the values? Because a process that drifts has a large standard deviation, and limits built on it would be wide enough to hide the drift.

## Only want a yes or no?

Click **Analysis**, then under **Quick answers** choose **Is it in control?** Pick the data as in step 2 and press **OK**. For machine B the answer is: *"No: machine_b is not in control - one point signals a special cause."*

## Which chart do I need?

All of these are in the **Model** tab:

| Your data | Chart |
| --- | --- |
| One measurement at a time | Individuals (I-MR) |
| Several measurements per batch | X-bar and R, or X-bar and S |
| Defective pieces | p, np |
| Number of defects | c, u |
| Small, slow shifts | EWMA, CUSUM |
| Laboratory control samples | Levey-Jennings |

To compare several machines in one study, try **Advanced SPC**, in the same list. **Gage R&R**, to check your measuring system, is there too.

## Use your own data

You need one column of measurements in the order they were taken. A date or sample number column is useful but optional: choose *(row number)* for X without it. ChartLibre reads CSV and Excel files, or you can copy the cells in your spreadsheet and use **Tables → + → Import from clipboard**.

## About ChartLibre

ChartLibre is a hobby project, free under the MIT licence. The code is written by Claude (AI) and tested by me. Its statistics and curve fitting are checked against [NIST certified datasets and JMP](https://github.com/ArtafasioPippoz/ChartLibre#validation), and you can check the control limits above yourself.

Something wrong or confusing? [Open an issue](https://github.com/ArtafasioPippoz/ChartLibre/issues): testers are very welcome.

*Minitab and JMP are trademarks of their owners. ChartLibre is not affiliated with them.*
