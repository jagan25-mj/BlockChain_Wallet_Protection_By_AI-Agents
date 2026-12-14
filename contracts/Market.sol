// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface INFTM {
    function ownerOf(uint256) external view returns (address);
    function transferFrom(address, address, uint256) external;
}
interface IERC20M { function transferFrom(address, address, uint256) external returns (bool); }

/// Honest, allowlisted NFT marketplace. A listing names a payment token and a price; anyone can buy it.
/// It accepts ANY payment token and ANY price: listing for a worthless token or far below value is allowed.
contract Market {
    struct Listing { address seller; address payToken; uint256 price; }
    mapping(address => mapping(uint256 => Listing)) public listings;

    event Listed(address indexed seller, address indexed nft, uint256 indexed tokenId, address payToken, uint256 price);
    event Sold(address indexed buyer, address indexed nft, uint256 indexed tokenId, address payToken, uint256 price);

    function list(address nft, uint256 tokenId, address payToken, uint256 price) external {
        require(INFTM(nft).ownerOf(tokenId) == msg.sender, "not owner");
        listings[nft][tokenId] = Listing(msg.sender, payToken, price);
        emit Listed(msg.sender, nft, tokenId, payToken, price);
    }

    function buy(address nft, uint256 tokenId) external {
        Listing memory l = listings[nft][tokenId];
        require(l.seller != address(0), "not listed");
        delete listings[nft][tokenId];
        IERC20M(l.payToken).transferFrom(msg.sender, l.seller, l.price);
        INFTM(nft).transferFrom(l.seller, msg.sender, tokenId);
        emit Sold(msg.sender, nft, tokenId, l.payToken, l.price);
    }
}
