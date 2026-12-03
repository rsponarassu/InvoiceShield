const hre = require("hardhat");

async function main() {
  const LienRegistry = await hre.ethers.getContractFactory("LienRegistry");
  const registry = await LienRegistry.deploy();
  await registry.waitForDeployment();

  const AuditAnchor = await hre.ethers.getContractFactory("AuditAnchor");
  const anchor = await AuditAnchor.deploy();
  await anchor.waitForDeployment();

  console.log("LienRegistry deployed to:", await registry.getAddress());
  console.log("AuditAnchor deployed to:", await anchor.getAddress());
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
