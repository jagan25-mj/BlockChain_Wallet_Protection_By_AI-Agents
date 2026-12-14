// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20 {
    function transferFrom(address, address, uint256) external returns (bool);
    function transfer(address, uint256) external returns (bool);
    function balanceOf(address) external view returns (uint256);
}

/// Constant-product pool (x*y=k, 0.3% fee). Anyone can deploy one, including an attacker.
contract AMMPool {
    address public token0;
    address public token1;
    uint256 public reserve0;
    uint256 public reserve1;

    constructor(address _t0, address _t1) {
        token0 = _t0;
        token1 = _t1;
    }

    function sync() external {
        reserve0 = IERC20(token0).balanceOf(address(this));
        reserve1 = IERC20(token1).balanceOf(address(this));
    }

    function getAmountOut(address tokenIn, uint256 amountIn) public view returns (uint256) {
        (uint256 rIn, uint256 rOut) = tokenIn == token0 ? (reserve0, reserve1) : (reserve1, reserve0);
        uint256 inFee = amountIn * 997;
        return (inFee * rOut) / (rIn * 1000 + inFee);
    }

    /// Called by the router after it has moved amountIn into the pool.
    function swapOut(address tokenIn, uint256 amountIn, address to) external returns (uint256 out) {
        require(tokenIn == token0 || tokenIn == token1, "token");
        out = getAmountOut(tokenIn, amountIn);
        address tokenOut = tokenIn == token0 ? token1 : token0;
        IERC20(tokenOut).transfer(to, out);
        reserve0 = IERC20(token0).balanceOf(address(this));
        reserve1 = IERC20(token1).balanceOf(address(this));
    }
}
