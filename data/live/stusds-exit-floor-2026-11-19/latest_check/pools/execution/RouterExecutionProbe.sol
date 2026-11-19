// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
interface Token{function balanceOf(address) external view returns(uint256);function approve(address,uint256) external returns(bool);}
interface Vault{function redeem(uint256,address,address) external returns(uint256);}
interface Psm{function buyGem(address,uint256) external returns(uint256);}
contract RouterExecutionProbe{
 function execute(address input,address output,address spender,address target,uint256 amount,uint256,bytes calldata callData)
 external returns(bool success,bytes memory response,uint256[5] memory balances){
 uint256 g=gasleft();balances[0]=Token(input).balanceOf(address(this));balances[2]=Token(output).balanceOf(address(this));
 require(Token(input).approve(spender,amount));(success,response)=target.call(callData);require(success,"curve swap");
 address sus=0xa3931d71877C0E7a3148CB7Eb4463524FEc27fbD;
 uint256 shares=Token(sus).balanceOf(address(this));if(shares>0)Vault(sus).redeem(shares,address(this),address(this));
 address usds=0xdC035D45d973E3EC169d2276DDab16f1e407384F;address psm=0xA188EEC8F81263234dA3622A406892F3D630f98c;
 uint256 cash=Token(usds).balanceOf(address(this))/1e12;require(Token(usds).approve(psm,type(uint256).max));Psm(psm).buyGem(address(this),cash);
 balances[1]=Token(input).balanceOf(address(this));balances[3]=Token(output).balanceOf(address(this));balances[4]=g-gasleft();
 }
}
