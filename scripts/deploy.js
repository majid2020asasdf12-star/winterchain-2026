const hre = require("hardhat");
async function main() {
  const [deployer] = await hre.ethers.getSigners();
  const ticket = await hre.ethers.deployContract("WinterTicket", [deployer.address, 1000, "ipfs://REPLACE_WITH_METADATA_CID/"]);
  await ticket.waitForDeployment();
  const rewards = await hre.ethers.deployContract("WinterRewards", [deployer.address]);
  await rewards.waitForDeployment();
  console.log(JSON.stringify({ticket: await ticket.getAddress(), rewards: await rewards.getAddress()}, null, 2));
}
main().catch(e => {console.error(e);process.exitCode=1});
