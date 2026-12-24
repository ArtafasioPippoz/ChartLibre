#import "helpers.typ": *

= Lessons <lessons>

*Lessons*, on the navigation rail, teach an idea of statistics or of calculus by doing it: a short text, something to do with ChartLibre's own windows, a question to think about. They are written for those who meet these ideas for the first time, and ask for no formula. Each takes ten to fifteen minutes.

#figure(
  image("../screenshots/screenshot_lessons.png", width: 100%),
  caption: [A step of "Signal or noise": the text, what to do, the question with its answer, and beside them the control chart of the Nile's flow the step asked for.],
)

== Taking a lesson

Click a lesson in the list. It opens in a project of its own, named after it, in ChartLibre's projects folder: your project is closed first, and nothing of it is changed. At each step:

+ Read the text. An underlined word opens its explanation.
+ Do what *To do* says, with the same windows as always: the lesson only names the analysis or the chart, the table and the columns. *Show me* opens it for you, the columns already chosen and every other choice at its default, whatever you had set there before.
+ When it is done the step says *Done* and *Next* opens. The step looks at what was made, not at how: a chart from New chart counts as the one *Show me* makes.
+ Answer *Think about it* for yourself, then press *Show the answer*.

*Back* goes to the steps already done. *All lessons* leaves the lesson where it is: how far you got is remembered, and the list says it. *Start again* takes it from the first step, on a new copy of its data.

#note[
  A step may need an extension pack that is switched off. It then says which one, instead of *Next opens when this is done*: switch the pack on in *Settings > Packages* and start ChartLibre again (see @packs-switch).
]

== The lessons

They come in the extension pack *Lessons*, which is on until you switch it off; another pack may add its own (see @packs-write). The list groups them by topic.

#defs(
  [*Centre and spread*], [Mean and median, standard deviation and quartiles, on two ways of going to work; what one bad day does to each of them.],
  [*Samples and confidence*], [Ten apples out of a whole crop, then forty: how far a sample's mean falls from the true one, and what a 95% confidence interval promises.],
  [*What a p-value says*], [The same difference between ten plants and between a thousand; what chance alone can do; why significant does not mean large.],
  [*Which groups differ*], [The weights of three species of penguins: t test, analysis of variance, and why many pairs need Tukey's test.],
  [*Correlation is not a line*], [Anscombe's four sets of data, with the same correlation and four different stories.],
  [*What a line leaves out*], [The residuals: a curve that a line misses, a cloud with nothing left in it, a funnel.],
  [*Learning by heart*], [A decision tree that finds rules in the throws of two dice; rows kept aside to tell what a model has learned from what it knows by heart.],
  [*Signal or noise*], [Control charts: when to leave a process alone and when to look for a cause, on a baker's loaves and on a hundred years of the Nile.],
  [*What comes next*], [Trend, season and forecast, on the carbon dioxide measured above Mauna Loa; how a forecast went, and a coin that seems to have a trend.],
  [*How fast, right now*], [The derivative: from an average speed to the speed at one moment, what its sign says of the function, and what is left of it when there are only measurements.],
  [*The best box*], [Maxima and minima: the largest box from a sheet of cardboard, a best value at the edge, a derivative of 0 that is no maximum, and the can with the least metal.],
  [*Adding it all up*], [The integral: a car's distance from its speed, in thinner and thinner strips; why it undoes the derivative; an area below zero; a day's electricity from hourly readings.],
  [*Reading a curve*], [The study of a function: where it exists, its peaks and bends, what it becomes from far away, on a curve in two pieces, on the bell curve and on a dose of medicine.],
  [*A curve from powers*], [Taylor polynomials: a sine made of sums and products, how large the error is, and a function for which more terms make it worse.],
)

The penguins, Engel's families, the women's heights and weights, the Nile, Mauna Loa and the 100 metres race are real data. The journeys to work, the apples, the plants, the dice, the ovens, the coin, the day's electricity and the medicine were made up for the lesson, and Anscombe drew his four sets on purpose.
