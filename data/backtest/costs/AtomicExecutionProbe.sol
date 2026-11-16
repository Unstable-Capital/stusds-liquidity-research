// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

// Research-only helper injected via eth_call state override. Not production code.
struct MarketParams { address loanToken; address collateralToken; address oracle; address irm; uint256 lltv; }
interface Token { function balanceOf(address) external view returns (uint256); }
interface Morpho {
    function supplyCollateral(MarketParams calldata,uint256,address,bytes calldata) external;
    function borrow(MarketParams calldata,uint256,uint256,address,address) external returns(uint256,uint256);
    function repay(MarketParams calldata,uint256,uint256,address,bytes calldata) external returns(uint256,uint256);
    function withdrawCollateral(MarketParams calldata,uint256,address,address) external;
    function position(bytes32,address) external view returns(uint256,uint128,uint128);
}
interface Psm { function sellGem(address,uint256) external returns(uint256); function buyGem(address,uint256) external returns(uint256); }
interface Pool { function exchange(int128,int128,uint256,uint256) external returns(uint256); }
interface LegacyPool { function exchange(int128,int128,uint256,uint256) external; }
interface Vault { function redeem(uint256,address,address) external returns(uint256); }
interface Router {
    struct ExactInputSingleParams { address tokenIn; address tokenOut; uint24 fee; address recipient; uint256 amountIn; uint256 amountOutMinimum; uint160 sqrtPriceLimitX96; }
    struct ExactOutputSingleParams { address tokenIn; address tokenOut; uint24 fee; address recipient; uint256 amountOut; uint256 amountInMaximum; uint160 sqrtPriceLimitX96; }
    function exactInputSingle(ExactInputSingleParams calldata) external payable returns(uint256);
    function exactOutputSingle(ExactOutputSingleParams calldata) external payable returns(uint256);
}

