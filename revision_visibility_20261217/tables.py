"""Generate revision tables directly from the checked CSVs."""
from pathlib import Path
import pandas as pd

HERE=Path(__file__).resolve().parent
OUT=HERE/'paper/tables'
OUT.mkdir(exist_ok=True)
NAMES={'minilm':'MiniLM','bge_base':'BGE','gte_modernbert':'GTE',
       'embeddinggemma2':'EmbeddingGemma 2','harrier06b':'Harrier'}


def data(name):
    return pd.read_csv(HERE/'audit'/(name+'.csv'))


def table(name, caption, columns, head, rows):
    lines=[r'\begin{table*}[t]',r'\centering\small\setlength{\tabcolsep}{2pt}',
           r'\caption{'+caption+'}',r'\label{tab:'+name+'}',
           r'\begin{tabular*}{\textwidth}{@{\extracolsep{\fill}}'+columns+r'@{}}',
           r'\toprule',head+r' \\',r'\midrule']
    for row in rows:
        lines.append(row if isinstance(row,str) else ' & '.join(map(str,row))+r' \\')
    lines.extend([r'\bottomrule',r'\end{tabular*}',r'\end{table*}'])
    (OUT/(name+'.tex')).write_text('\n'.join(lines)+'\n', encoding='utf8')


def ratio(a,b):
    return rf'{a}/{b} ({100*a/b:.1f}\%)'


def ci(x,d=2):
    return f'@{x.delta_pp:+.{d}f}$ $[{x.lo:+.{d}f}, {x.hi:+.{d}f}]$'.replace('@','$')


rows=[]
for x in data('strata').itertuples():
    if x.dataset=='esci' and x.model=='minilm': rows.append(r'\midrule')
    rows.append([x.dataset.upper() if x.model=='minilm' else '',NAMES[x.model],
                 ratio(x.low_swaps,x.low_n),ratio(x.high_swaps,x.high_n),
                 f'@{x.gap_pp:.2f}$ $[{x.lo:.2f}, {x.hi:.2f}]$'.replace('@','$')])
table('strata',r'When does Recall@20 hide replacements? Each cell gives affected queries over all queries in the stratum under catalog-wide reversal. The exploratory gap is the rate for $|H_q|>20$ minus that for $|H_q|\leq20$, before rounding.', 'llrrr',
      r'Dataset & Encoder & $1\leq |H_q|\leq20$ & $|H_q|>20$ & Gap in points [95\% CI]',rows)

for support,caption in [('adjacent','Adjacent swaps with complete inputs and fixed competitors.'),('all','Seven schedules with competitors fixed.')]:
    rows=[]
    for (ds,m),g in data('rank_distance').query('support==@support').groupby(['dataset','model'],sort=False):
        if ds=='esci' and m=='minilm':rows.append(r'\midrule')
        rows.append([ds.upper() if m=='minilm' else '',NAMES[m]]+[ratio(x.crossings,x.pairs) for x in g.itertuples()])
    if support=='all':
        vi = pd.read_csv(HERE/'audit/vi.csv')
        it=iter(vi.itertuples())
        for row in rows:
            if isinstance(row,list):
                x=next(it)
                row[1]=row[1].replace('EmbeddingGemma 2','EG2')
                row.append(f'{x.target:.2f} / {x.fit:.2f} / {x.catalog:.2f}')
        table('rankall',r'Seven schedules. Source-rank bands show target-only crossings over all evaluated pairs in the band. The last column reports query-macro VI@20 (\%) for target-only, fully-fitting target-only and catalog-wide retrieval. EG2 denotes EmbeddingGemma 2.', 'llrrrr',
              r'Dataset & Encoder & 16--25 & 1--15 or 26--40 & $\geq41$ & Target / Fit / Catalog',rows)
        continue
    table('distance',caption+r' Cells give targets crossing Top-20 at least once over sampled pairs in each source-rank band.','llrrr',
          r'Dataset & Encoder & Ranks 16--25 & Ranks 1--15 or 26--40 & Ranks $\geq41$',rows)

