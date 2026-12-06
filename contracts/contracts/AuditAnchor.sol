// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @notice Anchors opaque audit Merkle roots; event/root data contains no invoice content.
contract AuditAnchor {
    mapping(bytes32 root => uint64 anchoredAt) public anchoredAt;

    error InvalidRoot();
    error RootAlreadyAnchored(bytes32 root, uint64 timestamp);

    event RootAnchored(bytes32 indexed root, uint256 timestamp, address indexed submitter);

    function anchor(bytes32 root) external returns (uint64 timestamp) {
        if (root == bytes32(0)) revert InvalidRoot();
        uint64 existing = anchoredAt[root];
        if (existing != 0) revert RootAlreadyAnchored(root, existing);
        timestamp = uint64(block.timestamp);
        anchoredAt[root] = timestamp;
        emit RootAnchored(root, timestamp, msg.sender);
    }
}
