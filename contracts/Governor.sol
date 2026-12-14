// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// Minimal DAO: vote on proposals and delegate voting power.
contract Governor {
    mapping(uint256 => mapping(address => bool)) public hasVoted;
    mapping(uint256 => mapping(address => bool)) public voteOf; // true = for
    mapping(address => address) public delegates;

    event VoteCast(address indexed voter, uint256 indexed proposalId, bool support);
    event Delegated(address indexed from, address indexed to);

    function castVote(uint256 proposalId, bool support) external {
        hasVoted[proposalId][msg.sender] = true;
        voteOf[proposalId][msg.sender] = support;
        emit VoteCast(msg.sender, proposalId, support);
    }

    function delegate(address to) external {
        delegates[msg.sender] = to;
        emit Delegated(msg.sender, to);
    }
}
