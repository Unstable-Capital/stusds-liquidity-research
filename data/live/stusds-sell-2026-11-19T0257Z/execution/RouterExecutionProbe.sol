// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
interface Token { function balanceOf(address) external view returns(uint256); }
contract RouterExecutionProbe {
    receive() external payable {}
    function execute(address input,address output,address spender,address target,
                     uint256 amount,uint256 value,bytes calldata callData)
        external returns(bool success,bytes memory response,uint256[5] memory balances) {
        balances[0]=Token(input).balanceOf(address(this));
        balances[2]=Token(output).balanceOf(address(this));
        (bool approved,bytes memory ret)=input.call(abi.encodeWithSignature("approve(address,uint256)",spender,amount));
        require(approved && (ret.length==0 || abi.decode(ret,(bool))),"approval failed");
        uint256 g=gasleft();
        (success,response)=target.call{value:value}(callData);
        balances[4]=g-gasleft();
        balances[1]=Token(input).balanceOf(address(this));
        balances[3]=Token(output).balanceOf(address(this));
    }
}
