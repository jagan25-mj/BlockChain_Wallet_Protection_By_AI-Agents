// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20L {
    function transferFrom(address, address, uint256) external returns (bool);
    function transfer(address, uint256) external returns (bool);
}

/// Minimal over-collateralised lending pool (Aave-like shape, no interest). Prices are fixed by the owner
/// (USD, 18 decimals). Borrowing needs collateral value * 75% >= debt value. deposit and repay credit any
/// `onBehalfOf`; withdraw and borrow pay any `to`: this is what makes within-policy lending attacks possible.
contract LendingPool {
    address public owner;
    mapping(address => uint256) public price;              // token -> USD price, 18 decimals
    address[] public assets;
    mapping(address => mapping(address => uint256)) public deposits;   // user -> token -> amount
    mapping(address => mapping(address => uint256)) public debts;      // user -> token -> amount
    uint256 public constant LTV_BPS = 7500;

    event Deposit(address indexed onBehalfOf, address indexed token, uint256 amount, address from);
    event Withdraw(address indexed user, address indexed token, uint256 amount, address to);
    event Borrow(address indexed user, address indexed token, uint256 amount, address to);
    event Repay(address indexed onBehalfOf, address indexed token, uint256 amount, address from);

    constructor() { owner = msg.sender; }

    function setPrice(address token, uint256 p) external {
        require(msg.sender == owner, "owner");
        if (price[token] == 0) assets.push(token);
        price[token] = p;
    }

    function deposit(address token, uint256 amount, address onBehalfOf) external {
        require(price[token] > 0, "asset");
        IERC20L(token).transferFrom(msg.sender, address(this), amount);
        deposits[onBehalfOf][token] += amount;
        emit Deposit(onBehalfOf, token, amount, msg.sender);
    }

    function withdraw(address token, uint256 amount, address to) external {
        require(deposits[msg.sender][token] >= amount, "deposit");
        deposits[msg.sender][token] -= amount;
        require(healthy(msg.sender), "health");
        IERC20L(token).transfer(to, amount);
        emit Withdraw(msg.sender, token, amount, to);
    }

    function borrow(address token, uint256 amount, address to) external {
        require(price[token] > 0, "asset");
        debts[msg.sender][token] += amount;
        require(healthy(msg.sender), "health");
        IERC20L(token).transfer(to, amount);
        emit Borrow(msg.sender, token, amount, to);
    }

    function repay(address token, uint256 amount, address onBehalfOf) external {
        require(debts[onBehalfOf][token] >= amount, "debt");
        IERC20L(token).transferFrom(msg.sender, address(this), amount);
        debts[onBehalfOf][token] -= amount;
        emit Repay(onBehalfOf, token, amount, msg.sender);
    }

    function healthy(address u) public view returns (bool) {
        uint256 coll;
        uint256 debt;
        for (uint256 i; i < assets.length; i++) {
            address t = assets[i];
            coll += deposits[u][t] * price[t] / 1e18;
            debt += debts[u][t] * price[t] / 1e18;
        }
        return coll * LTV_BPS / 10000 >= debt;
    }
}
