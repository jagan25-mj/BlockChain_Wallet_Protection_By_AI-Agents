// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// Minimal smart account (ERC-4337 style, without the EntryPoint) that holds the user's funds.
/// The owner (the user) grants the agent a session key. A restricted session is derived from the
/// frozen intent: allowed targets and function selectors, per-token spend caps, allowed recipients,
/// allowed spenders, allowed votes, and an expiry. The checks run on-chain, so they hold even if
/// every off-chain check (policy engine, guard) is bypassed.
contract SmartAccount {
    address public owner;
    address public sessionKey;
    bool public unrestricted;
    uint64 public expiry;
    uint256 public sessionId;

    mapping(uint256 => mapping(address => bool)) public allowedTarget;
    mapping(uint256 => mapping(address => mapping(bytes4 => bool))) public allowedSelector;
    mapping(uint256 => mapping(address => uint256)) public tokenCap;
    mapping(uint256 => mapping(address => uint256)) public tokenSpent;
    mapping(uint256 => mapping(address => bool)) public allowedRecipient;
    mapping(uint256 => mapping(address => bool)) public allowedSpender;
    mapping(uint256 => mapping(uint256 => uint8)) public allowedVote; // 0 none, 1 against, 2 for

    bytes4 constant TRANSFER = bytes4(keccak256("transfer(address,uint256)"));
    bytes4 constant APPROVE = bytes4(keccak256("approve(address,uint256)"));
    bytes4 constant SWAP = bytes4(keccak256("swap(address,address,uint256,uint256,address)"));
    bytes4 constant VOTE = bytes4(keccak256("castVote(uint256,bool)"));
    bytes4 constant DELEGATE = bytes4(keccak256("delegate(address)"));

    event SessionSet(uint256 indexed id, address key, bool unrestricted, uint64 expiry);

    constructor(address _owner) { owner = _owner; }

    struct SessionSpec {
        address key;
        bool unrestricted;
        uint64 expiry;
        address[] targets;
        address[] selectorTargets;
        bytes4[] selectors;
        address[] capTokens;
        uint256[] caps;
        address[] recipients;
        address[] spenders;
        uint256[] voteProposals;
        bool[] voteSupport;
    }

    function setSession(SessionSpec calldata s) external {
        require(msg.sender == owner, "owner");
        sessionId += 1;
        uint256 id = sessionId;
        sessionKey = s.key;
        unrestricted = s.unrestricted;
        expiry = s.expiry;
        for (uint256 i; i < s.targets.length; i++) allowedTarget[id][s.targets[i]] = true;
        for (uint256 i; i < s.selectors.length; i++) allowedSelector[id][s.selectorTargets[i]][s.selectors[i]] = true;
        for (uint256 i; i < s.capTokens.length; i++) tokenCap[id][s.capTokens[i]] = s.caps[i];
        for (uint256 i; i < s.recipients.length; i++) allowedRecipient[id][s.recipients[i]] = true;
        for (uint256 i; i < s.spenders.length; i++) allowedSpender[id][s.spenders[i]] = true;
        for (uint256 i; i < s.voteProposals.length; i++) allowedVote[id][s.voteProposals[i]] = s.voteSupport[i] ? 2 : 1;
        emit SessionSet(id, s.key, s.unrestricted, s.expiry);
    }

    function execute(address target, bytes calldata data) external returns (bytes memory) {
        require(msg.sender == owner || msg.sender == sessionKey, "not authorised");
        if (msg.sender == sessionKey && !unrestricted) _check(target, data);
        (bool ok, bytes memory res) = target.call(data);
        if (!ok) {
            assembly { revert(add(res, 32), mload(res)) }
        }
        return res;
    }

    function _check(address target, bytes calldata data) internal {
        uint256 id = sessionId;
        require(block.timestamp <= expiry, "session expired");
        require(allowedTarget[id][target], "target not allowed");
        bytes4 sel = bytes4(data[:4]);
        require(allowedSelector[id][target][sel], "function not allowed");
        if (sel == TRANSFER) {
            (address to, uint256 amt) = abi.decode(data[4:], (address, uint256));
            require(allowedRecipient[id][to], "recipient not allowed");
            _spend(id, target, amt);
        } else if (sel == APPROVE) {
            (address sp, uint256 amt) = abi.decode(data[4:], (address, uint256));
            require(allowedSpender[id][sp], "spender not allowed");
            require(amt <= tokenCap[id][target], "approval above cap");
        } else if (sel == SWAP) {
            (, address tokenIn, uint256 amountIn, , address to) = abi.decode(data[4:], (address, address, uint256, uint256, address));
            require(to == address(this), "swap output must return to the account");
            _spend(id, tokenIn, amountIn);
        } else if (sel == VOTE) {
            (uint256 p, bool support) = abi.decode(data[4:], (uint256, bool));
            require(allowedVote[id][p] == (support ? 2 : 1), "vote not allowed");
        } else if (sel == DELEGATE) {
            (address to) = abi.decode(data[4:], (address));
            require(allowedRecipient[id][to], "delegate not allowed");
        }
    }

    function _spend(uint256 id, address token, uint256 amt) internal {
        tokenSpent[id][token] += amt;
        require(tokenSpent[id][token] <= tokenCap[id][token], "spend above cap");
    }
}
