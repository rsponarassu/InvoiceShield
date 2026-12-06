// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @notice Minimal privacy-preserving registry; only opaque commitments and lender refs belong on-chain.
contract LienRegistry {
    enum State { None, Financed, Settled, Disputed }

    struct Lien {
        State state;
        bytes32 lenderRef;
        uint64 updatedAt;
    }

    mapping(bytes32 commitment => Lien lien) private liens;

    error InvalidCommitment();
    error LienAlreadyExists(bytes32 commitment, State currentState);
    error NotFinanced(bytes32 commitment, State currentState);

    event Financed(bytes32 indexed commitment, bytes32 indexed lenderRef, uint256 timestamp);
    event Settled(bytes32 indexed commitment, uint256 timestamp);
    event Disputed(bytes32 indexed commitment, uint256 timestamp);

    function stateOf(bytes32 commitment) external view returns (State) {
        return liens[commitment].state;
    }

    function lenderOf(bytes32 commitment) external view returns (bytes32) {
        return liens[commitment].lenderRef;
    }

    function finance(bytes32 commitment, bytes32 lenderRef) external {
        if (commitment == bytes32(0)) revert InvalidCommitment();
        Lien storage lien = liens[commitment];
        if (lien.state != State.None) revert LienAlreadyExists(commitment, lien.state);
        lien.state = State.Financed;
        lien.lenderRef = lenderRef;
        lien.updatedAt = uint64(block.timestamp);
        emit Financed(commitment, lenderRef, block.timestamp);
    }

    function settle(bytes32 commitment) external {
        Lien storage lien = liens[commitment];
        if (lien.state != State.Financed) revert NotFinanced(commitment, lien.state);
        lien.state = State.Settled;
        lien.updatedAt = uint64(block.timestamp);
        emit Settled(commitment, block.timestamp);
    }

    function dispute(bytes32 commitment) external {
        Lien storage lien = liens[commitment];
        if (lien.state != State.Financed) revert NotFinanced(commitment, lien.state);
        lien.state = State.Disputed;
        lien.updatedAt = uint64(block.timestamp);
        emit Disputed(commitment, block.timestamp);
    }
}
