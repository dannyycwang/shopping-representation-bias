"""Reconstruct the revision from archived ranks, query tables and fixed scores. No inference."""
from pathlib import Path
import gzip
import json
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ART = ROOT.parent / 'submission-artifact-final-20261026/data'
RECENT = ROOT / 'completed_results_20261023'
if not RECENT.exists():
    RECENT = ROOT.parent / 'tmp/final-results-source/completed_results_20261023'
P4 = ROOT / 'phase4/results'
OUT = HERE / 'audit'
OUT.mkdir(exist_ok=True)
SETS = ['wands', 'esci']
MODELS = ['minilm','bge_base','gte_modernbert','embeddinggemma2','harrier06b']
S = ['C0','C1'] + [f'C2s{i}' for i in range(1,6)]
KEY = ['query_id','product_id']
HOLD = json.loads((ROOT/'phase4/config/splits.json').read_text())['wands_heldout']
SIZE = {'wands':(308,21299),'esci':(499,4434)}


def save(rows, name):
    frame = pd.DataFrame(rows)
    frame.to_csv(OUT/(name+'.csv'), index=False, float_format='%.12g')
    return frame


def eligible(f, ds):
    if ds == 'wands':
        f = f[f.query_id.isin(HOLD)].copy()
    f['product_id'] = f.product_id.astype(str)
    assert not f.duplicated(KEY).any()
    return f


def ranks(ds, model, method='raw', schedule='C0'):
    f = pd.read_parquet(ART/f'ranks/{ds}/{model}/{method}/{schedule}.parquet')
    f = eligible(f[f.label.eq('Exact' if ds=='wands' else 'E')].copy(), ds)
    assert (f.query_id.nunique(),len(f)) == SIZE[ds]
    return f.set_index(KEY)['rank'].sort_index()


