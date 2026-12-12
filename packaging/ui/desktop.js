Ext.ns("Hyhuc.SynoThermal");
Ext.define("Hyhuc.SynoThermal.Monitor", {
  extend: "SYNO.SDS.AppWindow",
  constructor: function (options) {
    const frame = {
      tag: "iframe", title: "SynoThermal",
      src: "/webman/3rdparty/SynoThermal/index.html?v=14",
      style: "display:block;border:0;width:100%;height:100%"
    };
    const defaults = {
      title: "SynoThermal", layout: "fit", border: false,
      width: Math.min(1260, window.innerWidth - 48),
      height: Math.min(860, window.innerHeight - 88),
      maximizable: true, minimizable: true, resizable: true,
      items: [{ xtype: "box", autoEl: frame }]
    };
    this.callParent([Ext.apply(defaults, options)]);
  }
});
Ext.define("Hyhuc.SynoThermal.Instance", {
  extend: "SYNO.SDS.AppInstance",
  appWindowName: "Hyhuc.SynoThermal.Monitor"
});
