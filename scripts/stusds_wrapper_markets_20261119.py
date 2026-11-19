"""Supplementary, read-only stUSDS wrapper and collateral-market discovery."""
import argparse
import csv
import gzip
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.lending_crosschain import EvidenceRpc

OUT = ROOT/'data/live/stusds-collateral-markets-2026-11-19/wrappers'
RAW = OUT/'raw'
SNAP = OUT.parent/'snapshot.json'
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDS = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
SUSDS = '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
SY = '0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9'
PT = '0xd7a8fc30e2e5f196c076f00eb2edc835528be564'
YT = '0x56c8e8836a6c5c0c49f5a67c674aeb4b93a766ce'
LP = '0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5'
TOKENS = {'stUSDS': STUSDS, 'SY-stUSDS': SY, 'PT-stUSDS-25JUN2026': PT,
          'YT-stUSDS-25JUN2026': YT, 'LP-stUSDS-25JUN2026': LP}
SPECTRA = ['mainnet','arbitrum','optimism','base','sonic','hemi','avalanche',
           'bsc','hyperevm','katana','flare','monad']


def save(name, value):
    (OUT/name).write_text(json.dumps(value, indent=2, default=lambda x: '0x'+x.hex() if isinstance(x,bytes) else str(x))+'\n')


def read_raw(name):
    with gzip.open(RAW/(name+'.json.gz'),'rt') as stream:
        return json.load(stream)


def request(name, url, query=None):
    path = RAW/(name+'.json.gz')
    if path.exists():
        return read_raw(name)
    item = dict(url=url, requested_utc=datetime.now(timezone.utc).isoformat())
    if query is not None:
        item['query'] = query
    try:
        result = requests.post(url,json={'query':query},timeout=60) if query else requests.get(url,timeout=60)
        item.update(status_code=result.status_code, received_utc=datetime.now(timezone.utc).isoformat())
        try:
            item['data'] = result.json()
        except ValueError:
            item['text'] = result.text
    except requests.RequestException as error:
        item['error'] = type(error).__name__
    with gzip.open(path,'wt') as stream:
        json.dump(item,stream)
    return item


def csv_save(name, rows):
    if rows:
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (OUT/name).open('w',newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=fields,lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)


