// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC721} from "@openzeppelin/contracts/token/ERC721/ERC721.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";

/// @notice Non-transferable event tickets; payment settlement occurs off-chain.
contract WinterTicket is ERC721, AccessControl, Pausable {
    bytes32 public constant ISSUER_ROLE = keccak256("ISSUER_ROLE");
    bytes32 public constant CHECKIN_ROLE = keccak256("CHECKIN_ROLE");
    uint256 public immutable maxSupply;
    uint256 public issued;
    string private baseMetadataURI;
    mapping(uint256 => bool) public checkedIn;
    mapping(bytes32 => bool) public processedOrders;

    event TicketIssued(uint256 indexed tokenId, address indexed attendee, bytes32 indexed orderHash);
    event TicketCheckedIn(uint256 indexed tokenId, address indexed operator);

    constructor(address admin, uint256 capacity, string memory metadataURI)
        ERC721("Winter 2026 Ticket", "WINT26")
    {
        require(admin != address(0) && capacity > 0, "Invalid setup");
        maxSupply = capacity;
        baseMetadataURI = metadataURI;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(ISSUER_ROLE, admin);
        _grantRole(CHECKIN_ROLE, admin);
    }

    function issue(address attendee, bytes32 orderHash) external onlyRole(ISSUER_ROLE) whenNotPaused returns (uint256) {
        require(attendee != address(0), "Invalid attendee");
        require(orderHash != bytes32(0) && !processedOrders[orderHash], "Duplicate order");
        require(issued < maxSupply, "Sold out");
        processedOrders[orderHash] = true;
        uint256 tokenId = ++issued;
        _safeMint(attendee, tokenId);
        emit TicketIssued(tokenId, attendee, orderHash);
        return tokenId;
    }

    function checkIn(uint256 tokenId) external onlyRole(CHECKIN_ROLE) whenNotPaused {
        _requireOwned(tokenId);
        require(!checkedIn[tokenId], "Already checked in");
        checkedIn[tokenId] = true;
        emit TicketCheckedIn(tokenId, msg.sender);
    }

    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) { _pause(); }
    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) { _unpause(); }
    function setBaseURI(string calldata uri) external onlyRole(DEFAULT_ADMIN_ROLE) { baseMetadataURI = uri; }
    function _baseURI() internal view override returns (string memory) { return baseMetadataURI; }

    // Soulbound: disable transfers and approvals, including operator approvals.
    function _update(address to, uint256 tokenId, address auth) internal override whenNotPaused returns (address) {
        address from = _ownerOf(tokenId);
        require(from == address(0), "Ticket is non-transferable");
        return super._update(to, tokenId, auth);
    }
    function approve(address, uint256) public pure override { revert("Approvals disabled"); }
    function setApprovalForAll(address, bool) public pure override { revert("Approvals disabled"); }
    function supportsInterface(bytes4 interfaceId) public view override(ERC721, AccessControl) returns (bool) {
        return super.supportsInterface(interfaceId);
    }
}
