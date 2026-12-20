// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";

/// @notice Non-tradable loyalty points. No cash redemption or monetary value.
contract WinterRewards is AccessControl, Pausable {
    bytes32 public constant REWARD_OPERATOR_ROLE = keccak256("REWARD_OPERATOR_ROLE");
    mapping(address => uint256) public balance;
    mapping(bytes32 => bool) public usedActions;
    mapping(bytes32 => bool) public usedRedemptions;
    event PointsGranted(address indexed attendee, uint256 amount, bytes32 indexed actionId);
    event PointsRedeemed(address indexed attendee, uint256 amount, bytes32 indexed redemptionId);
    constructor(address admin) {
        require(admin != address(0), "Invalid admin");
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(REWARD_OPERATOR_ROLE, admin);
    }
    function grant(address attendee, uint256 amount, bytes32 actionId) external onlyRole(REWARD_OPERATOR_ROLE) whenNotPaused {
        require(attendee != address(0) && amount > 0 && actionId != bytes32(0), "Invalid grant");
        require(!usedActions[actionId], "Action used");
        usedActions[actionId] = true;
        balance[attendee] += amount;
        emit PointsGranted(attendee, amount, actionId);
    }
    function redeem(address attendee, uint256 amount, bytes32 redemptionId) external onlyRole(REWARD_OPERATOR_ROLE) whenNotPaused {
        require(attendee != address(0) && amount > 0 && redemptionId != bytes32(0), "Invalid redemption");
        require(!usedRedemptions[redemptionId], "Redemption used");
        require(balance[attendee] >= amount, "Insufficient points");
        usedRedemptions[redemptionId] = true;
        balance[attendee] -= amount;
        emit PointsRedeemed(attendee, amount, redemptionId);
    }
    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) { _pause(); }
    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) { _unpause(); }
}
