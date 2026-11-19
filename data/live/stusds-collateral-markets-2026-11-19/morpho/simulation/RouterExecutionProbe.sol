// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
struct Params {address loanToken;address collateralToken;address oracle;address irm;uint256 lltv;}
interface Token {function balanceOf(address) external view returns(uint256);function approve(address,uint256) external returns(bool);}
interface Blue {
 function supplyCollateral(Params memory,uint256,address,bytes memory) external;
 function borrow(Params memory,uint256,uint256,address,address) external returns(uint256,uint256);
 function position(bytes32,address) external view returns(uint256,uint128,uint128);
 function market(bytes32) external view returns(uint128,uint128,uint128,uint128,uint128,uint128);
}
contract RouterExecutionProbe {
 function execute(address blue,Params calldata p,uint256 collateral,uint256 assets)
  external returns(bool success,bytes memory response,uint256[8] memory values) {
  bytes32 id=keccak256(abi.encode(p));
  values[0]=Token(p.loanToken).balanceOf(address(this));
  require(Token(p.collateralToken).approve(blue,collateral),"approve");
  Blue(blue).supplyCollateral(p,collateral,address(this),"");
  uint256 g=gasleft();
  (success,response)=blue.call(abi.encodeCall(Blue.borrow,(p,assets,0,address(this),address(this))));
  values[7]=g-gasleft();
  values[1]=Token(p.loanToken).balanceOf(address(this));
  (,uint128 debtShares,uint128 coll)=Blue(blue).position(id,address(this));
  values[2]=debtShares;values[3]=coll;
  (uint128 s,,uint128 b,,uint128 updated,)=Blue(blue).market(id);
  values[4]=s;values[5]=b;values[6]=updated;
 }
}
