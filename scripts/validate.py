"""Cross-check independent datasets, pinned chain identity, calculations and report links."""
import csv,json,math,re,sys
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import numpy as np
import pandas as pd
from common.research_rpc import ResearchRpc
from scripts.sky_depth import v2_out,POOL,SKY,USDS
from scripts.strategy_scenarios import pnl

checks=[]
def check(name,condition):
    if not condition:raise AssertionError(name)
    checks.append(name)

def main():
    snap=json.loads((ROOT/'data/snapshot.json').read_text());r=ResearchRpc();r.verify_chain()
    block=r.req('eth_getBlockByNumber',[hex(snap['block']),False])
    check('Pinned Ethereum block hash and timestamp',block['hash']==snap['block_hash'] and int(block['timestamp'],16)==snap['timestamp'])
    g=pd.read_csv(ROOT/'data/blocks.csv');y=pd.read_csv(ROOT/'data/blocks_1y.csv')
    check('721 monthly and 8761 annual hourly observations',len(g)==721 and len(y)==8761)
    check('Annual/monthly block grid overlap exact',g.equals(y.iloc[-721:].reset_index(drop=True)))
    check('Historical timestamps precede target and blocks strictly increase',bool((y.timestamp<=y.target_timestamp).all() and (y.block.diff().dropna()>0).all()))
    # Verify successor boundaries across the year, independently of grid generator.
    subset=y.iloc[::173]
    successors=r.batch([('eth_getBlockByNumber',[hex(int(n)+1),False]) for n in subset.block])
    check('Sampled successor block boundaries',all(b and int(b['timestamp'],16)>int(t) for b,t in zip(successors,subset.target_timestamp)))
    sky=pd.read_csv(ROOT/'data/processed/sky_hourly_1y.csv');dex=pd.read_csv(ROOT/'data/processed/dex_hourly_1y.csv');m=pd.read_csv(ROOT/'data/processed/morpho_hourly_1y.csv')
    check('Sky and Curve cover every annual timestamp',sky.block.equals(y.block) and dex.block.equals(y.block))
    check('Independent Sky/Curve NAV agreement',np.allclose(sky.nav_usds,dex.nav_usds_per_stusds,rtol=0,atol=1e-12))
    check('Sky assets equal shares times NAV',np.allclose(sky.total_assets_usds,sky.total_supply_stusds*sky.nav_usds,rtol=0,atol=1e-5))
    expected=np.maximum(sky.total_assets_usds-sky.debt_usds-sky.auction_due_usds,0)
    check('Global withdrawal capacity reconciles credit encumbrance',np.allclose(sky.withdrawable_usds,expected,rtol=0,atol=1e-5))
    health=pd.read_csv(ROOT/'data/processed/sky_credit_health_daily_1y.csv')
    check('Daily borrower inventories reconcile throughout the year',len(health)==366 and bool(health.inventory_debt_reconciliation_passed.all()))
    joined=health.merge(sky[['block','debt_usds']],on='block',suffixes=('_inventory','_aggregate'))
    check('Daily borrower debt equals independent aggregate reads',len(joined)==366 and np.allclose(joined.debt_usds_inventory,joined.debt_usds_aggregate,rtol=0,atol=1e-5))
    valuation=pd.read_csv(ROOT/'data/processed/sky_market_value_daily_1y.csv')
    positions=pd.read_csv(ROOT/'data/processed/sky_market_value_positions_daily_1y.csv')
    check('Expanded SKY valuation covers the same 366 daily borrower blocks',valuation.block.equals(health.block))
    check('SKY token value and pledged collateral use supply/quantity times contemporaneous pool price',
          np.allclose(valuation.sky_outstanding_market_value_usds,valuation.sky_total_supply*valuation.sky_pool_spot_usds,rtol=0,atol=1e-5)
          and np.allclose(valuation.debt_bearing_market_value_usds,valuation.debt_bearing_sky*valuation.sky_pool_spot_usds,rtol=0,atol=1e-5))
    aggregates=positions.groupby('block').agg(debt=('debt_usds','sum'),collateral=('sky_collateral','sum'),minimum_cr=('cr_at_pool_spot','min')).reset_index()
    check('Per-position debt, collateral and weakest CR reproduce every expanded daily aggregate',
          np.allclose(aggregates.debt,valuation.sky_debt_usds,rtol=0,atol=1e-5)
          and np.allclose(aggregates.collateral,valuation.debt_bearing_sky,rtol=0,atol=1e-4)
          and np.allclose(aggregates.minimum_cr,valuation.weakest_cr_market,rtol=0,atol=1e-12))
    check('Historical liquidation cushions use each date\'s required ratio',
          np.allclose(valuation.weakest_market_decline_to_required_pct,
                      100*(1-valuation.required_collateral_ratio/valuation.weakest_cr_market),rtol=0,atol=1e-10))
    fees=pd.read_csv(ROOT/'data/processed/curve_fee_analysis.csv')
    fee_summary=json.loads((ROOT/'data/processed/curve_fee_summary.json').read_text())
    check('Forty Curve fee decompositions reproduce deployed net quotes',len(fees)==40 and bool(fees.exact_get_dy_match.all()) and fee_summary['exact_quote_matches']==40)
    check('Directional Curve dynamic fees remain within configured base and maximum',
          bool(fees.effective_fee_pct.between(fee_summary['base_fee_pct'],fee_summary['maximum_fee_under_current_configuration_pct']).all()))
    f=fees.effective_fee_pct/100;before=fees.discount_before_fee_pct/100
    predicted=np.where(fees.side=='buy',1-(1-before)/(1-f),1-(1-before)*(1-f))
    check('NAV discount decomposition respects gross-output fee denominators in both directions',
          np.allclose(predicted,fees.discount_after_fee_pct/100,rtol=0,atol=1e-12))
    check('Five Morpho observations at every annual block',len(m)==5*len(y) and bool((m.groupby('block').size()==5).all()))
    check('Precreation Morpho financial data remains missing',bool(m.loc[~m.market_exists,['supply','borrow','borrow_apy']].isna().all().all()))
    exists=m[m.market_exists]
    check('Morpho cash equals virtually accrued supply less debt',np.allclose(exists.available_liquidity,exists.supply-exists.borrow,rtol=0,atol=1e-6))
    paired=m.merge(sky[['block','nav_usds','supply_apy']],on='block')
    check('Independent Morpho/Sky NAV agreement',np.allclose(paired.nav_usds_per_stusds,paired.nav_usds,rtol=0,atol=1e-12))
    check('Independent Morpho/Sky stUSDS rate agreement',np.allclose(paired.stusds_supply_apy,paired.supply_apy,rtol=0,atol=1e-12))
    check('Curve predeployment prices remain missing',bool(dex.loc[~dex.main_pool_deployed,'buy_10000_price_usds'].isna().all()))
    quoted=dex[dex.main_pool_deployed]
    check('Curve TVL reconciles cash plus shares at NAV',np.allclose(quoted.pool_tvl_usds_at_nav,quoted.usds_balance+quoted.stusds_balance*quoted.nav_usds_per_stusds,rtol=0,atol=1e-5))
    psm=pd.read_csv(ROOT/'data/processed/psm_hourly_1y.csv')
    check('PSM complete annual alignment',psm.block.equals(y.block))
    # Independent protocol periphery confirms our collateral sale formula.
    reserve=r.call(POOL,'getReserves()',[],['uint112','uint112','uint32'],block=snap['block'])
    router='0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D'
    for raw_amount in [10**18,10**24,10**26]:
        result=r.call(router,'getAmountsOut(uint256,address[])',[raw_amount,[SKY,USDS]],['uint256[]'],block=snap['block'])
        check(f'SKY V2 formula matches router for {raw_amount} atomic input',result is not None and result[-1]==v2_out(raw_amount,reserve[0],reserve[1]))
    check('Unlevered zero-rate zero-discount scenario preserves equity',pnl(100,100,0,0,0,30,0)==0)
    check('Five percent NAV loss at four-times gross costs twenty percent equity',math.isclose(pnl(100,400,300,0,0,30,0,.05),-.2,abs_tol=1e-12))
    check('Parametric exit discount is separate from accounting NAV',math.isclose(pnl(100,400,300,0,0,0,.02),-.08,abs_tol=1e-12))
    # Reject non-standard NaN/Infinity in processed JSON evidence.
    def invalid(value):raise ValueError(f'Nonstandard JSON constant {value}')
    for path in (ROOT/'data/processed').glob('*.json'):
        json.loads(path.read_text(),parse_constant=invalid)
    check('Processed JSON uses valid finite numbers or null',True)
    mv=json.loads((ROOT/'data/processed/morpho_verification.json').read_text())
    dv=json.loads((ROOT/'data/processed/dex_validation.json').read_text())
    check('Morpho deployed-model and inventory checks passed',mv['checks_passed'] and all(x['equal'] for x in mv['deployed_irm_comparisons']))
    check('DEX accounting and coverage validation passed',dv['status']=='passed')
    documents=[ROOT/'README.md',ROOT/'REPORT.md',*sorted((ROOT/'reports').glob('*.md'))]
    missing=[]
    for doc in documents:
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',doc.read_text()):
            target=target.split('#')[0].split(' "')[0]
            if not target or '://' in target or target.startswith('mailto:'):continue
            path=(doc.parent/target).resolve()
            if not path.exists() and path!=ROOT/'data/validation.json':missing.append(f'{doc.name}: {target}')
    check('All Markdown report image and local evidence links resolve: '+str(missing),not missing)
    for path in ROOT.rglob('*'):
        if path.is_file() and '.git' not in path.parts and '.venv' not in path.parts:
            check_name=None
            if path.stat().st_size>95_000_000:raise AssertionError('Oversized Git artifact: '+str(path.relative_to(ROOT)))
    check('All committed artifacts below GitHub single-file size limit',True)
    output=dict(status='passed',checked_at_utc=datetime.now(timezone.utc).isoformat(),snapshot_block=snap['block'],
                checks=checks,check_count=len(checks),additional_component_validation=['data/processed/morpho_verification.json','data/processed/dex_validation.json'],
                limitations='Checks validate calculations and provenance, not future liquidity, creditworthiness or a full trade bundle.')
    (ROOT/'data/validation.json').write_text(json.dumps(output,indent=2)+'\n')
    print(f'{len(checks)} validation checks passed')

if __name__=='__main__':main()
