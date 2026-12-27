"""The statistics' words a reader can ask about: each in two sentences, a click away in the "How to read this" box.

The box says what a number means for *this* result (app.plugin_api.reading_guide); the glossary says what the number
is, and how it misleads. A term in the box is a link (``https://chartlibre.invalid/term?name=...``, never fetched: the
.invalid domain does not exist) that shows its text; the same text is the link's title, so a report saved as HTML has
it under the pointer in any browser.
"""
from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from app.utils.i18n import N_, _

HOST = "chartlibre.invalid"
PATH = "/term"

#: Each term as the reading guide writes it -> its text, translated when shown.
TERMS: dict[str, str] = {
    "p": N_("The p-value: how often chance alone would give a result at least this strong, if there were nothing to "
            "find. It is not the probability that the result is false, nor the size of the effect: with many rows a "
            "tiny difference has a small p."),
    "R²": N_("The share of the variation of Y that the fit accounts for, from 0 (none) to 1 (all). It never falls "
             "when a term is added, so a high value alone does not make a good model: look at the residuals too."),
    "RMSE": N_("Root mean square error: the typical distance between a value and the fit, in the units of Y. It is "
               "measured on the rows that were fitted; on new rows it is usually a little larger."),
    "Std Dev": N_("The standard deviation: how far the values typically lie from their mean, in the same units. One "
                  "value far from the others is enough to raise it."),
    "Cohen's d": N_("The difference between two means, counted in standard deviations. It says how large a "
                    "difference is, whatever the units and the number of rows."),
    "eta²": N_("The share of the variation of Y that lies between the groups, from 0 to 1. It is the R² of a "
               "comparison of groups."),
    "Cramér's V": N_("How strongly two columns of categories go together, from 0 (not at all) to 1 (each tells the "
                     "other). Unlike chi-square it does not grow with the number of rows."),
    "r": N_("Pearson's correlation: how close the points are to a straight line, from -1 to 1. A curve can have r "
            "near 0, and one far point can make it large: look at the chart."),
    "AUC": N_("The area under the ROC curve: how well the model puts the rows of one group before the others, from "
              "0.5 (chance) to 1. It does not say where to set the threshold."),
    "ICC": N_("The intraclass correlation: the share of the variance that lies between groups. Near 0 the grouping "
              "hardly matters; near 1 the rows of one group are almost alike."),
    "Hazard ratio": N_("How many times more (above 1) or less (below 1) often the event happens, at any moment, "
                       "for one unit more of a factor or for one level against another. It is not a ratio of times."),
    "Concordance": N_("Of two subjects, how often the one the model puts at higher risk has the event first: 0.5 is "
                      "chance, 1 is always right."),
    "Kappa": N_("Cohen's kappa: how much two raters agree beyond what chance alone would give, 0 for chance and 1 "
                "for full agreement."),
    "I²": N_("In a meta-analysis, the share of the spread between studies that is more than their sampling noise. "
             "High values mean the studies do not measure the same thing."),
    "LogWorth": N_("The p-value on a scale that is easier to compare: -log10 of p, so 2 is p = 0.01 and 3 is "
                   "p = 0.001. The higher, the stronger the evidence - not the larger the effect."),
    "Q²": N_("The R² measured on rows left out of the fit, one part at a time. Much lower than R² means that the "
             "model learnt the noise of its own rows."),
    "VIP": N_("Variable importance in the projection: how much a column weighs in a PLS model, where the average "
              "column counts 1. It ranks the columns; it is not a test."),
    "AIC": N_("Akaike's criterion: how well a model fits, minus a price for each parameter. Only the differences "
              "between models of the same rows count; the value alone says nothing."),
    "Cpk": N_("Process capability: the distance from the mean to the nearer specification limit, in units of 3 "
              "sigma. It means something only for a process that is stable and roughly normal."),
    "Gage R&R": N_("The part of the variation that comes from measuring - the instrument (repeatability) and who "
                   "uses it (reproducibility) - and not from the parts."),
}

#: Followed by a number or by its symbol: "p = 0.03", "p < 0.0001", "Cpk = 1.2". A lone letter is a term only there.
_PATTERNS = {name: re.compile(r"(?<![\w>=/])" + re.escape(html.escape(name))
                              + (r"(?= (?:=|&lt;) )" if len(name) == 1 else r"(?!\w)")) for name in TERMS}


def url(name: str) -> str:
    return f"https://{HOST}{PATH}?{urlencode({'name': name})}"


def term_of(link: str) -> str | None:
    """The term a link stands for, or None for any other link."""
    parts = urlsplit(str(link))
    if parts.netloc != HOST or parts.path != PATH:
        return None
    name = parse_qs(parts.query).get("name", [""])[0]
    return name if name in TERMS else None


def explanation(name: str) -> str:
    """The term and its text, as the markup of the box a click shows."""
    return f"<b>{html.escape(name)}</b><br>{html.escape(_(TERMS[name]))}"


def linked(line: str, seen: set[str]) -> str:
    """*line* (plain text) as markup, the first mention of each term not in *seen* made its link."""
    markup = html.escape(line)
    found = [(match.start(), match.end(), name) for name, pattern in _PATTERNS.items()
             if name not in seen and (match := pattern.search(markup))]
    for start, end, name in sorted(found, reverse=True):
        seen.add(name)
        markup = (f"{markup[:start]}<a href=\"{html.escape(url(name), quote=True)}\" "
                  f"title=\"{html.escape(_(TERMS[name]), quote=True)}\" style='color:inherit;"
                  f"text-decoration:underline dotted;'>{markup[start:end]}</a>{markup[end:]}")
    return markup
