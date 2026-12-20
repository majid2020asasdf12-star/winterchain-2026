const {expect} = require("chai");
const {ethers} = require("hardhat");
describe("WinterChain", function () {
  let admin, guest, other, ticket, rewards;
  beforeEach(async () => {
    [admin,guest,other] = await ethers.getSigners();
    ticket = await ethers.deployContract("WinterTicket", [admin.address, 2, "ipfs://example/"]);
    rewards = await ethers.deployContract("WinterRewards", [admin.address]);
  });
  it("issues a ticket and rejects duplicate order", async () => {
    const order = ethers.id("paid-order-1");
    await expect(ticket.issue(guest.address,order)).to.emit(ticket,"TicketIssued");
    await expect(ticket.issue(other.address,order)).to.be.revertedWith("Duplicate order");
    expect(await ticket.ownerOf(1)).to.equal(guest.address);
  });
  it("prevents transfers and double check-in", async () => {
    await ticket.issue(guest.address,ethers.id("order2"));
    await expect(ticket.connect(guest).transferFrom(guest.address,other.address,1)).to.be.revertedWith("Ticket is non-transferable");
    await ticket.checkIn(1);
    await expect(ticket.checkIn(1)).to.be.revertedWith("Already checked in");
  });
  it("enforces capacity and operator roles", async () => {
    await expect(ticket.connect(guest).issue(guest.address,ethers.id("x"))).to.be.reverted;
    await ticket.issue(guest.address,ethers.id("a"));
    await ticket.issue(other.address,ethers.id("b"));
    await expect(ticket.issue(other.address,ethers.id("c"))).to.be.revertedWith("Sold out");
  });
  it("grants and redeems non-tradable points without replay", async () => {
    await rewards.grant(guest.address,100,ethers.id("activity-1"));
    await expect(rewards.grant(guest.address,100,ethers.id("activity-1"))).to.be.revertedWith("Action used");
    await rewards.redeem(guest.address,40,ethers.id("reward-1"));
    expect(await rewards.balance(guest.address)).to.equal(60);
    await expect(rewards.redeem(guest.address,70,ethers.id("reward-2"))).to.be.revertedWith("Insufficient points");
  });
});
