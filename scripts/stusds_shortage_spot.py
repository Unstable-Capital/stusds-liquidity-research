"""Recheck vault redemption and dated Curve exit prices outside the annual window."""
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.stusds_exit_pools_20261119 import MAIN, ST, WAD


def main():
    output=ROOT/"data/history/stusds-shortages-2026-11-19/spot_check.json"
    rpc=ResearchRpc()
    assert rpc.verify_chain()==1
    block=json.loads(output.read_text())["block"] if output.exists() else int(rpc.req("eth_blockNumber",[]),16)
    header=rpc.req("eth_getBlockByNumber",[hex(block),False])
    result=dict(block=block,block_hash=header["hash"],utc=datetime.fromtimestamp(int(header["timestamp"],16),timezone.utc).isoformat(),
                holder=MAIN, pool=MAIN, vault=ST)
    holder,withdraw,redeem,cash,assets=rpc.call_many([
        (ST,"balanceOf(address)",[MAIN],["uint256"]),(ST,"maxWithdraw(address)",[MAIN],["uint256"]),
        (ST,"maxRedeem(address)",[MAIN],["uint256"]),(MAIN,"balances(uint256)",[0],["uint256"]),
        (ST,"convertToAssets(uint256)",[WAD],["uint256"])],block=block)
    assert holder>0
    result.update(holder_shares=str(Decimal(holder)/WAD),actual_holder_max_withdraw_usds=str(Decimal(withdraw)/WAD),
                  actual_holder_max_redeem_shares=str(Decimal(redeem)/WAD),pool_usds_reserve=str(Decimal(cash)/WAD),
                  nav_usds_per_share=str(Decimal(assets)/WAD),sales=[])
    for size in (10_000,100_000,1_000_000):
        q=rpc.call(ST,"convertToShares(uint256)",[size*WAD],["uint256"],block)
        nav,received=rpc.call_many([(ST,"previewRedeem(uint256)",[q],["uint256"]),
                       (MAIN,"get_dy(int128,int128,uint256)",[1,0,q],["uint256"])],block=block)
        result["sales"].append(dict(target_nav_usds=size,stusds_shares=str(Decimal(q)/WAD),actual_nav_wei=str(nav),
                          curve_usds_received=str(Decimal(received)/WAD),recovery_pct=str(100*Decimal(received)/nav)))
    result["scope"]="Independent main Curve stUSDS to USDS get_dy reads, including pool fees, excluding gas and alternate routes."
    output.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
