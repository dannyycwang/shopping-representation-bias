# Same Product, Different Visibility

**Attribute-Order Sensitivity in Dense Retrieval** · 17 December 2026

[Read the 12-page paper](output/pdf/Same_Product_Different_Visibility.pdf) · [Download the LaTeX project](output/LaTeX-source.zip) · [Browse the source](paper/main.tex)

When can a query return the same Recall but send different relevant products to the next stage? Figure 1 reports how often catalog-wide attribute reversal exchanges highest-grade products at unchanged Recall@20. The denominator includes every eligible query. The original experiments cover five frozen encoders, 308 WANDS queries and 499 ESCI queries.

This revision analyzes saved rankings and scores without new inference. The stratification, source-rank bands and two-stage identity analysis are exploratory.

## Evidence

| Paper | Saved summary | Unit |
| --- | --- | --- |
| Fig. 1 and Table 3 | [Reversal by highest-grade count](audit/strata.csv) and [all six comparisons](audit/all_contrasts.csv) | Queries within each stratum |
| Tables 2 and 8 | [Source-rank bands](audit/rank_distance.csv) and [seven-schedule VI](audit/vi.csv) | Pooled pairs by band and query-macro VI |
| Tables 4 and 10 | [Fixed-score Top-100 to Top-20 replay](audit/two_stage_groups.csv) | Queries and directional pair counts |
| Tables 5 and 6 | [Canonical rules](audit/fixed_rules.csv) and [dense–lexical fusion](audit/fusion.csv) | Highest-grade pairs and paired differences at matched cutoffs |
| Table 11 | [Appearance-first by candidate depth](audit/depths.csv) | Queries and paired mean differences |
| Appendix D | [Full control results](paper/sections/control_results.tex) | Recall, nDCG and VI |

The reversal and appearance-first comparisons are separate. Under reversal, 24 of 25 WANDS/BGE queries with equal first-stage Recall and different Exact sets have complete reranker scores. Of those 24, 20 differ in final Exact membership and eight differ in final Recall. Across all WANDS strata, 28 scores are missing in 16 queries. Appendix C.3 describes how to bound the outcomes. The corresponding ESCI exchange stratum has just one query.

In the group CSV, `complete` counts fully scored queries and `n` counts all queries in the stratum. Columns ending in `_min` or `_max` bound counts over all queries. The `alternate_source` rows check another archived source ranking. They use the same queries as the reversal rows.

## Build and audit

Run the following commands from this directory to regenerate the revision tables from the included CSVs and compile the manuscript. The LaTeX archive can also be uploaded directly to Overleaf.

```sh
python tables.py
cd paper
pdflatex main
bibtex main
pdflatex main
pdflatex main
```

Table generation uses pandas. The analysis scripts [audit.py](audit.py) and [trace.py](trace.py) document the computations with NumPy, pandas and PyArrow. Recomputing the underlying estimates requires the authors' archived ranking data, candidate lists and fixed-score cache in the paths defined in those scripts. This public revision includes the aggregate tables. The local author package, individual query records and complete candidate and score files are excluded.
