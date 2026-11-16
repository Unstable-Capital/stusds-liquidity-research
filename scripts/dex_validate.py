"""Validate accounting, timestamps, deployment gaps and two-window agreement."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]

def main():
    month=pd.read_csv(ROOT/'data/processed/dex_hourly.csv')
    year=pd.read_csv(ROOT/'data/processed/dex_hourly_1y.csv')
    secondary=pd.read_csv(ROOT/'data/processed/dex_secondary_hourly_1y.csv')
    reference=pd.read_csv(ROOT/'data/processed/dex_two_pool_reference_1y.csv')
    grid=pd.read_csv(ROOT/'data/blocks_1y.csv')
    checks=[]
    def check(name,condition):
        if not condition:raise AssertionError(name)
        checks.append(name)
    check('8761 hourly rows, no duplicate blocks',len(year)==8761 and year.block.is_unique)
    check('grid and archive data agree on block/timestamp',year[['block','timestamp']].equals(grid[['block','timestamp']]))
    check('no future timestamp look-ahead',(grid.timestamp<=grid.target_timestamp).all())
    check('secondary quotes align with same hourly grid',secondary.block.equals(year.block))
    check('main price/TVL missing before deployment',year.loc[~year.main_pool_deployed,
          ['pool_tvl_usds_at_nav','buy_1_price_usds','sell_1_shares_price_usds']].isna().all().all())
    check('secondary price/TVL missing before deployment',secondary.loc[~secondary.small_pool_deployed,
          ['pool_tvl_usds_at_nav','buy_1_price_usds','sell_1_price_usds']].isna().all().all())
    active=year[year.main_pool_deployed]
    check('main NAV-marked TVL equals balances',np.allclose(active.pool_tvl_usds_at_nav,
          active.usds_balance+active.stusds_balance*active.nav_usds_per_stusds,rtol=1e-12))
    active=year[year.small_pool_deployed]
    check('secondary TVL uses both token NAVs',np.allclose(active.small_pool_tvl_usds_at_nav,
          active.small_pool_counterasset_balance*active.small_pool_counterasset_nav_usds+
          active.small_pool_stusds_balance*active.nav_usds_per_stusds,rtol=1e-12))
    overlap=year[year.block.isin(month.block)]
    numeric=list(month.select_dtypes('number').columns)
    check('721-row month/year overlap agrees',len(overlap)==len(month)==721 and
          np.allclose(overlap[numeric].to_numpy(),month[numeric].to_numpy(),rtol=1e-13,atol=1e-12,equal_nan=True))
    quoted=reference.reference_buy_price_usds.notna()
    check('reference discount has correct sign/denominator',np.allclose(
          reference.loc[quoted,'reference_buy_discount_pct'],
          100*(1-reference.loc[quoted,'reference_buy_price_usds']/reference.loc[quoted,'nav_usds_per_stusds']),rtol=1e-12,atol=1e-12))
    liquidity=year[['pool_tvl_usds_at_nav','small_pool_tvl_usds_at_nav']].max(axis=1)
    check('representative-price pool meets stated TVL floor',(liquidity[quoted]>=100000).all())
    ladder=pd.read_csv(ROOT/'data/processed/dex_quote_ladder.csv')
    sells=ladder[ladder.side=='sell']
    check('direct sales never exceed available pool cash',(sells.output_units<month.usds_balance.iloc[-1]).all())
    api=pd.read_csv(ROOT/'data/processed/dex_aggregator_quotes.csv')
    check('all 36 live aggregator attempts eventually quoted',len(api)==36 and
          (api.status=='quoted_not_transaction_simulated').all())
    result={'status':'passed','checks':checks,'main_hourly_samples':int(year.main_pool_deployed.sum()),
            'secondary_hourly_samples':int(year.small_pool_deployed.sum()),
            'year_samples':len(year),'month_samples':len(month),'api_quotes':len(api)}
    (ROOT/'data/processed/dex_validation.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