def group_analysis():
    old = pd.read_csv(ROOT/'revision_section6_20260924/data/membership_per_query.csv.gz')
    old = old[(old.K==20)&(old.method=='raw')].set_index(['dataset','model','schedule','query_id']).sort_index()
    assert old.index.is_unique
    vi=[]
    frames, distances, controls, fusions = [], [], [], []
    lengths = pd.read_csv(ART/'token_lengths.csv', dtype={'product_id':str}, low_memory=False)
    for ds in SETS:
        for model in MODELS:
            p = eligible(pd.read_parquet(ART/f'target_only/{ds}_{model}.parquet'),ds).set_index(KEY).sort_index()
            assert (p.index.get_level_values(0).nunique(),len(p)) == SIZE[ds]
            cat = p[['whole_'+s for s in S]].copy()
            cat.columns = S
            for s in ['C0','C1']:
                check = ranks(ds,model,'raw',s)
                assert check.index.equals(cat.index) and (check==cat[s]).all()
            if model in MODELS[-2:]:
                m = pd.read_parquet(RECENT/f'models/{model}/{ds}/primary/pair_ranks.parquet')
                m = eligible(m,ds).set_index(KEY).sort_index()
                assert m.index.equals(cat.index)
                assert (m[['catalog_'+s for s in S]].to_numpy()==cat.to_numpy()).all()
            for s in S[1:]:
                a,b = cat.C0<=20,cat[s]<=20
                x = pd.DataFrame(dict(n_highest=1,source_count=a,alternative_count=b,
                                      gain_count=b&~a,loss_count=a&~b)).groupby(level=0).sum()
                x['swap'] = x.gain_count.eq(x.loss_count) & x.gain_count.gt(0)
                assert (x.source_count+x.gain_count-x.loss_count == x.alternative_count).all()
                if model in MODELS[:3]:
                    y = old.loc[(ds,model,s)]
                    assert x.index.equals(y.index)
                    for key in x.columns:
                        assert (x[key]==y['exact_replacement' if key=='swap' else key]).all()
                    x['delta_ndcg'] = y.delta_ndcg
                frames.append(x.reset_index().assign(dataset=ds,model=model,schedule=s))
            fit = lengths[(lengths.dataset==ds)&(lengths.model==model)].set_index('product_id').fully_fits
            fit = fit.reindex(p.index.get_level_values(1))
            assert fit.notna().all()
            hit = p[S]<=20
            cross = hit.any(axis=1)&~hit.all(axis=1)
            hc=cat<=20
            catalog_cross=hc.any(axis=1)&~hc.all(axis=1)
            def macro(x):
                return 100*x.groupby(level=0).mean().mean()
            vi.append(dict(dataset=ds,model=model,target=macro(cross),fit=macro(cross[fit.to_numpy(bool)]),catalog=macro(catalog_cross)))
            for group,mask in [('all',np.ones(len(p),bool)),('fit',fit.to_numpy(bool))]:
                distance_rows(distances,ds,model,group,p.C0[mask],cross[mask])
            if model in MODELS[:2]:
                v = pd.read_parquet(ART/f'adjacent/{model}_variants.parquet')
                v = v[v.dataset==ds]
                assert (v.max_tokens<=v.context_limit).all()
                adj = v.groupby(KEY).agg(rank=('c0_rank','first'),cross=('flip_20','max'))
                distance_rows(distances,ds,model,'adjacent',adj['rank'],adj.cross)
            asc,desc = [ranks(ds,model,'lexical_'+o,'fixed') for o in ['ascending','descending']]
            assert asc.index.equals(cat.index) and desc.index.equals(cat.index)
            if model in MODELS[:2]:
                hy = pd.concat([ranks(ds,model,'raw_hybrid',s) for s in S],axis=1)
                assert hy.index.equals(cat.index) and hy.notna().all().all()
            for k in [20,100]:
                a,b = asc<=k,desc<=k
                raw = cat<=k
                state = pd.DataFrame(dict(asc_only=a&~b,desc_only=b&~a,both=a&b,neither=~(a|b),
                                          raw_always_out=~raw.any(axis=1),
                                          always_out_all=~raw.any(axis=1)&~(a|b)))
                assert (state.iloc[:,:4].sum(axis=1)==1).all()
                controls.append(dict(dataset=ds,model=model,K=k,
                     **state.sum().to_dict(),**(100*state.groupby(level=0).mean().mean()).add_suffix('_macro_pct').to_dict()))
                if model in MODELS[:2]:
                    def metrics(hit):
                        return pd.DataFrame(dict(recall=hit.mean(axis=1),vi=hit.any(axis=1)&~hit.all(axis=1))).groupby(level=0).mean()
                    diff = metrics(hy<=k)-metrics(raw)
                    v = diff.to_numpy()*100
                    rng = np.random.default_rng(2026091701)
                    draws = np.vstack([v[rng.integers(len(v),size=(500,len(v)))].mean(1) for _ in range(20)])
                    for j,metric in enumerate(diff.columns):
                        lo,hi = np.quantile(draws[:,j],[.025,.975])
                        fusions.append(dict(dataset=ds,model=model,K=k,metric=metric,delta_pp=v[:,j].mean(),lo=lo,hi=hi))
    save(vi,'vi')
    save(distances,'rank_distance')
    save(controls,'fixed_rules')
    save(fusions,'fusion')
    t = pd.concat(frames,ignore_index=True)
    assert not t.duplicated(['dataset','query_id','model','schedule']).any()
    g=t.groupby(['dataset','query_id'])
    assert g.size().eq(30).all() and g.n_highest.nunique().eq(1).all()
    assert g.n_highest.first().groupby(level=0).sum().to_dict()=={k:v[1] for k,v in SIZE.items()}
    t['over']=t.n_highest>20
    t['same']=t.source_count==t.alternative_count
    t['interior']=t.same & (t.source_count>0)&(t.source_count<20)&(t.source_count<t.n_highest)
    t['interior_swap']=t.interior&t.swap
    t.to_parquet(OUT/'membership.parquet',index=False)
    totals=t.groupby(['dataset','model','schedule','over']).agg(
        n=('swap','size'),swaps=('swap','sum'),same=('same','sum'),
        interior=('interior','sum'),inside=('interior_swap','sum')).reset_index()
    totals['rate']=totals.swaps/totals.n
    totals['conditional_rate']=totals.inside/totals.interior
    for col in ['rate','conditional_rate']:
        z = totals.pivot(index=['dataset','model','schedule'],columns='over',values=col)
        assert z.shape==(60,2) and (z[True]>z[False]).all()
    save(totals,'all_contrasts')
    r=t[t.schedule=='C1']
    w=r[(r.dataset=='wands')&(r.model=='bge_base')]
    both=w[w.same & (w.delta_ndcg.abs()<=1e-12)]
    assert (w.swap.sum(),w.same.sum(),len(both),both.swap.sum(),both[both.source_count==20].swap.sum())==(73,194,48,25,23)
    save(w,'wands_bge_reversal')
    rng=np.random.default_rng(20261217)
    out=[]
    for ds in SETS:
        z=r[r.dataset==ds]
        matrices,draws=[],[]
        for over in [False,True]:
            p=z[z.over==over].pivot(index='query_id',columns='model',values='swap')
            v=p.astype(float).to_numpy()
            assert np.isfinite(v).all()
            matrices.append(p)
            draws.append(np.vstack([v[rng.integers(len(v),size=(500,len(v)))].mean(1) for _ in range(20)]))
        ci=np.quantile(draws[1]-draws[0],[.025,.975],axis=0)*100
        for model in MODELS:
            a,b=[m[model] for m in matrices]
            lo,hi=ci[:,p.columns.get_loc(model)]
            out.append(dict(dataset=ds,model=model,low_swaps=a.sum(),low_n=len(a),low_pct=100*a.mean(),
                            high_swaps=b.sum(),high_n=len(b),high_pct=100*b.mean(),gap_pp=100*(b.mean()-a.mean()),lo=lo,hi=hi))
    print(save(out,'strata').round(2).to_string(index=False))


def distance_rows(rows,ds,model,support,rank,cross):
    # Rank 20 and rank 21 are both half a rank from the inclusion boundary.
    distance=(rank-20.5).abs()
    for band,mask in [('16-25',distance<=5),('1-15 or 26-40',(distance>5)&(distance<=20)),('41+',distance>20)]:
        z=cross[mask]
        rows.append(dict(dataset=ds,model=model,support=support,source_rank=band,
                         pairs=len(z),queries=z.index.get_level_values(0).nunique(),crossings=z.sum(),
                         pct=100*z.mean()))

if __name__=='__main__':
    group_analysis()
