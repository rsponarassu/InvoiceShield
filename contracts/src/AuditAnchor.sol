// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title AuditAnchor
 * @notice Anchors off-chain audit Merkle batch roots on-chain for tamper-evident verification.
 */
contract AuditAnchor {
    struct AnchorRecord {
        bytes32 merkleRoot;
        uint256 eventCount;
        uint256 fromSeq;
        uint256 toSeq;
        uint256 anchoredAt;
    }

    mapping(bytes32 => AnchorRecord) private _batches;
    mapping(bytes32 => bool) private _anchoredRoots;

    event RootAnchored(
        bytes32 indexed batchId,
        bytes32 indexed merkleRoot,
        uint256 eventCount,
        uint256 fromSeq,
        uint256 toSeq,
        uint256 anchoredAt
    );

    error BatchAlreadyAnchored(bytes32 batchId);

    function anchorRoot(
        bytes32 batchId,
        bytes32 merkleRoot,
        uint256 eventCount,
        uint256 fromSeq,
        uint256 toSeq
    ) external {
        if (_batches[batchId].anchoredAt != 0) {
            revert BatchAlreadyAnchored(batchId);
        }
        _batches[batchId] = AnchorRecord({
            merkleRoot: merkleRoot,
            eventCount: eventCount,
            fromSeq: fromSeq,
            toSeq: toSeq,
            anchoredAt: block.timestamp
        });
        _anchoredRoots[merkleRoot] = true;
        emit RootAnchored(batchId, merkleRoot, eventCount, fromSeq, toSeq, block.timestamp);
    }

    function verifyAnchor(bytes32 merkleRoot) external view returns (bool) {
        return _anchoredRoots[merkleRoot];
    }

    function getBatch(bytes32 batchId) external view returns (AnchorRecord memory) {
        return _batches[batchId];
    }
}