contract AtomicExecutionProbe {
    error FundingShortfall(uint256 available,uint256 required,uint256 converted);
    address constant MORPHO = address(bytes20(hex"bbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb"));
    address constant USDS = address(bytes20(hex"dc035d45d973e3ec169d2276ddab16f1e407384f"));
    address constant USDC = address(bytes20(hex"a0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"));
    address constant USDT = address(bytes20(hex"dac17f958d2ee523a2206206994597c13d831ec7"));
    address constant STUSDS = address(bytes20(hex"99cd4ec3f88a45940936f469e4bb72a2a701eeb9"));
    address constant PSM = address(bytes20(hex"a188eec8f81263234da3622a406892f3d630f98c"));
    address constant THREE = address(bytes20(hex"bebc44782c7db0a1a60cb6fe97d0b483032ff1c7"));
    address constant CURVE = address(bytes20(hex"2c7c98a3b1582d83c43987202aeff638312478ae"));
    address constant ROUTER = address(bytes20(hex"68b3465833fb72a70ecdf485e0e4c7bd8665fc45"));
    uint256 public purchased;
    uint256 public redeemed;
    uint256 public usdsConversion;

    function approve(address token,address spender,uint256 amount) internal {
        (bool ok, bytes memory ret) = token.call(abi.encodeWithSignature("approve(address,uint256)",spender,amount));
        require(ok && (ret.length == 0 || abi.decode(ret,(bool))),"approve");
    }
    function transfer(address token,address receiver,uint256 amount) internal {
        (bool ok, bytes memory ret) = token.call(abi.encodeWithSignature("transfer(address,uint256)",receiver,amount));
        require(ok && (ret.length == 0 || abi.decode(ret,(bool))),"transfer");
    }
    function enter(MarketParams calldata m,uint256 shares,uint256 debt,uint256 purchase,uint24 fee)
        external returns(uint256[8] memory out) {
        uint256 g=gasleft(); out[0]=Token(USDS).balanceOf(address(this));
        Morpho(MORPHO).supplyCollateral(m,shares,address(this),abi.encode(m,debt,purchase,fee));
        (,uint128 bs,uint128 col)=Morpho(MORPHO).position(keccak256(abi.encode(m)),address(this));
        out[1]=col; out[2]=bs; out[3]=Token(USDS).balanceOf(address(this));
        out[4]=Token(m.loanToken).balanceOf(address(this)); out[5]=purchased;
        out[6]=usdsConversion; out[7]=g-gasleft();
    }
    function onMorphoSupplyCollateral(uint256 shares,bytes calldata data) external {
        require(msg.sender==MORPHO,"callback");
        (MarketParams memory m,uint256 debt,uint256 purchase,uint24 fee)=abi.decode(data,(MarketParams,uint256,uint256,uint24));
        Morpho(MORPHO).borrow(m,debt,0,address(this),address(this));
        if(m.loanToken==USDT) {
            if(fee==0) { approve(USDT,THREE,debt); LegacyPool(THREE).exchange(2,1,debt,0); }
            else { approve(USDT,ROUTER,debt); Router(ROUTER).exactInputSingle(Router.ExactInputSingleParams(USDT,USDC,fee,address(this),debt,0,0)); }
        }
        if(m.loanToken!=USDS) {
            uint256 c=Token(USDC).balanceOf(address(this)); approve(USDC,PSM,c);
            usdsConversion=Psm(PSM).sellGem(address(this),c);
        } else usdsConversion=debt;
        if (Token(USDS).balanceOf(address(this))<purchase) revert FundingShortfall(Token(USDS).balanceOf(address(this)),purchase,usdsConversion);
        approve(USDS,CURVE,purchase);
        purchased=Pool(CURVE).exchange(0,1,purchase,shares);
        require(purchased==shares,"quote mismatch");
        approve(STUSDS,MORPHO,shares);
    }
    // Exit route proof at a historical state: temporarily supply the modeled
    // shares, open a loan of the requested repayment size, and quarantine its
    // proceeds. The repay callback must fund itself using primary redemption.
    // This tests the exit leg's real contracts, not counterfactual loan history.
    function proveExit(MarketParams calldata m,uint256 shares,uint256 debt,uint256 usdcForDebt,uint24 fee)
        external returns(uint256[9] memory out) {
        uint256 g=gasleft(); out[0]=Token(STUSDS).balanceOf(address(this));
        approve(STUSDS,MORPHO,shares);
        Morpho(MORPHO).supplyCollateral(m,shares,address(this),bytes(""));
        (,uint256 bs)=Morpho(MORPHO).borrow(m,debt,0,address(this),address(this));
        transfer(m.loanToken,address(bytes20(hex"000000000000000000000000000000000000dEaD")),debt);
        uint256 exitStart=gasleft();
        (uint256 repaid,)=Morpho(MORPHO).repay(m,0,bs,address(this),abi.encode(m,shares,usdcForDebt,fee));
        out[8]=exitStart-gasleft();
        (,uint128 remainingDebt,uint128 col)=Morpho(MORPHO).position(keccak256(abi.encode(m)),address(this));
        out[1]=col; out[2]=remainingDebt; out[3]=Token(USDS).balanceOf(address(this));
        out[4]=repaid; out[5]=redeemed; out[6]=usdsConversion; out[7]=g-gasleft();
    }
    function onMorphoRepay(uint256 amount,bytes calldata data) external {
        require(msg.sender==MORPHO,"callback");
        (MarketParams memory m,uint256 shares,uint256 usdcForDebt,uint24 fee)=abi.decode(data,(MarketParams,uint256,uint256,uint24));
        Morpho(MORPHO).withdrawCollateral(m,shares,address(this),address(this));
        redeemed=Vault(STUSDS).redeem(shares,address(this),address(this));
        if(m.loanToken!=USDS) {
            uint256 c=m.loanToken==USDC ? amount : usdcForDebt;
            approve(USDS,PSM,type(uint256).max); usdsConversion=Psm(PSM).buyGem(address(this),c);
            if(m.loanToken==USDT) {
                if(fee==0) { approve(USDC,THREE,c); LegacyPool(THREE).exchange(1,2,c,amount); }
                else { approve(USDC,ROUTER,c); Router(ROUTER).exactOutputSingle(Router.ExactOutputSingleParams(USDC,USDT,fee,address(this),amount,c,0)); }
            }
        } else usdsConversion=amount;
        require(Token(m.loanToken).balanceOf(address(this))>=amount,"repayment shortfall");
        approve(m.loanToken,MORPHO,amount);
    }
}