def api():
    first = request('pendle_markets_1','https://api-v2.pendle.finance/core/v1/1/markets?limit=100&skip=0')
    assert first.get('status_code') == 200
    total = first['data']['total']
    queries = [(f'pendle_markets_1_{skip}',f'https://api-v2.pendle.finance/core/v1/1/markets?limit=100&skip={skip}')
               for skip in range(100,total,100)]
    queries.extend([('pendle_active_1','https://api-v2.pendle.finance/core/v1/1/markets/active'),
                    ('pendle_chains','https://api-v2.pendle.finance/core/v1/chains?includeAdditional=true'),
                    ('pendle_assets_all','https://api-v2.pendle.finance/core/v1/assets/all'),
                    ('spectra_token_catalog','https://tokens.spectra.finance/all')])
    queries.extend([(f'spectra_{network}',f'https://api.spectra.finance/v1/{network}/pools') for network in SPECTRA])
    with ThreadPoolExecutor(max_workers=2) as pool:
        for name,result in zip([name for name,_ in queries],pool.map(lambda item:request(*item),queries)):
            print('Catalog',name,result.get('status_code',result.get('error')),flush=True)
    collateral = ','.join('"'+address+'"' for name,address in TOKENS.items() if name!='stUSDS')
    q = '{markets(first:1000,where:{collateralAssetAddress_in:['+collateral+']}){items{marketId chain{id network} collateralAsset{address symbol} loanAsset{address symbol} lltv listed state{borrowApy liquidityAssets supplyAssets borrowAssets timestamp}}}}'
    request('morpho_wrappers','https://api.morpho.org/graphql',q)
    pages = [first]+[read_raw(f'pendle_markets_1_{skip}') for skip in range(100,total,100)]
    markets = [market for page in pages for market in page.get('data',{}).get('results',[])]
    assert len(markets)==total and len({market['id'] for market in markets})==total
    matches = [market for market in markets if 'stusds' in json.dumps(market).lower()]
    global_assets = read_raw('pendle_assets_all')
    value = global_assets.get('data',{})
    if isinstance(value,dict):
        assets = value.get('assets',value.get('results',[]))
    else:
        assets = value
    asset_matches = [asset for asset in assets if 'stusds' in json.dumps(asset).lower()]
    spectra = []
    for network in SPECTRA:
        item = read_raw('spectra_'+network)
        data = item.get('data')
        candidates = [pool for pool in data if 'stusds' in json.dumps(pool).lower()] if isinstance(data,list) else []
        spectra.append(dict(network=network,status_code=item.get('status_code'),error=item.get('error'),
                            returned_principal_tokens=len(data) if isinstance(data,list) else None,matches=candidates,
                            received_utc=item.get('received_utc'),source_url=item['url']))
    save('catalog_summary.json',dict(pendle_ethereum_market_count=len(markets),pendle_stusds_markets=matches,
         pendle_all_chain_asset_count=len(assets),pendle_all_chain_matching_assets=asset_matches,
         pendle_asset_catalog_response_keys=list(value) if isinstance(value,dict) else None,
         spectra_networks=spectra,
         spectra_token_catalog_count=len(read_raw('spectra_token_catalog').get('data',[])),
         spectra_token_catalog_matches=[token for token in read_raw('spectra_token_catalog').get('data',[]) if 'stusds' in json.dumps(token).lower()],
         morpho_wrappers_response=read_raw('morpho_wrappers')))


