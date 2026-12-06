from app.services.audit import merkle_proof, merkle_root, verify_proof


def test_merkle_proofs_even_and_odd():
    for leaves in ([f"{i:064x}" for i in range(4)], [f"{i:064x}" for i in range(5)]):
        root = merkle_root(list(leaves))
        for index, leaf in enumerate(leaves):
            assert verify_proof(leaf, merkle_proof(list(leaves), index), root)
        assert not verify_proof("f" * 64, merkle_proof(list(leaves), 0), root)
