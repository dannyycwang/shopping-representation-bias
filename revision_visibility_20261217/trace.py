"""Trace BGE candidates through one frozen score lookup, without running an encoder."""
from audit import ART, ROOT, P4, OUT, SETS, KEY, SIZE, save, ranks, pd, np, gzip, json
from itertools import combinations

FIELDS=['set_changed','recall_changed','up','down','out_only_kept','in_only_kept']


def results(h, a, b, fa, fb):
    assert fa <= a and fb <= b
    return dict(set_changed=int(fa!=fb),recall_changed=int(len(fa)!=len(fb)),
                up=int(len(fb)>len(fa)),down=int(len(fb)<len(fa)),
                out_only_kept=len((a-b)&fa),in_only_kept=len((b-a)&fb),
                delta_pp=100*(len(fb)-len(fa))/len(h))


def possible(h,a,b,fa,ordered,unknown):
    # Missing products can displace a suffix of the known Top-20.
    # Only which missing highest-grade IDs enter and how many other IDs enter matter.
    high=sorted(h&unknown)
    for i in range(min(20,len(high))+1):
        for chosen in combinations(high,i):
            for j in range(min(20-i,len(unknown)-len(high))+1):
                fb=(h&set(ordered[:20-i-j]))|set(chosen)
                yield results(h,a,b,fa,fb)


def trace(ds):
    base=ROOT/'phase2/data/processed'
    ids=[str(json.loads(x)['product_id']) for x in gzip.open(base/f'{ds}_products.jsonl.gz','rt',encoding='utf8')]
    assert len(set(ids))==len(ids)
    idx={pid:i for i,pid in enumerate(ids)}
    queries=pd.read_csv(base/f'{ds}_queries.csv').query_id
    source=ranks(ds,'bge_base')
    rev=ranks(ds,'bge_base','raw','C1')
    hs={q:set(g.index.get_level_values(1)) for q,g in source.groupby(level=0)}
    def pools(series):
        return {q:set(g.index.get_level_values(1)) for q,g in series[series<=100].groupby(level=0)}
    exp0,exp1=pools(source),pools(rev)
    # Each C0 and C1 pool is checked against the original highest-grade identities.
    order={}
    for m in ['Original','rule_appearance']:
        arr=np.load(P4/f'{ds}/bge_base_{m}_top1000.npy')
        assert len(arr)==len(queries)
        order[m]={q:list(map(int,v[:500])) for q,v in zip(queries,arr) if q in hs}
    for s in ['C0','C1']:
        df=pd.read_parquet(ROOT/f'phase3/results/phase3_reranking/{ds}_{s}_dense_top100.parquet')
        order[s]={q:[idx[x] for x in g.product_id.astype(str)] for q,g in df.sort_values('dense_rank').groupby('query_id') if q in hs}
    scores=pd.read_parquet(P4/f'{ds}_canonical_reranker_scores.parquet')
    assert not scores.duplicated(['query_id','product_index']).any() and np.isfinite(scores.score).all()
    score={q:dict(zip(g.product_index,g.score)) for q,g in scores.groupby('query_id') if q in hs}
    saved=pd.read_parquet(P4/f'{ds}_canonical_reranking_top20.parquet')
    saved=saved[saved.query_id.isin(hs)&saved.method.isin(['Original','rule_appearance'])]
    tops=saved.sort_values('rank').groupby(['query_id','method','candidate_K']).product_id.agg(lambda v:list(v.astype(str))).to_dict()
    fq=pd.read_csv(P4/f'{ds}_canonical_reranking_per_query.csv')
    fq=fq[fq.query_id.isin(hs)&fq.method.isin(['Original','rule_appearance'])]
    final=fq.set_index(['query_id','method','candidate_K'])['Recall@20'].to_dict()
    first={m:pd.read_csv(P4/f'{ds}/bge_base_{m}_per_query.csv').set_index('query_id') for m in ['Original','rule_appearance']}
    data,raw=[],[]
    for q,h in hs.items():
        vals=score[q]
        cache={}
        for m in order:
            indices=order[m][q]
            assert len(indices)==len(set(indices))==(100 if m in ['C0','C1'] else 500)
            def as_ids(v):
                return [ids[i] for i in v]
            def sorted_known(v):
                return sorted((i for i in v if i in vals),key=lambda i:(-vals[i],i))
            candidates=as_ids(indices)
            if m in ['Original','C0','C1']:
                assert set(candidates[:100])&h==(exp1 if m=='C1' else exp0).get(q,set())
            for k in ([100] if m in ['C0','C1'] else [50,100,200,500]):
                known=as_ids(sorted_known(indices[:k]))
                missing=set(candidates[:k])-set(known)
                if m!='C1':
                    assert not missing
                hit=h&set(candidates[:k])
                cache[m,k]=(hit,known[:20],missing)
                if m in first:
                    assert known[:20]==tops[q,m,k]
                    assert np.isclose(first[m].loc[q,'n_highest'],len(h))
                    assert np.isclose(first[m].loc[q,f'Recall@{k}'],len(hit)/len(h))
                    assert np.isclose(final[q,m,k],len(h&set(known[:20]))/len(h))
            rank20={pid:i+1 for i,pid in enumerate(cache[m,100][1])} if not cache[m,100][2] else {}
            for rank,i in enumerate(indices,1):
                raw.append((q,m,rank,ids[i],i,ids[i] in h,vals.get(i),rank20.get(ids[i])))
        for name,m0,m1,ks in [('reversal','Original','C1',[100]),
                              ('alternate_source','C0','C1',[100]),
                              ('appearance','Original','rule_appearance',[50,100,200,500])]:
            for k in ks:
                a,ta,na=cache[m0,k]
                b,tb,nb=cache[m1,k]
                assert not na
                fa=h&set(ta)
                group='identical' if a==b else ('exchange' if len(a)==len(b) else 'unequal')
                row=dict(dataset=ds,experiment=name,K=k,query_id=q,n_highest=len(h),stratum=group,
                         source_n=len(a),alternative_n=len(b),both_full=(a==b==h),out_only=len(a-b),in_only=len(b-a),
                         missing=len(nb),missing_highest=len(h&nb),complete=not nb,
                         out_only_ids=json.dumps(sorted(a-b)),in_only_ids=json.dumps(sorted(b-a)),
                         source_final_ids=json.dumps(sorted(fa)),
                         alternative_final_ids=None if nb else json.dumps(sorted(h&set(tb))))
                variants=list(possible(h,a,b,fa,tb,nb))
                for field in [*FIELDS,'delta_pp']:
                    values=[v[field] for v in variants]
                    row[field]=values[0] if not nb else None
                    row[field+'_min']=min(values)
                    row[field+'_max']=max(values)
                data.append(row)
    cand=pd.DataFrame(raw,columns=['query_id','pool','dense_rank','product_id','catalog_index','highest','fixed_score','final_rank_from_100'])
    cand['final_rank_from_100']=cand.final_rank_from_100.astype('Int64')
    cand.to_parquet(OUT/f'{ds}_candidates.parquet',index=False,compression='zstd')
    print(ds,'C0 candidate sets differing between archives',
          sum(set(order['C0'][q])!=set(order['Original'][q][:100]) for q in hs))
    return data


