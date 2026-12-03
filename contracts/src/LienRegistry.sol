// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title LienRegistry
 * @notice Privacy-preserving cross-lender invoice lien registry.
 *         Stores only commitment hashes, state transitions, and hashed lender references.
 */
contract LienRegistry {
    enum LienState {
        NONE,
        FINANCED,
        SETTLED,
        DISPUTED
    }

    struct Lien {
        LienState state;
        bytes32 lenderRefHash;
        uint256 updatedAt;
    }

    mapping(bytes32 => Lien) private _liens;

    error AlreadyFinanced(uint8 currentState);
    error InvalidLienTransition(uint8 currentState, uint8 targetState);

    event LienRegistered(bytes32 indexed commitment, uint256 timestamp);
    event LienSettled(bytes32 indexed commitment, uint256 timestamp);
    event LienDisputed(bytes32 indexed commitment, uint256 timestamp);

    function checkLien(bytes32 commitment)
        external
        view
        returns (uint8 state, bool exists, uint256 updatedAt)
    {
        Lien storage entry = _liens[commitment];
        return (
            uint8(entry.state),
            entry.state != LienState.NONE,
            entry.updatedAt
        );
    }

    function finance(bytes32 commitment, bytes32 lenderRefHash) external {
        Lien storage entry = _liens[commitment];
        if (entry.state != LienState.NONE) {
            revert AlreadyFinanced(uint8(entry.state));
        }
        entry.state = LienState.FINANCED;
        entry.lenderRefHash = lenderRefHash;
        entry.updatedAt = block.timestamp;
        emit LienRegistered(commitment, block.timestamp);
    }

    function settle(bytes32 commitment) external {
        Lien storage entry = _liens[commitment];
        if (entry.state != LienState.FINANCED) {
            revert InvalidLienTransition(uint8(entry.state), uint8(LienState.SETTLED));
        }
        entry.state = LienState.SETTLED;
        entry.updatedAt = block.timestamp;
        emit LienSettled(commitment, block.timestamp);
    }

    function dispute(bytes32 commitment) external {
        Lien storage entry = _liens[commitment];
        if (entry.state != LienState.FINANCED) {
            revert InvalidLienTransition(uint8(entry.state), uint8(LienState.DISPUTED));
        }
        entry.state = LienState.DISPUTED;
        entry.updatedAt = block.timestamp;
        emit LienDisputed(commitment, block.timestamp);
    }
}