g=data('two_stage_groups').query('K==100')
for exp in ['reversal','appearance']:
    rows=[]
    for ds in ['wands','esci']:
        if ds=='esci': rows.append(r'\midrule')
        for key,label in [('identical','Same set'),('exchange','Equal count, different set'),('unequal','Different count')]:
            x=g[(g.dataset==ds)&(g.stratum==key)&(g.experiment==exp)].iloc[0]
            rows.append([ds.upper() if key=='identical' else '',label,f'{x.complete}/{x.n}',
                         ratio(x.set_changed,x.complete),ratio(x.recall_changed,x.complete),f'{x.up}/{x.down}',
                         f'{x.out_only_kept}/{x.out_only}' if x.out_only else '---',
                         f'{x.in_only_kept}/{x.in_only}' if x.in_only else '---'])
    alt='reversed' if exp=='reversal' else 'appearance-first'
    table(exp,r'BGE source versus '+alt+r' order, Top-100 to fixed reranker to Top-20. Groups compare highest-grade sets at 100. Scored gives complete queries over eligible queries. Changes and directions use complete queries. The last two columns give Top-20 survivors over highest-grade pairs unique to each side at 100. Dashes indicate no unique pairs.',
          'llrrrrrr',r'Dataset & Top-100 comparison & Scored & Final set changed & Recall changed & Up/down & Source only & '+('Reverse only' if exp=='reversal' else 'Rule only'), rows)

rows=[]
for x in data('depths').itertuples():
    if x.dataset=='esci' and x.K==50: rows.append(r'\midrule')
    rows.append([x.dataset.upper() if x.K==50 else '',x.K,f'{x.changed}/{x.n}',f'{x.up}/{x.down}',
                 f'{x.changed_equal}/{x.equal}',f'{x.changed_full}/{x.full}',ci(x,3)])
table('depths',r'Appearance-first minus source after fixed reranking. Cells count changes in final Recall@20 among all queries, those with equal first-stage Recall, or those with first-stage Recall of one on both sides. Up/down counts use all queries. The last column gives the mean paired difference in percentage points.',
      'lrrrrrr',r'Dataset & Depth & All & Up/down & Equal & Both full & $\Delta$Recall@20 [95\% CI]',rows)

rows=[]
for x in data('fixed_rules').query('K==20').itertuples():
    if x.dataset=='esci' and x.model=='minilm':rows.append(r'\midrule')
    rows.append([x.dataset.upper() if x.model=='minilm' else '',NAMES[x.model],x.asc_only,x.desc_only,x.both,x.neither,x.always_out_all])
table('fixed',r'Highest-grade query--product pairs at Top-20 under two fixed lexical rules. The first four counts partition all 21,299 WANDS or 4,434 ESCI pairs for each encoder. The last column counts pairs absent under both rules and every raw schedule, a subset of Neither.','llrrrrr',
      r'Dataset & Encoder & Ascending only & Descending only & Both & Neither & Absent in all nine',rows)
rows=[]
for ds in ['wands','esci']:
    if ds=='esci':rows.append(r'\midrule')
    for m in ['minilm','bge_base']:
        for k in [20,100]:
            f=data('fusion')
            z=f[(f.dataset==ds)&(f.model==m)&(f.K==k)]
            rows.append([ds.upper() if m=='minilm' and k==20 else '',NAMES[m] if k==20 else '',k]+[ci(x) for x in z.itertuples()])
table('fusion',r'Raw hybrid minus raw dense at the same cutoff, in percentage points with paired 95\% intervals. Positive Recall differences mean higher coverage. Negative VI differences mean fewer crossings.', 'llrrr',
      r'Dataset & Encoder & $K$ & $\Delta$Recall@$K$ [95\% CI] & $\Delta$VI@$K$ [95\% CI]',rows)
