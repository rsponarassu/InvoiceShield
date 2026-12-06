const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("LienRegistry", function () {
  async function deploy() {
    const Registry = await ethers.getContractFactory("LienRegistry");
    const registry = await Registry.deploy();
    return registry;
  }

  it("starts empty, finances once, and rejects duplicate financing", async function () {
    const registry = await deploy();
    const commitment = ethers.keccak256(ethers.toUtf8Bytes("synthetic-invoice-1"));
    const lender = ethers.keccak256(ethers.toUtf8Bytes("lender-a"));
    expect(await registry.stateOf(commitment)).to.equal(0n);
    await expect(registry.finance(commitment, lender)).to.emit(registry, "Financed");
    expect(await registry.stateOf(commitment)).to.equal(1n);
    expect(await registry.lenderOf(commitment)).to.equal(lender);
    await expect(registry.finance(commitment, ethers.ZeroHash))
      .to.be.revertedWithCustomError(registry, "LienAlreadyExists");
  });

  it("allows settle and dispute as alternative terminal transitions", async function () {
    const registry = await deploy();
    const a = ethers.keccak256(ethers.toUtf8Bytes("a"));
    const b = ethers.keccak256(ethers.toUtf8Bytes("b"));
    await registry.finance(a, ethers.ZeroHash);
    await registry.settle(a);
    expect(await registry.stateOf(a)).to.equal(2n);
    await expect(registry.finance(a, ethers.ZeroHash)).to.be.revertedWithCustomError(registry, "LienAlreadyExists");

    await registry.finance(b, ethers.ZeroHash);
    await registry.dispute(b);
    expect(await registry.stateOf(b)).to.equal(3n);
    await expect(registry.settle(b)).to.be.revertedWithCustomError(registry, "NotFinanced");
  });

  it("rejects zero commitments and cannot settle an unfinanced lien", async function () {
    const registry = await deploy();
    await expect(registry.finance(ethers.ZeroHash, ethers.ZeroHash)).to.be.revertedWithCustomError(registry, "InvalidCommitment");
    await expect(registry.settle(ethers.keccak256(ethers.toUtf8Bytes("missing"))))
      .to.be.revertedWithCustomError(registry, "NotFinanced");
  });
});

describe("AuditAnchor", function () {
  it("stores root and block timestamp, and rejects duplicate roots", async function () {
    const Anchor = await ethers.getContractFactory("AuditAnchor");
    const anchor = await Anchor.deploy();
    const root = ethers.keccak256(ethers.toUtf8Bytes("synthetic-merkle-root"));
    const tx = await anchor.anchor(root);
    const receipt = await tx.wait();
    const block = await ethers.provider.getBlock(receipt.blockNumber);
    expect(await anchor.anchoredAt(root)).to.equal(BigInt(block.timestamp));
    await expect(anchor.anchor(root)).to.be.revertedWithCustomError(anchor, "RootAlreadyAnchored");
  });

  it("rejects an empty root", async function () {
    const Anchor = await ethers.getContractFactory("AuditAnchor");
    const anchor = await Anchor.deploy();
    await expect(anchor.anchor(ethers.ZeroHash)).to.be.revertedWithCustomError(anchor, "InvalidRoot");
  });
});
