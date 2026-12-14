// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20R { function transferFrom(address, address, uint256) external returns (bool); }
interface IPool {
    function swapOut(address tokenIn, uint256 amountIn, address to) external returns (uint256);
}

/// An honest, allowlisted router. It accepts ANY pool address: this is what makes
/// "within-policy" attacks possible (allowed contract, attacker-chosen pool).
contract Router {
    function swap(address pool, address tokenIn, uint256 amountIn, uint256 minOut, address to)
        external returns (uint256 out)
    {
        IERC20R(tokenIn).transferFrom(msg.sender, pool, amountIn);
        out = IPool(pool).swapOut(tokenIn, amountIn, to);
        require(out >= minOut, "slippage");
    }
}
