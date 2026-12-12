const assert = require("node:assert/strict");
const vm = require("node:vm");
const elements = {};
const ctx = { document: { getElementById(id) { return elements[id] ||= {}; } } };
vm.createContext(ctx);
vm.runInContext(require("fs").readFileSync("web/app.js", "utf8").split("document.addEventListener")[0], ctx);
const sensors = [0, 1, 2].map(i => ({
  device: "nvme" + i, group: "nvme", id: "nvme" + i + ".composite",
  status: i === 2 ? "error" : "valid", value: i === 2 ? null : 31
}));
function check(hostname, count, internal, unmapped) {
  ctx.renderStorage({host: {hostname}, sensors});
  assert.equal(elements["m2-ssd-count"].textContent, String(count));
  assert.equal(elements["internal-ssd-count"].textContent, String(internal));
  assert.equal(elements["unmapped-storage"].hidden, !unmapped);
}
check("DS10", 3, 0, false);
assert.match(elements["m2-ssds"].innerHTML, /nvme2/);
check("unknown", 0, 0, true);
vm.runInContext('HOST_LAYOUTS.ds10.nvmePlacement.nvme1 = "internal"', ctx);
check("ds10", 2, 1, false);

async function testRoutes() {
  const calls = [];
  ctx.window = { location: { pathname: "/" } };
  ctx.fetch = async (url, options) => {
    calls.push([url, options.headers]);
    return { status: 200, json: async () => ({ SynoToken: "test" }) };
  };
  await ctx.getDashboard();
  ctx.window.location.pathname = "/webman/3rdparty/SynoThermal/index.html";
  await ctx.getDashboard();
  await ctx.getDashboard();
  assert.deepEqual(calls.map(([path]) => path),
    ["/api/v1/dashboard", "/webman/login.cgi", "dashboard.cgi", "dashboard.cgi"]);
  assert.equal(calls[0][1], undefined);
  assert.equal(calls[2][1]["X-SYNO-TOKEN"], "test");
}
testRoutes().catch(error => { console.error(error); process.exitCode = 1; });