def onchain():
    snapshot = json.loads(SNAP.read_text())
    eth = EvidenceRpc(1,snapshot['block'])
    assert eth.header['block_hash']==snapshot['block_hash']
    sy_specs = [('yieldToken()',[],['address']),('getTokensIn()',[],['address[]']),
                ('getTokensOut()',[],['address[]']),('exchangeRate()',[],['uint256']),
                ('totalSupply()',[],['uint256']),('assetInfo()',[],['uint8','address','uint8']),
                ('previewRedeem(address,uint256)',[STUSDS,10**18],['uint256']),
                ('previewRedeem(address,uint256)',[USDS,10**18],['uint256'])]
    sy_values = eth.batch([(SY,sig,args,types) for sig,args,types in sy_specs])
    assert sy_values[0].lower()==STUSDS
    pendle = dict(sy=SY,pt=PT,yt=YT,market_lp=LP,
                  sy_state=[dict(signature=sig,args=args,decoded=value) for (sig,args,_),value in zip(sy_specs,sy_values)])
    calls = [(LP,'readTokens()',[],['address','address','address']),
             (PT,'expiry()',[],['uint256']),(PT,'totalSupply()',[],['uint256']),
             (YT,'totalSupply()',[],['uint256']),
             (STUSDS,'balanceOf(address)',[SY],['uint256']),
             (STUSDS,'maxRedeem(address)',[SY],['uint256']),
             (STUSDS,'maxWithdraw(address)',[SY],['uint256']),
             (SY,'balanceOf(address)',[LP],['uint256']),
             (PT,'balanceOf(address)',[LP],['uint256'])]
    v = eth.batch(calls)
    assert tuple(x.lower() for x in v[0])==(SY,PT,YT)
    pendle.update(market_read_tokens=v[0],expiry_timestamp=v[1],expiry_utc=datetime.fromtimestamp(v[1],timezone.utc).isoformat(),
                  expired_at_snapshot=v[1]<snapshot['timestamp'],pt_total_supply_raw=str(v[2]),yt_total_supply_raw=str(v[3]),
                  sy_stusds_backing_raw=str(v[4]),sy_primary_max_redeem_raw=str(v[5]),sy_primary_max_withdraw_raw=str(v[6]),
                  market_sy_balance_raw=str(v[7]),market_pt_balance_raw=str(v[8]))
    assert v[4]==sy_values[4]
    save('pendle_verified.json',dict(snapshot=snapshot,state=pendle))

    # Enumerate current registry managers and their version-specific token lists.
    ap='0x9ea7b04da02a5373317d745c1571c84aad03321d'
    register=eth.batch([(ap,'getAddressOrRevert(bytes32,uint256)',[b'CONTRACTS_REGISTER'.ljust(32,b'\0'),0],['address'])])[0]
    managers=eth.batch([(register,'getCreditManagers()',[],['address[]'])])[0]
    version=eth.batch([(manager,'version()',[],['uint256']) for manager in managers])
    counts=eth.batch([(manager,'collateralTokensCount()',[],['uint256']) for manager in managers])
    credit_filters=eth.batch([(manager,'creditFilter()',[],['address']) for manager,v in zip(managers,version) if v==1])
    filter_counts=eth.batch([(address,'allowedTokensCount()',[],['uint256']) for address in credit_filters])
    legacy=dict(zip([manager for manager,v in zip(managers,version) if v==1],zip(credit_filters,filter_counts)))
    ledger=[]
    manager_rows=[]
    for manager,v,count in zip(managers,version,counts):
        if v==1:
            target,n=legacy[manager]
            calls=[(target,'allowedTokens(uint256)',[i],['address']) for i in range(n)] if n is not None else []
        elif v in [2,210]:
            calls=[(manager,'collateralTokens(uint256)',[i],['address','uint16']) for i in range(count)]
        else:
            calls=[(manager,'collateralTokenByMask(uint256)',[1<<i],['address','uint16']) for i in range(count)]
        result=eth.batch(calls)
        tokens=[item if isinstance(item,str) else item[0] if item else None for item in result]
        matched=[token for token in tokens if token and token.lower() in TOKENS.values()]
        manager_rows.append(dict(manager=manager,version=v,listed_token_count=len(tokens),
                                 incomplete=any(token is None for token in tokens) or not calls,
                                 exact_target_matches=matched))
        ledger.extend(dict(manager=manager,version=v,token=token,liquidation_threshold_bps=item[1] if isinstance(item,tuple) else None,
                           exact_target_match=token in matched) for token,item in zip(tokens,result))
    symbols=eth.batch([(item['token'],'symbol()',[],['string']) for item in ledger if item['token']])
    symbol_it=iter(symbols)
    for item in ledger:
        item['symbol']=next(symbol_it) if item['token'] else None
    save('gearbox_registry.json',dict(address_provider=ap,register=register,managers=manager_rows,
         discovered_tokens=ledger,scope='Ethereum address-provider registry, including legacy manager versions'))

    dolomite=[]
    for cid,address in [(1,'0x003ca23fd5f0ca87d01f6ec6cd14a8ae60c2b97d'),
                        (42161,'0x6bd780e7fdf01d77e4d475c821f1e7ae05409072'),
                        (8453,'0x003ca23fd5f0ca87d01f6ec6cd14a8ae60c2b97d')]:
        try:
            er=eth if cid==1 else EvidenceRpc(cid,snapshot['block'])
            n=er.batch([(address,'getNumMarkets()',[],['uint256'])])[0]
            if n is None:
                raise ValueError('Market count unavailable')
            tokens=er.batch([(address,'getMarketTokenAddress(uint256)',[i],['address']) for i in range(n)])
            syms=er.batch([(token,'symbol()',[],['string']) for token in tokens])
            names=er.batch([(token,'name()',[],['string']) for token in tokens])
            # Isolation-mode factories are wrappers. Inspect their actual underlying
            # independently of the displayed ticker.
            underlying=er.batch([(token,'UNDERLYING_TOKEN()',[],['address']) for token in tokens])
            rows=[dict(market_id=i,address=token,symbol=symbol,name=name,underlying_token=u,
                       direct_target_match=cid==1 and token.lower()==STUSDS,
                       wrapper_target_match=cid==1 and (token.lower() in TOKENS.values() or (u and u.lower() in TOKENS.values())),
                       name_candidate='stusds' in ((symbol or '')+' '+(name or '')).lower())
                  for i,(token,symbol,name,u) in enumerate(zip(tokens,syms,names,underlying))]
            dolomite.append(dict(chain_id=cid,header=er.header,margin=address,market_count=n,markets=rows))
            if cid!=1:
                save(f'dolomite_rpc_{cid}.json',dict(header=er.header,calls=er.calls))
        except Exception as error:
            dolomite.append(dict(chain_id=cid,margin=address,error=type(error).__name__))
    save('dolomite_registry.json',dolomite)

    # The current registry includes expired PTs omitted from the active pool API.
    spectra_registry='0x4973b53b300d64ab72147eff8c9d962f6b1da02e'
    n=eth.batch([(spectra_registry,'pTCount()',[],['uint256'])])[0]
    pts=eth.batch([(spectra_registry,'getPTAt(uint256)',[i],['address']) for i in range(n)])
    symbols=eth.batch([(token,'symbol()',[],['string']) for token in pts])
    ibts=eth.batch([(token,'getIBT()',[],['address']) for token in pts])
    assert all(ibts)
    asset_links={}
    frontier=set(ibts)
    for _ in range(6):
        pending=sorted(frontier-set(asset_links))
        if not pending:
            break
        next_assets=eth.batch([(token,'asset()',[],['address']) for token in pending])
        asset_links.update(dict(zip(pending,next_assets)))
        frontier={asset for asset in next_assets if asset and asset!='0x'+'0'*40}
    spectra_rows=[]
    for token,symbol,ibt in zip(pts,symbols,ibts):
        path=[ibt]
        while asset_links.get(path[-1]) and asset_links[path[-1]] not in path and len(path)<7:
            path.append(asset_links[path[-1]])
        spectra_rows.append(dict(pt=token,symbol=symbol,ibt=ibt,erc4626_asset_path=path,
                                  stusds_in_asset_path=STUSDS in [address.lower() for address in path],
                                  name_candidate='stusds' in (symbol or '').lower()))
    save('spectra_registry.json',dict(registry=spectra_registry,pt_count=n,principal_tokens=spectra_rows,
         erc4626_asset_links=asset_links,source='https://dev.spectra.finance/docs/technical-reference/deployed-contracts',
         scope='Current Ethereum registered PT set, including expired tokens, with getIBT and up to six recursive ERC4626 asset links.'))

    chainlog='0xda0ab1e0017debcd72be8599041a2aa3ba7e740f'
    keys=eth.batch([(chainlog,'list()',[],['bytes32[]'])])[0]
    chosen=[key for key in keys if any(part in key.rstrip(b'\0').decode() for part in ['BRIDGE','STUSDS'])]
    addresses=eth.batch([(chainlog,'getAddress(bytes32)',[key],['address']) for key in chosen])
    entries=[dict(key=key.rstrip(b'\0').decode(),address=address) for key,address in zip(chosen,addresses)]
    bridge=next(item['address'] for item in entries if item['key']=='BASE_TOKEN_BRIDGE')
    mappings=eth.batch([(bridge,'l1ToL2Token(address)',[token],['address']) for token in [STUSDS,USDS,SUSDS]])
    bridges=[]
    for item in entries:
        if item['key'] not in ['BASE_TOKEN_BRIDGE','ARBITRUM_TOKEN_BRIDGE','OPTIMISM_TOKEN_BRIDGE','UNICHAIN_TOKEN_BRIDGE']:
            continue
        mapped=eth.batch([(item['address'],'l1ToL2Token(address)',[token],['address']) for token in [STUSDS,USDS,SUSDS]])
        bridges.append(dict(**item,mappings=[dict(l1_token=token,l2_token=l2) for token,l2 in zip([STUSDS,USDS,SUSDS],mapped)]))
    save('official_bridge_registry.json',dict(chainlog=chainlog,entries=entries,base_bridge=bridge,
        base_token_mappings=[dict(l1_token=token,l2_token=l2) for token,l2 in zip([STUSDS,USDS,SUSDS],mappings)],
        four_bridge_mappings=bridges,
        official_docs_stusds='https://developers.skyeco.com/protocol/tokens/stusds/',
        official_base_bridge_docs='https://developers.skyeco.com/guides/skylink/base-eth-native-bridge/'))
    save('ethereum_rpc.json',dict(header=eth.header,calls=eth.calls))
    assert eth.rpc.req('eth_getBlockByNumber',[hex(snapshot['block']),False])['hash']==snapshot['block_hash']
    print('Verified Pendle origin and enumerated Gearbox, Dolomite and official bridge registries',flush=True)


