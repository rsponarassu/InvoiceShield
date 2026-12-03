const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("InvoiceShield Contracts", function () {
  it("enforces atomic lien registration and blocks double financing", async function () {
    const LienRegistry = await ethers.getContractFactory("LienRegistry");
    const registry = await LienRegistry.deploy();

    const commitment = ethers.keccak256(ethers.toUtf8Bytes("invoice-commitment-1"));
    const lenderAHash = ethers.keccak256(ethers.toUtf8Bytes("lender-a"));
    const lenderBHash = ethers.keccak256(ethers.toUtf8Bytes("lender-b"));

    const before = await registry.checkLien(commitment);
    expect(before.state).to.equal(0n);
    expect(before.exists).to.equal(false);

    await registry.finance(commitment, lenderAHash);
    const afterFin = await registry.checkLien(commitment);
    expect(afterFin.state).to.equal(1n);
    expect(afterFin.exists).to.equal(true);

    await expect(registry.finance(commitment, lenderBHash)).to.be.revertedWithCustomError(
      registry,
      "AlreadyFinanced"
    );

    await registry.settle(commitment);
    const afterSettle = await registry.checkLien(commitment);
    expect(afterSettle.state).to.equal(2n);
  });

  it("anchors and verifies Merkle roots in AuditAnchor", async function () {
    const AuditAnchor = await ethers.getContractFactory("AuditAnchor");
    const anchor = await AuditAnchor.deploy();

    const batchId = ethers.keccak256(ethers.toUtf8Bytes("batch-1"));
    const root = ethers.keccak256(ethers.toUtf8Bytes("merkle-root-1"));

    expect(await anchor.verifyAnchor(root)).to.equal(false);
    await anchor.anchorRoot(batchId, root, 8, 1, 8);
    expect(await anchor.verifyAnchor(root)).to.equal(true);
  });
});
