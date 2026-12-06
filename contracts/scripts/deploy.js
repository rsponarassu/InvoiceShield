const fs = require("node:fs");
const path = require("node:path");
const { ethers, network } = require("hardhat");

async function main() {
  const [deployer] = await ethers.getSigners();
  const chainId = Number((await ethers.provider.getNetwork()).chainId);
  const lienRegistry = await (await ethers.getContractFactory("LienRegistry")).deploy();
  await lienRegistry.waitForDeployment();
  const auditAnchor = await (await ethers.getContractFactory("AuditAnchor")).deploy();
  await auditAnchor.waitForDeployment();

  const result = {
    network: network.name,
    chainId,
    deployer: deployer.address,
    contracts: {
      LienRegistry: await lienRegistry.getAddress(),
      AuditAnchor: await auditAnchor.getAddress(),
    },
  };
  const outDir = path.join(__dirname, "..", "deployments");
  fs.mkdirSync(outDir, { recursive: true });
  const outPath = path.join(outDir, `${network.name}.json`);
  fs.writeFileSync(outPath, `${JSON.stringify(result, null, 2)}\n`);
  console.log(`Deployment addresses (${network.name}, chain ${chainId}):`);
  console.log(JSON.stringify(result.contracts, null, 2));
  console.log(`Stored at ${path.relative(path.join(__dirname, ".."), outPath)}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