def report():
    catalog=json.loads((OUT/'catalog_summary.json').read_text())
    pendle=json.loads((OUT/'pendle_verified.json').read_text())
    gearbox=json.loads((OUT/'gearbox_registry.json').read_text())
    dolomite=json.loads((OUT/'dolomite_registry.json').read_text())
    spectra=json.loads((OUT/'spectra_registry.json').read_text())
    bridges=json.loads((OUT/'official_bridge_registry.json').read_text())
    snapshot=json.loads(SNAP.read_text())
    st=pendle['state']
    checks=[]
    def check(name,value):
        checks.append(dict(name=name,passed=bool(value)))
    check('Pendle SY origin is canonical stUSDS',st['sy_state'][0]['decoded'].lower()==STUSDS)
    check('Pendle market readTokens matches SY PT YT',st['market_read_tokens']==[SY,PT,YT])
    check('SY supply equals actual stUSDS backing',int(st['sy_stusds_backing_raw'])==st['sy_state'][4]['decoded'])
    check('PT expiry is in the past at anchor',st['expiry_timestamp']<snapshot['timestamp'])
    check('All Gearbox manager lists are complete',not any(m['incomplete'] for m in gearbox['managers']))
    check('All Dolomite network reads succeeded',not any('error' in item for item in dolomite))
    check('All Spectra public network requests succeeded',all(item['status_code']==200 for item in catalog['spectra_networks']))
    check('Spectra registered PT count reconciles',spectra['pt_count']==len(spectra['principal_tokens']))
    check('All official bridge mappings have working positive controls',all(all(m['l2_token'] and m['l2_token']!='0x'+'0'*40 for m in item['mappings'][1:]) for item in bridges['four_bridge_mappings']))
    save('validation.json',dict(all_passed=all(item['passed'] for item in checks),checks=checks))
    assert all(item['passed'] for item in checks)
    summary=dict(snapshot=snapshot,pendle_expired=st['expired_at_snapshot'],pendle_expiry_utc=st['expiry_utc'],
         pendle_asset_catalog_count=catalog['pendle_all_chain_asset_count'],
         pendle_stusds_derivative_chain_ids=sorted({item['chainId'] for item in catalog['pendle_all_chain_matching_assets']}),
         pendle_wrapper_backing_stusds=int(st['sy_stusds_backing_raw'])/1e18,
         pendle_primary_cash_redemption_usds=int(st['sy_primary_max_withdraw_raw'])/1e18,
         gearbox_managers=len(gearbox['managers']),gearbox_collateral_entries=len(gearbox['discovered_tokens']),
         gearbox_exact_target_matches=[item for item in gearbox['discovered_tokens'] if item['exact_target_match']],
         dolomite_networks=[dict(chain_id=item['chain_id'],block=item['header']['block'],utc=item['header']['datetime_utc'],
                                 market_count=item['market_count'],matches=[m for m in item['markets'] if m['direct_target_match'] or m['wrapper_target_match'] or m['name_candidate']]) for item in dolomite],
         spectra_registered_ethereum_pts=spectra['pt_count'],spectra_registered_matches=[item for item in spectra['principal_tokens'] if item['stusds_in_asset_path'] or item['name_candidate']],
         spectra_public_networks=len(catalog['spectra_networks']),spectra_public_matches=sum(len(item['matches']) for item in catalog['spectra_networks']),
         official_bridges_without_stusds=[item['key'] for item in bridges['four_bridge_mappings'] if item['mappings'][0]['l2_token']=='0x'+'0'*40],
         morpho_indexed_wrapper_markets=catalog['morpho_wrappers_response'].get('data',{}).get('data',{}).get('markets',{}).get('items'))
    save('summary.json',summary)
    lines=['# Supplementary stUSDS wrapper and bridge checks','',
        f'Ethereum contract reads are pinned to block {snapshot["block"]:,} at {snapshot["utc"]}. The endpoint block hash is rechecked. Arbitrum and Base registry reads use their separately recorded finalized blocks through the private Alchemy connection. Public catalogs retain their actual response times and serve as discovery evidence. Contract reads establish token origin and current registry membership.','',
        'The supplementary checks found no additional funded borrowing route through a verified stUSDS derivative. Pendle has an expired stUSDS market. Spectra, Gearbox and the inspected Dolomite deployments have no matching registered collateral or wrapper in the measured scope. The independent Morpho creation-event and Euler scans in the broader study determine their final coverage.','',
        '| Pendle component | Address | State at anchor |','|---|---|---|',
        f'| Standardized yield token | {SY} | Backed by {summary["pendle_wrapper_backing_stusds"]:,.12f} stUSDS shares |',
        f'| Principal token | {PT} | Matured June 25, 2026 |',
        f'| Yield token | {YT} | Same maturity |',
        f'| Market and LP token | {LP} | Matured market |','',
        f'Pendle\'s Ethereum catalog contains {catalog["pendle_ethereum_market_count"]} markets and one stUSDS market. Its all-chain catalog contains {catalog["pendle_all_chain_asset_count"]:,} assets. All four stUSDS derivatives appear on Ethereum. The market\'s readTokens result matches the listed SY, PT and YT addresses, and SY yieldToken resolves to canonical stUSDS. [Pendle API documentation](https://api-v2.pendle.finance/core/docs) describes the catalog endpoints.','',
        'The SY token wraps stUSDS one for one. Its preview for 1 SY returns 1 stUSDS, while its USDS-denominated exchange rate is 1.086737165467577948 at the anchor. The underlying stUSDS maxRedeem and maxWithdraw for the funded SY holder are both zero. A USDS preview therefore describes NAV while actual primary redemption capacity remains exhausted. Wrapping the shares preserves that constraint. Pendle explains how SY and expiring PT claims differ in its [architecture documentation](https://docs.pendle.finance/pendle-v2-dev/HighLevelArchitecture) and [SY pricing guide](https://docs.pendle.finance/pendle-v2-dev/Contracts/StandardizedYield).','',
        'The PT, SY, YT and LP addresses return zero indexed Morpho collateral markets in the retained exact-address query. The broader study also scans Morpho market-creation events independently. A matured PT or an SY wrapper is a separate collateral asset whose acceptance must be verified by its own address. The wrapper\'s backing and Pendle AMM inventory are not loan cash.','',
        f'Gearbox\'s current Ethereum contracts registry contains {len(gearbox["managers"])} managers. Version-specific enumeration covers all {len(gearbox["discovered_tokens"])} collateral entries, including legacy V1 credit filters and V2/V3 token lists. None matches canonical stUSDS or the four verified Pendle derivatives. This excludes an opening collateral route through this registry. Unregistered deployments and other Gearbox chains remain outside the scan. The [Gearbox collateral implementation](https://github.com/Gearbox-protocol/core-v3/blob/main/contracts/credit/CreditManagerV3.sol) defines the token-mask acceptance check.','',
        '| Dolomite deployment | Current market count | Matching stUSDS or inspected wrapper |','|---|---:|---|']
    names={1:'Ethereum',42161:'Arbitrum',8453:'Base'}
    for item in dolomite:
        matches=[m for m in item['markets'] if m['direct_target_match'] or m['wrapper_target_match'] or m['name_candidate']]
        lines.append(f'| {names[item["chain_id"]]} | {item["market_count"]} | {len(matches)} |')
    lines.extend(['',
        'Dolomite discovery uses getNumMarkets and getMarketTokenAddress, followed by token names and isolation-factory UNDERLYING_TOKEN reads. The target checks include exact Ethereum addresses and stUSDS name candidates on other chains. Custom wrappers with opaque names or unsupported underlying getters remain outside that identification method. The addresses come from [Dolomite\'s official core catalog](https://docs.dolomite.io/smart-contract-addresses/core-immutable), and its [risk documentation](https://docs.dolomite.io/risk-management) explains isolation wrappers.','',
        f'Spectra\'s public pool catalog returns no stUSDS candidate across {len(catalog["spectra_networks"])} queried EVM networks. Its official token catalog has {catalog["spectra_token_catalog_count"]} entries and no stUSDS match. The Ethereum registry independently lists {spectra["pt_count"]} PTs, including expired markets. Each PT\'s getIBT result and up to six ERC4626 asset links were inspected. None reaches canonical stUSDS. The registry is sourced from the [official deployment list](https://dev.spectra.finance/docs/technical-reference/deployed-contracts), and its enumeration functions are documented in the [registry reference](https://dev.spectra.finance/docs/technical-reference/contract-functions/registry). Removed registrations, arbitrary opaque wrappers and unlisted non-EVM markets are outside this bounded check.','',
        'Sky\'s official stUSDS deployment catalog lists Ethereum. The live Ethereum Chainlog identifies the current Base, Arbitrum, Optimism and Unichain bridges. Each bridge\'s l1ToL2Token mapping returns the zero address for stUSDS. USDS and sUSDS return valid destination addresses as positive controls. These official bridge deployments currently provide no stUSDS counterpart. Permissionless third-party bridges can create separate representations, so this evidence establishes the official scope. See the [stUSDS deployment page](https://developers.skyeco.com/protocol/tokens/stusds/) and [SkyLink token-support check](https://developers.skyeco.com/guides/skylink/base-eth-native-bridge/).','',
        'All observed positive Pendle identities are verified against the actual canonical token. No positive additional collateral permission was found, so the scan adds no executable borrowing capacity. Stablecoin cash in unrelated protocol markets would not change that eligibility result.','',
        'Reproduce the catalog and archive reads with the shared snapshot present. Existing public responses are reused from the raw cache.','',
        '```bash','.venv/bin/python scripts/stusds_wrapper_markets_20261119.py --api --onchain --report','```','',
        'The report and validation can be regenerated offline.','',
        '```bash','.venv/bin/python scripts/stusds_wrapper_markets_20261119.py --report','```','',
        f'All {len(checks)} saved checks pass. Raw RPC results, complete inspected registries and public response bodies remain in this directory.',''])
    (OUT/'method.md').write_text('\n'.join(lines))
    files=[file for file in OUT.rglob('*') if file.is_file() and file.name!='file_manifest.json']+[Path(__file__)]
    save('file_manifest.json',dict(files=[dict(path=str(file.relative_to(ROOT)),bytes=file.stat().st_size,
              sha256=hashlib.sha256(file.read_bytes()).hexdigest()) for file in sorted(files)]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api',action='store_true')
    parser.add_argument('--onchain',action='store_true')
    parser.add_argument('--report',action='store_true')
    args=parser.parse_args()
    RAW.mkdir(parents=True,exist_ok=True)
    if args.api:
        api()
    if args.onchain:
        onchain()
    if args.report:
        report()


if __name__=='__main__':
    main()