def main():
    t=save([row for ds in SETS for row in trace(ds)],'two_stage_queries')
    groups=[]
    for (ds,name,k,group),g in t.groupby(['dataset','experiment','K','stratum'],sort=False):
        c=g[g.complete]
        row=dict(dataset=ds,experiment=name,K=k,stratum=group,n=len(g),complete=len(c),missing=g.missing.sum(),
                 missing_highest=g.missing_highest.sum(),out_only=c.out_only.sum(),in_only=c.in_only.sum(),
                 out_only_all=g.out_only.sum(),in_only_all=g.in_only.sum())
        for field in FIELDS:
            row[field]=int(c[field].sum())
            row[field+'_min']=int(g[field+'_min'].sum())
            row[field+'_max']=int(g[field+'_max'].sum())
        row['set_pct']=100*c.set_changed.mean()
        row['recall_pct']=100*c.recall_changed.mean()
        groups.append(row)
    z=save(groups,'two_stage_groups')
    print(z[z.K==100][['dataset','experiment','stratum','n','complete','missing','missing_highest','set_changed','set_changed_min','set_changed_max','recall_changed','recall_changed_min','recall_changed_max','up','down','out_only_kept','out_only','in_only_kept','in_only']].to_string(index=False))
    ref=pd.read_csv(P4/'canonical_reranking_paired_contrasts.csv')
    ref=ref[(ref.method_a=='rule_appearance')&(ref.method_b=='Original')&(ref.metric=='Recall@20')].set_index(['dataset','K'])
    rows=[]
    for (ds,k),g in t[t.experiment=='appearance'].groupby(['dataset','K'],sort=False):
        assert len(g)==SIZE[ds][0] and g.complete.all()
        same=g.source_n==g.alternative_n
        v=g.delta_pp.to_numpy()
        rng=np.random.default_rng(20260907)
        draws=np.concatenate([v[rng.integers(len(v),size=(500,len(v)))].mean(1) for _ in range(20)])
        lo,hi=np.quantile(draws,[.025,.975])
        assert np.allclose([v.mean(),lo,hi],100*ref.loc[(ds,k),['delta','ci_low','ci_high']].to_numpy(float),rtol=0,atol=1e-9)
        assert lo<=0<=hi
        rows.append(dict(dataset=ds,K=k,n=len(g),changed=int(g.recall_changed.sum()),up=int(g.up.sum()),down=int(g.down.sum()),
                         equal=same.sum(),changed_equal=int(g[same].recall_changed.sum()),full=g.both_full.sum(),
                         changed_full=int(g[g.both_full].recall_changed.sum()),delta_pp=v.mean(),lo=lo,hi=hi))
    print(save(rows,'depths').round(4).to_string(index=False))


if __name__=='__main__':
    main()
